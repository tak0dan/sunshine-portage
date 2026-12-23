# SPDX-License-Identifier: GPL-3.0-or-later
"""Pacman-style commands translated into Portage operations, plus the pacman/Portage ownership map.

Library use (Midra and Priorus share this):
    from sunshine_portage import translate, Plan, Env
    plan = translate(["-Syu"], Env())          # pure: nothing is run
    plan.commands   # list of argv lists;  plan.notes  # explanations for the user;  plan.error  # message or None
    from sunshine_portage import run_plan; run_plan(plan)
Nothing is guessed silently: every name or flag whose meaning differs in Portage produces a note, and an unknown name is an error."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
ATOM_RE = re.compile(r"^[a-z0-9][a-z0-9+_.-]*/[A-Za-z0-9][A-Za-z0-9+_.-]*$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9+_.@-]*$")
GENTOO_VER = re.compile(r"^\d+(\.\d+)*[a-z]?(_(alpha|beta|pre|rc|p)\d*)*$")


def default_map_path() -> str:
    for p in (os.environ.get("SUNSHINE_PORTAGE_MAP"), os.path.join(HERE, "atoms.json"), "/usr/share/sunshine-portage/atoms.json"):
        if p and os.path.exists(p):
            return p
    raise FileNotFoundError("atoms.json")


def load_map(path: str | None = None) -> dict:
    with open(path or default_map_path()) as f:
        return json.load(f)


def validate_map(m: dict) -> list[str]:
    """Return a list of problems (empty = valid)."""
    bad: list[str] = []
    if m.get("version") != 1:
        bad.append("version must be 1")
    entries, provided = m.get("entries", {}), m.get("provided", {})
    if not isinstance(entries, dict) or not entries:
        bad.append("entries missing")
        entries = {}
    for name, e in entries.items():
        if not NAME_RE.match(name):
            bad.append(f"bad arch name {name!r}")
        atom = e.get("atom", "") if isinstance(e, dict) else ""
        if not ATOM_RE.match(atom):
            bad.append(f"{name}: bad atom {atom!r}")
        for k in e:
            if k not in ("atom", "use", "note", "slot"):
                bad.append(f"{name}: unknown field {k}")
        if not all(re.fullmatch(r"-?[a-z0-9][a-z0-9+_@-]*", u) for u in e.get("use", [])):
            bad.append(f"{name}: bad use flag")
    for name, atom in provided.items():
        if not NAME_RE.match(name) or not ATOM_RE.match(atom):
            bad.append(f"provided {name}: {atom!r}")
        if name in entries:
            bad.append(f"{name} is both installable and provided by the Arch base")
    return bad


@dataclass
class Env:
    root: str = ""                       # alternate root for the readers (tests); "" = the real system
    map_path: str | None = None
    tree: str = "/var/db/repos/gentoo"
    which: callable = shutil.which
    run: callable = subprocess.run
    has_gemato: callable = lambda: importlib.util.find_spec("gemato") is not None
    tty: callable = lambda: sys.stdin.isatty() and sys.stdout.isatty()   # may Portage ask a question?

    def p(self, path: str) -> str:
        return os.path.join(self.root, path.lstrip("/")) if self.root else path


@dataclass
class Plan:
    commands: list = field(default_factory=list)   # argv lists, run in order, stop at first failure
    notes: list = field(default_factory=list)
    error: str | None = None
    output: str | None = None                       # for read-only operations answered from the Portage database directly
    status: int = 0


def vdb(env: Env):
    base = env.p("/var/db/pkg")
    if not os.path.isdir(base):
        return
    for cat in sorted(os.listdir(base)):
        for pv in sorted(os.listdir(os.path.join(base, cat))) if os.path.isdir(os.path.join(base, cat)) else []:
            yield cat, pv, os.path.join(base, cat, pv)


def _split_pv(pv: str) -> tuple[str, str]:
    m = re.match(r"^(.*?)-(\d.*)$", pv)
    return (m.group(1), m.group(2)) if m else (pv, "")


def pacman_owned_names(env: Env) -> set[str]:
    d = env.p("/var/lib/pacman/local")
    return {re.sub(r"-[^-]+-[^-]+$", "", n) for n in os.listdir(d)} if os.path.isdir(d) else set()


def pacman_installed(env: Env) -> dict[str, str]:
    """name -> 'ver-rel' of everything pacman has installed."""
    d = env.p("/var/lib/pacman/local")
    out: dict[str, str] = {}
    for n in os.listdir(d) if os.path.isdir(d) else []:
        mm = re.match(r"^(.*)-([^-]+-[^-]+)$", n)
        if mm and os.path.isdir(os.path.join(d, n)):
            out[mm.group(1)] = mm.group(2)
    return out


def pacman_provides(env: Env) -> dict[str, str]:
    """Names that installed packages provide (gentoo-sandbox provides sandbox) -> version."""
    d = env.p("/var/lib/pacman/local")
    out: dict[str, str] = {}
    for n in os.listdir(d) if os.path.isdir(d) else []:
        try:
            with open(os.path.join(d, n, "desc")) as f:
                text = f.read()
        except OSError:
            continue
        mm = re.search(r"^%PROVIDES%\n((?:.+\n)*)", text, re.M)
        for line in mm.group(1).split("\n") if mm else []:
            name, _, ver = line.strip().partition("=")
            if name and not re.search(r"\.so(\.|$)", name):     # soname provides are not package names
                out.setdefault(name, ver or re.match(r"^.*?-([^-]+-[^-]+)$", n).group(1))
    return out


def provided_atoms(env: Env) -> set[str]:
    """category/name of everything in the generated package.provided."""
    out: set[str] = set()
    try:
        with open(env.p("/etc/portage/profile/package.provided")) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    mm = re.match(r"^(.*?)-\d", line)
                    out.add(mm.group(1) if mm else line)
    except OSError:
        pass
    return out


def pacman_owner_of(path: str, env: Env) -> str | None:
    d = env.p("/var/lib/pacman/local")
    rel = path.lstrip("/")
    for n in os.listdir(d) if os.path.isdir(d) else []:
        try:
            with open(os.path.join(d, n, "files")) as f:
                if rel in f.read().split("\n"):
                    return n
        except OSError:
            continue
    return None


def pacman_owned_message(name: str, how: str, env: Env, ver: str | None = None) -> str:
    ver = ver or pacman_installed(env).get(name, "")
    owner = pacman_owner_of("usr/bin/" + name, env)
    detail = f" and owns /usr/bin/{name}" if owner else ""
    return (f"{name} {ver} is already installed by pacman{detail}; Portage must not touch files pacman owns, so nothing was done. "
            f"{how}")


def resolve(name: str, m: dict, env: Env, op: str = "S") -> tuple[str | None, list[str], str | None]:
    """(atom, notes, error). Order: explicit category/name, the map, a unique same-named package in the Gentoo tree."""
    notes: list[str] = []
    if "/" in name:
        if not re.match(r"^[<>=~!]*" + ATOM_RE.pattern[1:].rstrip("$") + r"[-0-9A-Za-z._*:]*$", name):
            return None, notes, f"{name}: not a valid Portage atom"
        bare = re.sub(r"^[<>=~!]*", "", name).split(":")[0]
        bare = re.sub(r"-\d[-0-9A-Za-z._*]*$", "", bare)
        if bare in provided_atoms(env) and op != "Q":
            return None, notes, (f"{name} is supplied by pacman (it is in package.provided); Portage must not touch it. "
                                 f"Use pacman for {bare.split('/')[1]}")
        return name, notes, None
    if not NAME_RE.match(name):
        return None, notes, f"{name}: not a valid package name"
    inst = pacman_installed(env)
    if name in inst:
        how = {"S": f"To update it use pacman -Syu; to remove it use pacman -R {name}.",
               "R": f"To remove it use: pacman -R {name}", "Q": f"Query it with: pacman -Qi {name}"}[op]
        return None, notes, pacman_owned_message(name, how, env, inst[name])
    if name in m.get("provided", {}):
        return None, notes, (f"{name} belongs to the Arch base and is managed by pacman (Portage sees it as {m['provided'][name]}). "
                             f"Use: pacman -S {name}")
    e = m["entries"].get(name)
    if e:
        atom = e["atom"] + (":" + e["slot"] if e.get("slot") else "")
        notes.append(f"{name} is {atom} in Gentoo" + (f" ({e['note']})" if e.get("note") else ""))
        if e.get("use"):
            notes.append(f"{e['atom']} is built with USE flags: {' '.join(e['use'])} (Portage builds from source; flags decide features)")
        return atom, notes, None
    hits = sorted(glob_tree(name, env))
    if len(hits) == 1:
        notes.append(f"{name} is not in the Arch-to-Gentoo map; the only match in the Gentoo tree is {hits[0]}")
        return hits[0], notes, None
    if len(hits) > 1:
        return None, notes, f"{name} is ambiguous in Gentoo: {', '.join(hits)}. Name the category, e.g. {hits[0]}"
    return None, notes, f"{name}: no such package in the map or the Gentoo tree. Try: {os.path.basename(sys.argv[0])} -Ss {name}"


def glob_tree(name: str, env: Env):
    t = env.p(env.tree)
    if os.path.isdir(t):
        for cat in os.listdir(t):
            if "-" in cat or cat in ("virtual",):
                if os.path.isdir(os.path.join(t, cat, name)):
                    yield f"{cat}/{name}"


# ---------------------------------------------------------------- pacman argument parsing
SHORT_OPS = "SRQFDTUV"
LONG = {"yes": "noconfirm", "sync": "S", "remove": "R", "query": "Q", "needed": "needed", "noconfirm": "noconfirm", "refresh": "y", "sysupgrade": "u",
        "search": "s", "info": "i", "list": "l", "owns": "o", "explicit": "e", "upgrades": "u", "quiet": "q", "recursive": "s",
        "nosave": "n", "clean": "c", "dry-run": "dry", "color": None}


def parse(argv: list[str]):
    op, flags, targets = None, {}, []
    for a in argv:
        if a.startswith("--"):
            k, _, v = a[2:].partition("=")
            if k not in LONG:
                return None, flags, targets, f"unsupported option {a}"
            f = LONG[k]
            if f in tuple("SRQ"):
                op = f
            elif f:
                flags[f] = flags.get(f, 0) + 1
        elif a.startswith("-") and len(a) > 1:
            for ch in a[1:]:
                if ch in "SRQ":
                    op = ch
                elif ch in "yuslioeqcn":
                    flags[ch] = flags.get(ch, 0) + 1
                else:
                    return None, flags, targets, f"unsupported option -{ch}"
        else:
            targets.append(a)
    return op, flags, targets, None


def translate(argv: list[str], env: Env | None = None) -> Plan:
    env = env or Env()
    plan = Plan()
    op, fl, targets, err = parse(argv)
    if err or op is None:
        plan.error, plan.status = err or "no operation: use -S, -R or -Q (see --help)", 2
        return plan
    m = load_map(env.map_path)
    bad = validate_map(m)
    if bad:
        plan.error, plan.status = "package map invalid: " + bad[0], 2
        return plan
    n = plan.notes.append
    changes = op == "R" or (op == "S" and not (fl.get("s") or fl.get("i") or fl.get("c") or (fl.get("y") and not targets and not fl.get("u"))))
    if fl.get("noconfirm"):
        ask = []
    elif env.tty():
        ask = ["--ask"]
    elif changes:
        plan.error, plan.status = ("there is no terminal to ask for confirmation on; nothing was done. "
                                   "Add --noconfirm (or --yes) to run it without asking"), 2
        return plan
    else:
        ask = []
    if op == "S":
        return _sync_op(plan, fl, targets, m, env, ask)
    if op == "R":
        if not targets:
            plan.error, plan.status = "no targets given", 2
            return plan
        atoms = []
        for t in targets:
            a, notes, e = resolve(t, m, env, "R")
            plan.notes += notes
            if e:
                plan.error, plan.status = e, 1
                return plan
            atoms.append(a)
        n("Portage removes with --depclean: it removes the package only if nothing else in the world set needs it, and it also drops "
          "dependencies nothing needs any more (pacman -Rs behaviour is the default, there is no plain -R)")
        plan.commands.append(["emerge", *ask, "--depclean", *atoms])
        return plan
    return _query_op(plan, fl, targets, m, env)


def python_exec_step(plan, ask, env):
    """Gentoo's @system carries dev-lang/python-exec, which has no Arch twin and which the Python-based ebuilds assume is there (their
    /usr/bin scripts are symlinks to python-exec2). @system belongs to pacman here, so install it by itself, first, when it is missing."""
    if os.path.exists(env.p("/usr/lib/python-exec/python-exec2")) or not os.path.isdir(env.p(f"{env.tree}/dev-lang/python-exec")):
        return
    plan.commands.append(["emerge", *ask, "--oneshot", "--noreplace", "--verbose", "dev-lang/python-exec"])
    plan.notes.append("installing dev-lang/python-exec first: Gentoo's Python programs run through it and nothing on the Arch side provides it")


def _sync_op(plan, fl, targets, m, env, ask):
    n = plan.notes.append
    if fl.get("y") and not targets and not fl.get("u"):
        n("-Sy only refreshes the Gentoo tree (emerge --sync); it installs nothing")
        plan.commands.append(["emerge", "--sync", "--quiet"])
        return plan
    if fl.get("s"):
        if not targets:
            plan.error, plan.status = "-Ss needs a search term", 2
            return plan
        if env.which("eix"):
            plan.commands.append(["eix", "-c", *targets])
        else:
            plan.commands.append(["emerge", "--search", *targets])
        n("searching Gentoo package names and descriptions (Gentoo names differ from Arch names; categories are shown as category/name)")
        return plan
    if fl.get("i"):
        if not targets:
            plan.error, plan.status = "-Si needs a package name", 2
            return plan
        for t in targets:
            a, notes, e = resolve(t, m, env)
            plan.notes += notes
            if e:
                plan.error, plan.status = e, 1
                return plan
            plan.commands.append(["emerge", "--pretend", "--verbose", "--oneshot", a])
        n("-Si shows the build plan, the version and the USE flags Portage would use")
        return plan
    if fl.get("c"):
        if not env.which("eclean-dist"):
            plan.error, plan.status = "-Sc needs eclean-dist (install app-portage/gentoolkit); nothing was cleaned", 1
            return plan
        plan.commands.append(["eclean-dist", "--deep"])
        n("-Sc maps to cleaning the distfiles Portage downloaded")
        return plan
    if fl.get("y"):
        plan.commands.append(["emerge", "--sync", "--quiet"])
    if fl.get("u"):
        if targets:
            plan.error, plan.status = "-Su takes no package names; use -S NAME to install or -Syu to upgrade everything", 2
            return plan
        python_exec_step(plan, ask, env)
        plan.commands.append(["emerge", *ask, "--update", "--deep", "--newuse", "--with-bdeps=y", "@selected"])
        n("-Su upgrades what you installed with Portage plus its dependencies (@selected, not Gentoo's @system, which pacman owns) "
          "and rebuilds packages whose USE flags changed")
        return plan
    if not targets:
        plan.error, plan.status = "no targets given", 2
        return plan
    atoms = []
    for t in targets:
        a, notes, e = resolve(t, m, env)
        plan.notes += notes
        if e:
            plan.error, plan.status = e, 1
            return plan
        atoms.append(a)
    flags = list(ask)
    if fl.get("needed"):
        flags.append("--noreplace")
        n("--needed maps to --noreplace: packages already installed are skipped")
    else:
        n("without --needed Portage would reinstall an installed package; "
          "pacman -S reinstalls too, but a Gentoo reinstall rebuilds from source")
    python_exec_step(plan, ask, env)
    plan.commands.append(["emerge", *flags, "--verbose", *atoms])
    n("Portage builds from source unless a binary package from the binary host is available (see: sunshine-portage setup --binhost)")
    return plan


def _query_op(plan, fl, targets, m, env):
    n = plan.notes.append
    pkgs = [(c, pv, d) for c, pv, d in vdb(env)]
    if fl.get("u"):
        plan.commands.append(["emerge", "--pretend", "--update", "--deep", "--newuse", "@selected"])
        return plan
    if fl.get("o"):
        if not targets:
            plan.error, plan.status = "-Qo needs a file path", 2
            return plan
        lines = []
        for t in targets:
            path = os.path.realpath(t) if os.path.exists(t) else t
            owner = owner_of(path, pkgs)
            lines.append(f"{path} is owned by {owner}" if owner else f"error: no package owns {path} (in Portage; try pacman -Qo)")
            if not owner:
                plan.status = 1
        plan.output = "\n".join(lines)
        return plan
    if fl.get("l"):
        out, found = [], False
        for t in targets:
            a, notes, e = resolve(t, m, env, "Q")
            if e:
                plan.error, plan.status = e, 1
                return plan
            for c, pv, d in pkgs:
                if matches(a, c, pv):
                    found = True
                    name = _split_pv(pv)[0]
                    out += [f"{name} {p}" for p in contents(d)]
        if targets and not found:
            plan.error, plan.status = f"package {targets[0]} is not installed by Portage", 1
        plan.output = "\n".join(out)
        return plan
    if fl.get("i"):
        out = []
        for t in targets:
            a, notes, e = resolve(t, m, env, "Q")
            if e:
                plan.error, plan.status = e, 1
                return plan
            hit = [(c, pv, d) for c, pv, d in pkgs if matches(a, c, pv)]
            if not hit:
                plan.error, plan.status = f"package {t} is not installed by Portage", 1
                return plan
            for c, pv, d in hit:
                out.append(_info(c, pv, d))
        plan.output = "\n\n".join(out)
        return plan
    sel = pkgs
    if fl.get("e"):
        world = env.p("/var/lib/portage/world")
        if os.path.exists(world):
            with open(world) as f:
                w = set(f.read().split())
        else:
            w = set()
        sel = [x for x in pkgs if f"{x[0]}/{_split_pv(x[1])[0]}" in w]
    if targets:
        sel = [x for x in sel if any(matches(resolve(t, m, env, "Q")[0] or t, x[0], x[1]) or t in x[1] for t in targets)]
        if not sel:
            plan.status = 1
    plan.output = "\n".join(f"{_split_pv(pv)[0]} {_split_pv(pv)[1]}" if not fl.get("q") else _split_pv(pv)[0] for c, pv, d in sel)
    if fl.get("s") and not targets:
        plan.error, plan.status = "-Qs needs a search term", 2
    n("-Q only lists what Portage installed; Arch base packages are in pacman -Q")
    return plan


def matches(atom: str | None, cat: str, pv: str) -> bool:
    if not atom:
        return False
    a = re.sub(r"^[<>=~!]*", "", atom).split(":")[0]
    return a == f"{cat}/{_split_pv(pv)[0]}" or a == f"{cat}/{pv}"


def contents(d: str) -> list[str]:
    p = os.path.join(d, "CONTENTS")
    out = []
    if os.path.exists(p):
        with open(p) as f:
            for line in f:
                parts = line.rstrip("\n").split(" ")
                if parts[0] == "obj" or parts[0] == "dir":
                    out.append(" ".join(parts[1:-2]) if parts[0] == "obj" else " ".join(parts[1:]))
                elif parts[0] == "sym":
                    out.append(parts[1] if "->" not in parts else " ".join(parts[1:parts.index("->")]))
    return out


def owner_of(path: str, pkgs) -> str | None:
    for c, pv, d in pkgs:
        if path in contents(d):
            return f"{c}/{pv}"
    return None


def _info(c: str, pv: str, d: str) -> str:
    def rd(n):
        try:
            with open(os.path.join(d, n)) as f:
                return f.read().strip()
        except OSError:
            return ""
    name, ver = _split_pv(pv)
    return "\n".join(f"{k:<14}: {v}" for k, v in (("Name", name), ("Category", c), ("Version", ver), ("Slot", rd("SLOT")),
                                                  ("Repository", rd("repository")), ("Description", rd("DESCRIPTION")),
                                                  ("URL", rd("HOMEPAGE")), ("License", rd("LICENSE")), ("USE", rd("USE"))))


# ---------------------------------------------------------------- ownership map (pacman <-> Portage)
def gentoo_version(pv: str) -> str | None:
    v = re.sub(r"^\d+:", "", pv)
    v = re.sub(r"-\d+(\.\d+)?$", "", v)
    if GENTOO_VER.match(v):
        return v
    m = re.match(r"^\d+(\.\d+)*", v)
    return m.group(0) if m else None


def provided_packages(env: Env) -> list[tuple[str, str, str]]:
    """(category/name, version, slot) for every line of package.provided. The slot is read from the Gentoo tree's metadata cache when that
    exact version is there; dev-lang/python's slot is always major.minor; otherwise it is unknown ("" = trust whatever slot is asked for)."""
    out = []
    try:
        lines = open(env.p("/etc/portage/profile/package.provided"), errors="replace").read().splitlines()
    except OSError:
        return out
    for line in lines:
        line = line.strip()
        m = re.match(r"^([A-Za-z0-9+_.-]+/[A-Za-z0-9+_-]+?)-(\d[^\s]*)$", line)
        if not m or line.startswith("#"):
            continue
        cp, ver = m.groups()
        slot = ""
        pm = re.match(r"^(\d+)\.(\d+)", ver)
        if cp == "dev-lang/python" and pm:
            slot = f"{pm.group(1)}.{pm.group(2)}"
        else:
            try:
                for l in open(env.p(f"{env.tree}/metadata/md5-cache/{cp}-{ver}")):
                    if l.startswith("SLOT="):
                        slot = l[5:].strip()
                        break
            except OSError:
                pass
        out.append((cp, ver, slot))
    return out


