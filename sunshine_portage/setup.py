# SPDX-License-Identifier: GPL-3.0-or-later
"""Make Portage usable on an Arch base without letting it touch pacman's files. Idempotent; every step is printed."""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys

from . import Env, MapError, generate, prefix_problem, userpriv_problem

RSYNC_URI = "rsync://rsync.gentoo.org/gentoo-portage"
KEY = "/usr/share/openpgp-keys/gentoo-release.asc"
BINHOST = "https://distfiles.gentoo.org/releases/amd64/binpackages/23.0/{lvl}/"
SYNC_TIMEOUT = 1200
INCOMPLETE = 3                          # configured, but the Gentoo tree has not been synced yet
V3_FLAGS = {"avx2", "fma", "bmi1", "bmi2", "movbe", "f16c", "abm"}   # x86-64-v3 as defined by the psABI


def cpu_level(cpuinfo: str = "/proc/cpuinfo") -> str:
    try:
        with open(cpuinfo) as f:
            flags = set(re.search(r"^flags\s*:(.*)$", f.read(), re.M).group(1).split())
    except (OSError, AttributeError):
        return "x86-64"
    return "x86-64-v3" if V3_FLAGS <= flags or (V3_FLAGS - {"abm"}) <= flags and "lzcnt" in flags else "x86-64"


def rsync_reachable(host: str = "rsync.gentoo.org", port: int = 873, timeout: float = 6.0) -> bool:
    """Many networks block rsync; use Gentoo's signed snapshot as a fallback."""
    try:
        socket.create_connection((host, port), timeout).close()
        return True
    except OSError:
        return False


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def _ensure_line(path: str, line: str) -> None:
    if os.path.exists(path):
        with open(path) as f:
            cur = f.read()
    else:
        cur = ""
    if line not in cur.splitlines():
        _write(path, cur + ("" if cur.endswith("\n") or not cur else "\n") + line + "\n")


def pick_profile(env: Env) -> str | None:
    base = env.p(env.tree + "/profiles/default/linux/amd64")
    if not os.path.isdir(base):
        return None
    vers = sorted((v for v in os.listdir(base) if re.fullmatch(r"\d+\.\d+", v)), key=lambda v: tuple(map(int, v.split("."))))
    for v in reversed(vers):
        for sub in ("systemd", ""):   # this base runs systemd
            p = os.path.join(base, v, sub) if sub else os.path.join(base, v)
            if os.path.isdir(p):
                return p
    return None


class SetupError(Exception):
    pass


def ensure_user(env: Env) -> None:
    for db, kind, cmd in (("group", "group", ["groupadd", "--system", "portage"]),
                          ("passwd", "user", ["useradd", "--system", "--gid", "portage", "--home-dir", "/var/tmp/portage",
                                              "--shell", "/usr/bin/nologin", "portage"])):
        if env.run(["getent", db, "portage"], capture_output=True).returncode == 0:
            continue
        if env.run(cmd).returncode:
            raise SetupError(f"could not create {kind} portage")
        print(f"created {kind} portage")
    result = env.run(["id", "-u", "portage"], capture_output=True, text=True)
    if result.returncode or not result.stdout.strip().isdigit() or int(result.stdout.strip()) == 0:
        raise SetupError("the portage build account is missing or is root; refusing an unsafe Portage setup")