def provided_query(kind: str, args: list[str], env: Env) -> tuple[int, str]:
    """Answer has_version / best_version for packages that pacman supplies. Portage's ebuild helpers only look at /var/db/pkg, so the
    Gentoo python eclass (has_version -b dev-lang/python:3.14) would otherwise decide that Arch's own Python is not installed and refuse
    to build anything that needs it. Nothing is written: pacman stays the only owner. Returns (exit status, text to print)."""
    atom_s = next((a for a in reversed(args) if not a.startswith("-")), "")
    if not atom_s:
        return 1, ""
    try:
        from portage.dep import Atom, match_from_list
        from portage.versions import _pkg_str
        atom = Atom(atom_s, allow_repo=True, allow_wildcard=True)
        atom = atom.without_use if atom.use else atom
    except Exception:
        return 1, ""
    if atom.blocker:
        return 1, ""
    cands = []
    for cp, ver, slot in provided_packages(env):
        if cp != atom.cp:
            continue
        slot = slot or (atom.slot or "0")
        if atom.slot and atom.slot != slot.split("/")[0] and atom.slot != slot:
            continue
        try:
            cands.append(_pkg_str(f"{cp}-{ver}", slot=slot, repo=None))
        except Exception:
            continue
    hit = match_from_list(atom.without_slot if atom.slot else atom, cands)
    if not hit:
        return 1, ""
    return 0, (str(hit[-1]) + "\n") if kind == "best" else ""


class MapError(Exception):
    """The ownership map cannot be trusted. Callers must fail; an empty or partial map would disable the guard."""


# Arch's merged-/usr links: the two spellings are one file. data/bashrc.sunshine applies the same table.
ALIASES = (("/usr/sbin/", "/usr/bin/"), ("/bin/", "/usr/bin/"), ("/sbin/", "/usr/bin/"),
           ("/usr/lib64/", "/usr/lib/"), ("/lib/", "/usr/lib/"), ("/lib64/", "/usr/lib/"))


def canonical(path: str) -> str:
    for alias, real in ALIASES:
        if path.startswith(alias):
            return real + path[len(alias):]
    return path


def pacman_files(env: Env) -> set[str]:
    out: set[str] = set()
    d = env.p("/var/lib/pacman/local")
    if not os.path.isdir(d):
        raise MapError(f"pacman database not found: {d}")
    for pkg in os.listdir(d):
        if not os.path.isdir(os.path.join(d, pkg)):   # ALPM_DB_VERSION
            continue
        try:
            with open(os.path.join(d, pkg, "files"), errors="surrogateescape") as f:
                lines = f.read().split("\n")
        except OSError as e:
            raise MapError(f"pacman package {pkg} has no readable file list: {e}") from e
        sect = False
        for line in lines:
            if line == "%FILES%":
                sect = True
            elif line.startswith("%"):
                sect = False
            elif sect and line and not line.endswith("/"):
                out.add("/" + line)
    if not out:
        raise MapError(f"the pacman database lists no files: {d}")
    return out