def _setup(args: list[str], env: Env) -> int:
    unknown = set(args) - {"--binhost", "--sync", "--webrsync", "--rsync"}
    if unknown:
        raise SetupError(f"unknown option {sorted(unknown)[0]}")
    binhost = "--binhost" in args
    share = "/usr/share/sunshine-portage"
    # Everything that would make Portage unsafe or unable to verify what it downloads is checked before anything is written.
    why = prefix_problem(env)
    if why:
        raise SetupError(why)
    if not os.path.isfile(env.p(KEY)) or not os.path.getsize(env.p(KEY)):
        raise SetupError(f"the Gentoo release key is missing ({KEY}); the tree could not be signature-checked")
    if not env.has_gemato():
        raise SetupError("gemato is missing; the tree could not be signature-checked")
    if not env.which("wget"):
        raise SetupError("wget is missing; Portage could not download any source")
    if not env.which("gtar"):
        raise SetupError("gtar is missing (Portage unpacks with it; on Arch it is a link to tar)")
    if not env.which("sandbox"):
        raise SetupError("sandbox is missing (install gentoo-sandbox); without it Portage runs every build unsandboxed")
    if binhost and not env.which("getuto"):
        raise SetupError("getuto is missing; binary packages could not be signature-checked (omit --binhost to build from source)")
    ensure_user(env)
    tmpfiles = env.p("/usr/lib/tmpfiles.d/gentoo-sandbox.conf")
    if os.path.exists(tmpfiles):          # gentoo-sandbox: its log directory belongs to the portage group, made by tmpfiles so pacman -Qkk stays clean
        env.run(["systemd-tmpfiles", "--create", "/usr/lib/tmpfiles.d/gentoo-sandbox.conf"])
    webrsync = "--webrsync" in args or not (env.root or "--rsync" in args or rsync_reachable())
    sync = (f"sync-type = webrsync\nsync-uri = https://distfiles.gentoo.org/snapshots\n" if webrsync
            else f"sync-type = rsync\nsync-uri = {RSYNC_URI}\n")
    _write(env.p("/etc/portage/repos.conf/gentoo.conf"),
           f"[gentoo]\nlocation = {env.tree}\n{sync}auto-sync = yes\nsync-openpgp-key-path = {KEY}\n"
           "sync-rsync-verify-metamanifest = yes\nsync-webrsync-verify-signature = yes\n")
    if binhost and env.run(["getuto"]).returncode:
        raise SetupError("getuto failed; the binary host was not configured")
    feats = "userpriv collision-protect protect-owned" + (" getbinpkg binpkg-request-signature" if binhost else "")
    _write(env.p("/etc/portage/sunshine.conf"),
           f'# generated by sunshine-portage setup\nFEATURES="{feats}"\nACCEPT_LICENSE="-* @FREE"\n')
    if not os.path.exists(env.p("/etc/portage/sunshine-provided.conf")):
        _write(env.p("/etc/portage/sunshine-provided.conf"), "# generated by sunshine-portage map\n")
    _ensure_line(env.p("/etc/portage/make.conf"), "source /etc/portage/sunshine.conf")
    _ensure_line(env.p("/etc/portage/make.conf"), "source /etc/portage/sunshine-provided.conf")
    _ensure_line(env.p("/etc/portage/bashrc"),
                 f'source {share}/bashrc.sunshine || die "sunshine-portage: the pacman guard cannot be loaded"')
    problem = userpriv_problem(env)
    if problem:
        raise SetupError(problem)
    if binhost:
        lvl = cpu_level()
        _write(env.p("/etc/portage/binrepos.conf/gentoobinhost.conf"),
               f"[gentoobinhost]\npriority = 1\nsync-uri = {BINHOST.format(lvl=lvl)}\nverify-signature = true\n")
        print(f"binary host: {lvl}")
    s = generate(env)
    print(f"ownership map: {s['pacman_files']} pacman files, {len(s['provided'])} packages provided to Portage")
    if s["owned_twice"]:
        raise SetupError(f"{len(s['owned_twice'])} files are owned by both pacman and Portage, e.g. {s['owned_twice'][0]}")
    if "--sync" in args and env.run(["emerge", "--sync", "--quiet"], timeout=SYNC_TIMEOUT).returncode:
        raise SetupError("the Gentoo tree sync failed")
    if "--sync" in args:
        # Mapping pacman's packages to Gentoo's needs the tree, so the first generate (before any tree) was only partial.
        s = generate(env)
        print(f"ownership map after the sync: {len(s['provided'])} packages provided to Portage")
        if s["owned_twice"]:
            raise SetupError(f"{len(s['owned_twice'])} files are owned by both pacman and Portage, e.g. {s['owned_twice'][0]}")
    prof = pick_profile(env) if os.path.isfile(env.p(env.tree + "/profiles/repo_name")) else None
    if not prof:
        if "--sync" in args:
            raise SetupError("the sync left no usable Gentoo tree and profile")
        print("setup is NOT complete: there is no Gentoo tree yet. Run: sunshine-portage setup --sync")
        return INCOMPLETE
    link = env.p("/etc/portage/make.profile")
    if os.path.lexists(link):
        os.remove(link)
    os.symlink(prof, link)
    print(f"profile: {prof}")
    return 0


def main(args: list[str], env: Env) -> int:
    try:
        return _setup(args, env)
    except (SetupError, MapError, OSError, subprocess.SubprocessError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