def portage_files(env: Env) -> dict[str, str]:
    out: dict[str, str] = {}
    for c, pv, d in vdb(env):
        p = os.path.join(d, "CONTENTS")
        if os.path.exists(p):
            with open(p, errors="surrogateescape") as f:
                for line in f:
                    parts = line.rstrip("\n").split(" ")
                    if parts[0] == "obj":
                        out[canonical("/" + " ".join(parts[1:-2]).lstrip("/"))] = f"{c}/{pv}"
                    elif parts[0] == "sym":
                        out[canonical("/" + (" ".join(parts[1:parts.index("->")]) if "->" in parts else parts[1]).lstrip("/"))] = f"{c}/{pv}"
    return out


# app-alternatives/X only exist to point /usr/bin/X at a backend. When pacman already owns /usr/bin/X the alternative is satisfied,
# and letting Portage "install" it collides with the file.
ALTERNATIVES = ("awk", "bc", "bzip2", "cpio", "gpg", "gzip", "lex", "ninja", "sh", "tar", "yacc")
PREFIXES = (("python-", "dev-python/"), ("perl-", "dev-perl/"), ("ruby-", "dev-ruby/"))


def provided_atom(arch: str, m: dict, env: Env) -> str | None:
    """The Gentoo package that an installed Arch package stands in for, or None when there is no certain match.
    Curated map first, then an installable-map entry, then a name that is unique in the Gentoo tree (python-foo -> dev-python/foo).
    Portage must see these as installed, otherwise it plans to rebuild the whole base underneath pacman."""
    if arch in m["provided"]:
        return m["provided"][arch]
    if arch in m["entries"]:
        return m["entries"][arch]["atom"]
    hits = sorted(glob_tree(arch, env))
    if len(hits) == 1:
        return hits[0]
    for pre, cat in PREFIXES:
        if arch.startswith(pre) and os.path.isdir(env.p(f"{env.tree}/{cat}{arch[len(pre):]}")):
            return cat + arch[len(pre):]
    return None


def generate(env: Env, m: dict | None = None) -> dict:
    """Write package.provided (what pacman supplies, so Portage never rebuilds it) and the sorted list of pacman-owned files used by the
    Portage preinst guard. Returns the ownership summary, including any file owned twice (must be empty)."""
    state = env.p("/var/lib/sunshine-portage")
    listing = os.path.join(state, "pacman-files")
    # Drop the old list first: whatever fails below, the Portage guard then refuses to merge instead of using stale data.
    if os.path.lexists(listing):
        os.remove(listing)
    m = m or load_map(env.map_path)
    pv_by = dict(pacman_provides(env))
    pv_by.update(pacman_installed(env))          # a package's own name beats something else providing it
    prov, skipped, atoms_seen = [], [], set()
    for arch in sorted(pv_by):
        atom = provided_atom(arch, m, env)
        if not atom or atom in atoms_seen:
            continue
        v = gentoo_version(pv_by[arch])
        if v:
            atoms_seen.add(atom)
            prov.append(f"{atom}-{v}")
        else:
            skipped.append(arch)
    pf_set = pacman_files(env)
    for alt in ALTERNATIVES:
        if f"/usr/bin/{alt}" in pf_set:
            prov.append(f"app-alternatives/{alt}-0")
    for f, atom in (("/etc/group", "acct-group/portage-0"), ("/etc/passwd", "acct-user/portage-0")):
        try:      # sunshine-portage setup creates the build account itself; Gentoo's acct-* packages must not try to redo it
            if any(l.startswith("portage:") for l in open(env.p(f))):
                prov.append(atom)
        except OSError:
            pass
    pf = sorted(pf_set)
    # Gentoo's autotools.eclass insists on the newest automake/autoconf it knows; the pacman ones are what is installed, so name them.
    want = []
    for var, pkg in (("WANT_AUTOMAKE", "automake"), ("WANT_AUTOCONF", "autoconf")):
        v = pv_by.get(pkg)
        mm = re.match(r"^(?:\d+:)?(\d+\.\d+)", v or "")
        if mm:
            want.append(f'{var}="{mm.group(1)}"\n')
    os.makedirs(env.p("/etc/portage"), exist_ok=True)
    with open(env.p("/etc/portage/sunshine-provided.conf"), "w") as f:
        f.write("# generated by sunshine-portage map; do not edit\n"
                # Gentoo's amd64 profile says lib64; Arch has /usr/lib only, so pkg-config and the linker would look where nothing is
                'LIBDIR_amd64="lib"\n'
                # and its multilib-strict QA check treats every 64-bit library in /usr/lib as a mistake (it is where Arch keeps them)
                'FEATURES="-multilib-strict"\n' + "".join(want))
    use_dir = env.p("/etc/portage/package.use")
    if os.path.isdir(use_dir) or not os.path.lexists(use_dir):
        os.makedirs(use_dir, exist_ok=True)       # python-exec's native-symlinks would write /usr/bin/python*, which pacman owns
        with open(os.path.join(use_dir, "sunshine-python-exec"), "w") as f:
            f.write("# generated by sunshine-portage map; do not edit\ndev-lang/python-exec -native-symlinks\n")
    os.makedirs(state, exist_ok=True)
    os.makedirs(env.p("/etc/portage/profile"), exist_ok=True)
    with open(env.p("/etc/portage/profile/package.use.force"), "w") as f:     # the profile forces native-symlinks on; user config cannot undo that
        f.write("# generated by sunshine-portage map; do not edit\ndev-lang/python-exec -native-symlinks\n")
    with open(env.p("/etc/portage/profile/package.provided"), "w") as f:
        f.write("# generated by sunshine-portage map; do not edit. These are owned by pacman.\n" + "".join(x + "\n" for x in prov))
    with open(listing + ".new", "w", errors="surrogateescape") as f:
        f.write("".join(x + "\n" for x in pf))
    theirs = portage_files(env)
    both = sorted(set(pf) & set(theirs))
    os.replace(listing + ".new", listing)
    summary = {"provided": prov, "unversioned_skipped": skipped, "pacman_files": len(pf),
               "portage_files": len(theirs), "owned_twice": both}
    with open(os.path.join(state, "ownership.json"), "w") as f:
        json.dump(summary, f, indent=1)
    return summary


def run_plan(plan: Plan, stream=sys.stdout, err=sys.stderr, dry: bool = False, env: Env | None = None) -> int:
    tty = err.isatty()
    for note in plan.notes:
        print(("\033[2m:: " + note + "\033[0m") if tty else "note: " + note, file=err)
    if plan.error:
        print(f"error: {plan.error}", file=err)
        return plan.status or 1
    if plan.output is not None:
        if plan.output:
            print(plan.output, file=stream)
        return plan.status
    env = env or Env()
    for c in plan.commands:
        if dry:
            print(" ".join(c), file=stream)
            continue
        if not env.which(c[0]):
            print(f"error: {c[0]} is not installed (is Portage set up? run: sunshine-portage setup)", file=err)
            return 127
        why = unsafe_to_merge(c, env)
        if why:
            print(f"error: {why}; nothing was changed", file=err)
            return 1
        r = env.run(c)
        if r.returncode:
            return r.returncode if r.returncode > 0 else 128 - r.returncode
    return 0


def prefix_problem(env: Env) -> str | None:
    """sunshine-portage configures /etc/portage and /var/db/pkg. A Portage built with a prefix (the Arch wheel: /usr) reads neither."""
    try:
        r = env.run(["portageq", "envvar", "EPREFIX"], capture_output=True, text=True)
    except OSError as e:
        return f"cannot run portageq: {e}"
    if r.returncode:
        return "portageq does not work, so Portage's configuration cannot be verified"
    if r.stdout.strip():
        return (f"this Portage is built with EPREFIX={r.stdout.strip()}: it ignores /etc/portage, the ownership guard "
                "and /var/db/pkg")
    return None


def userpriv_problem(env: Env) -> str | None:
    """Root must not execute Portage build phases directly when its filesystem sandbox is absent."""
    try:
        result = env.run(["portageq", "envvar", "FEATURES"], capture_output=True, text=True)
        account = env.run(["portageq", "envvar", "PORTAGE_USERNAME"], capture_output=True, text=True)
        uid = env.run(["id", "-u", "portage"], capture_output=True, text=True)
    except OSError as e:
        return f"cannot verify Portage's unprivileged build account: {e}"
    features = set(result.stdout.split()) if result.returncode == 0 else set()
    if "userpriv" not in features or "-userpriv" in features:
        return "effective Portage FEATURES does not include userpriv; refusing to run ebuild phases as root"
    if account.returncode or account.stdout.strip() != "portage":
        return "effective PORTAGE_USERNAME is not the dedicated portage account; refusing to run ebuild phases as root"
    if uid.returncode or not uid.stdout.strip().isdigit() or int(uid.stdout.strip()) == 0:
        return "the portage build account is missing or is root; refusing an unsafe Portage setup"
    return None


def unsafe_to_merge(cmd: list[str], env: Env) -> str | None:
    """Reason not to run a command that changes installed files on a pacman base, or None. Midra (no pacman) is not concerned."""
    if cmd[0] != "emerge" or {"--sync", "--search", "--pretend"} & set(cmd) or not os.path.isdir(env.p("/var/lib/pacman/local")):
        return None
    listing = env.p("/var/lib/sunshine-portage/pacman-files")
    try:
        with open(env.p("/etc/portage/bashrc")) as f:
            hooked = "bashrc.sunshine" in f.read()
        ready = hooked and os.path.getsize(listing) > 0
    except OSError:
        ready = False
    if not ready:
        return "the pacman/Portage guard is not set up (run: sunshine-portage setup)"
    problem = prefix_problem(env)
    if problem:
        return problem
    return userpriv_problem(env) if os.geteuid() == 0 else None
