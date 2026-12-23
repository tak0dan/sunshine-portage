# SPDX-License-Identifier: GPL-3.0-or-later
import io, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import sunshine_portage as sp
from sunshine_portage import Env, translate, setup


def mkroot():
    r = tempfile.mkdtemp()
    def w(path, text):
        p = Path(r, path.lstrip("/")); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text)
    w("/var/db/pkg/app-text/tree-2.1.1/CONTENTS", "dir usr\nobj /usr/bin/tree abc 1\nsym /usr/bin/t -> tree 1\n")
    w("/var/db/pkg/app-text/tree-2.1.1/SLOT", "0\n"); w("/var/db/pkg/app-text/tree-2.1.1/DESCRIPTION", "list dirs\n")
    w("/var/db/pkg/net-misc/curl-8.5.0-r1/CONTENTS", "obj /usr/bin/curl abc 1\n")
    w("/var/lib/portage/world", "app-text/tree\n")
    w("/var/lib/pacman/local/glibc-2.40-1/files", "%FILES%\nusr/\nusr/lib/libc.so.6\n\n%BACKUP%\n")
    w("/var/lib/pacman/local/bash-1:5.2.0-2/files", "%FILES%\nusr/bin/bash\n")
    w("/var/lib/pacman/local/weird-pkg-1.0.r5-1/files", "%FILES%\nusr/bin/weird\n")
    w("/var/db/repos/gentoo/app-misc/solo/x", ""); w("/var/db/repos/gentoo/app-misc/dup/x", ""); w("/var/db/repos/gentoo/dev-misc/dup/x", "")
    return r


class FakeSystem:
    """Stands in for the external programs: portageq, emerge, getuto, groupadd, useradd, getent."""
    def __init__(self, root):
        self.root, self.prefix, self.gemato, self.no_user, self.portage_uid = root, "", True, False, "250"
        self.portage_username = "portage"
        self.features = "userpriv collision-protect protect-owned"
        self.fail, self.missing, self.log, self.sync_creates_tree, self.emerge_rc = set(), set(), [], False, 0
        key = root + setup.KEY
        os.makedirs(os.path.dirname(key), exist_ok=True); Path(key).write_text("key\n")

    def tree(self):
        os.makedirs(self.root + "/var/db/repos/gentoo/profiles/default/linux/amd64/23.0/systemd", exist_ok=True)
        Path(self.root + "/var/db/repos/gentoo/profiles/repo_name").write_text("gentoo\n")

    def run(self, cmd, **kw):
        self.log.append(cmd)
        name = cmd[0]
        rc, out = 0, ""
        if name in self.fail:
            rc = 1
        elif name == "portageq":
            out = (self.features if cmd[-1] == "FEATURES" else self.portage_username if cmd[-1] == "PORTAGE_USERNAME" else self.prefix) + "\n"
        elif name == "getent":
            rc = 2 if self.no_user else 0
        elif name == "id":
            out = self.portage_uid + "\n"
        elif name == "emerge":
            rc = self.emerge_rc
            if "--sync" in cmd and self.sync_creates_tree:
                self.tree()
        return subprocess.CompletedProcess(cmd, rc, out, "")

    def calls(self, name):
        return [c for c in self.log if c[0] == name]

    def env(self):
        return Env(root=self.root, which=lambda n: None if n in self.missing or n in ("eix", "eclean-dist") else "/usr/bin/" + n,
                   run=self.run, has_gemato=lambda: self.gemato)


class Map(unittest.TestCase):
    def test_shipped_map_valid(self):
        self.assertEqual(sp.validate_map(sp.load_map()), [])

    def test_validator_catches_problems(self):
        base = {"version": 1, "entries": {"a": {"atom": "x/y"}}, "provided": {}}
        self.assertEqual(sp.validate_map(base), [])
        for mut in (lambda m: m["entries"].update(b={"atom": "nocat"}), lambda m: m["entries"]["a"].update(zz=1),
                    lambda m: m["provided"].update(a="x/y"), lambda m: m["entries"]["a"].update(use=["Bad Flag"]),
                    lambda m: m.update(version=2), lambda m: m["entries"].update({"-bad": {"atom": "x/y"}})):
            m = json.loads(json.dumps(base)); mut(m)
            self.assertTrue(sp.validate_map(m), m)


class Translate(unittest.TestCase):
    def setUp(self):
        self.r = mkroot(); self.env = Env(root=self.r, which=lambda n: None, tty=lambda: True)

    def t(self, *a): return translate(list(a), self.env)

    def test_install_needed_noconfirm(self):
        p = self.t("-S", "--needed", "--noconfirm", "tree", "vim")
        self.assertEqual(p.commands, [["emerge", "--noreplace", "--verbose", "app-text/tree", "app-editors/vim"]])
        self.assertTrue(any("--needed" in n for n in p.notes))

    def test_interactive_asks(self):
        self.assertIn("--ask", self.t("-S", "tree").commands[0])

    def test_syu_and_sy_and_su(self):
        self.assertEqual([c[:2] for c in self.t("-Syu", "--noconfirm").commands], [["emerge", "--sync"], ["emerge", "--update"]])
        self.assertEqual(self.t("-Sy").commands, [["emerge", "--sync", "--quiet"]])
        self.assertEqual(self.t("-Su").commands[0][-1], "@selected")
        self.assertTrue(self.t("-Su", "tree").error)

    def test_without_a_terminal_a_change_needs_noconfirm(self):
        env = Env(root=self.r, which=lambda n: None, tty=lambda: False)
        p = translate(["-S", "vim"], env)
        self.assertEqual((p.commands, p.status), ([], 2)); self.assertIn("--noconfirm", p.error)
        for flag in ("--noconfirm", "--yes"):
            c = translate(["-S", flag, "vim"], env).commands[0]
            self.assertNotIn("--ask", c)
        self.assertEqual(translate(["-R", "tree"], env).status, 2)
        self.assertEqual(translate(["-Su"], env).status, 2)
        # nothing that changes files needs one
        for a in (["-Ss", "foo"], ["-Si", "vim"], ["-Sy"], ["-Q"]):
            self.assertIsNone(translate(a, env).error, a)

    def test_pacman_owned_package_is_explained_up_front(self):
        Path(self.r, "var/lib/pacman/local/tree-2.3.2-1").mkdir(parents=True)
        Path(self.r, "var/lib/pacman/local/tree-2.3.2-1/files").write_text("%FILES%\nusr/bin/tree\n")
        for op in ("-S", "-R"):
            p = self.t(op, "tree")
            self.assertEqual((p.commands, p.status), ([], 1))
            self.assertIn("already installed by pacman", p.error); self.assertIn("/usr/bin/tree", p.error); self.assertIn("2.3.2-1", p.error)
        self.assertIn("pacman -Syu", self.t("-S", "tree").error)

    def test_atom_supplied_by_pacman_is_refused(self):
        Path(self.r, "etc/portage/profile").mkdir(parents=True)
        Path(self.r, "etc/portage/profile/package.provided").write_text("# x\ndev-lang/perl-5.44.0\n")
        for a in ("dev-lang/perl", "=dev-lang/perl-5.44.0", ">=dev-lang/perl-5:0"):
            self.assertIn("supplied by pacman", self.t("-S", a).error, a)
        self.assertEqual(self.t("-S", "dev-lang/go").error, None)

    def test_search_and_eix(self):
        self.assertEqual(self.t("-Ss", "foo").commands, [["emerge", "--search", "foo"]])
        env = Env(root=self.r, which=lambda n: "/x" if n == "eix" else None, tty=lambda: True)
        self.assertEqual(translate(["-Ss", "foo"], env).commands, [["eix", "-c", "foo"]])

    def test_remove_is_depclean_and_explained(self):
        p = self.t("-Rs", "--noconfirm", "tree")
        self.assertEqual(p.commands, [["emerge", "--depclean", "app-text/tree"]])
        self.assertTrue(any("depclean" in n for n in p.notes))

    def test_base_packages_refused_not_guessed(self):
        for op in ("-S", "-R"):
            p = self.t(op, "glibc")
            self.assertIn("pacman", p.error); self.assertEqual(p.commands, [])

    def test_unknown_unique_ambiguous(self):
        self.assertEqual(self.t("-S", "solo").commands[0][-1], "app-misc/solo")
        self.assertTrue(any("not in the Arch-to-Gentoo map" in n for n in self.t("-S", "solo").notes))
        self.assertIn("ambiguous", self.t("-S", "dup").error)
        self.assertIn("no such package", self.t("-S", "nosuch").error)

    def test_explicit_atoms_and_injection(self):
        self.assertEqual(self.t("-S", "dev-lang/go").commands[0][-1], "dev-lang/go")
        for bad in ("a/b;rm", "--oneshot", "$(x)", "../../etc"):
            self.assertTrue(self.t("-S", bad).error or self.t("-S", bad).status, bad)

    def test_unsupported_and_empty(self):
        self.assertEqual(self.t().status, 2)
        self.assertTrue(self.t("-Sx").error)
        self.assertTrue(self.t("--bogus").error)
        self.assertEqual(self.t("-S").status, 2)

    def test_notes_mention_use_flags_and_name_difference(self):
        n = " ".join(self.t("-S", "qemu-full").notes)
        self.assertIn("USE flags", n); self.assertIn("app-emulation/qemu", n)


class Queries(unittest.TestCase):
    def setUp(self):
        self.r = mkroot(); self.env = Env(root=self.r, which=lambda n: None, tty=lambda: True)

    def t(self, *a): return translate(list(a), self.env)

    def test_list_info_files_owner(self):
        self.assertEqual(self.t("-Q").output, "tree 2.1.1\ncurl 8.5.0-r1")
        self.assertEqual(self.t("-Qq").output, "tree\ncurl")
        self.assertEqual(self.t("-Qe").output, "tree 2.1.1")
        self.assertIn("Slot", self.t("-Qi", "tree").output)
        self.assertEqual(self.t("-Ql", "tree").output.split("\n")[:2], ["tree usr", "tree /usr/bin/tree"])
        self.assertIn("owned by app-text/tree-2.1.1", self.t("-Qo", "/usr/bin/tree").output)
        p = self.t("-Qo", "/usr/bin/bash"); self.assertEqual(p.status, 1); self.assertIn("no package owns", p.output)
        self.assertEqual(self.t("-Qi", "vim").status, 1)

    def test_plain_output_when_piped(self):
        out = io.StringIO(); err = io.StringIO()
        sp.run_plan(self.t("-Q"), out, err)
        self.assertNotIn("\033", out.getvalue() + err.getvalue())
        err2 = io.StringIO(); sp.run_plan(self.t("-S", "tree"), out, err2, dry=True)
        self.assertTrue(err2.getvalue().startswith("note:")); self.assertIn("emerge", out.getvalue())


class Ownership(unittest.TestCase):
    def setUp(self):
        self.r = mkroot(); self.env = Env(root=self.r)

    def test_generate_provided_and_files(self):
        s = sp.generate(self.env)
        self.assertIn("sys-libs/glibc-2.40", s["provided"])
        self.assertIn("app-shells/bash-5.2.0", s["provided"])        # epoch and pkgrel stripped
        self.assertEqual(s["owned_twice"], [])
        lst = Path(self.r + "/var/lib/sunshine-portage/pacman-files").read_text().split("\n")
        self.assertIn("/usr/bin/bash", lst); self.assertEqual(lst[:-1], sorted(lst[:-1])); self.assertNotIn("/usr/", lst)
        self.assertIn("sys-libs/glibc-2.40", Path(self.r + "/etc/portage/profile/package.provided").read_text())

    def test_everything_pacman_installed_that_gentoo_has_is_provided(self):
        """Without this Portage plans to rebuild perl, curl, rsync and portage itself for a one-package install."""
        def w(path, text=""):
            q = Path(self.r, path.lstrip("/")); q.parent.mkdir(parents=True, exist_ok=True); q.write_text(text)
        for n, v in (("perl", "5.44.0-1"), ("python-requests", "2.32.0-2"), ("perl-uri", "5.30-1"), ("ambig", "1-1"),
                     ("nowhere", "1-1"), ("curl", "8.5.0-1"), ("gcc-libs", "15.1.0-1"), ("gcc", "15.2.0-1")):
            w(f"/var/lib/pacman/local/{n}-{v}/files", f"%FILES%\nusr/bin/{n}\n")
        w("/var/db/repos/gentoo/dev-lang/perl/x"); w("/var/db/repos/gentoo/dev-python/requests/x"); w("/var/db/repos/gentoo/dev-perl/URI/x")
        w("/var/db/repos/gentoo/dev-perl/uri/x")
        w("/var/db/repos/gentoo/app-misc/ambig/x"); w("/var/db/repos/gentoo/dev-misc/ambig/x")
        w("/var/db/repos/gentoo/net-misc/curl/x")
        got = sp.generate(self.env)["provided"]
        for want in ("dev-lang/perl-5.44.0", "dev-python/requests-2.32.0", "dev-perl/uri-5.30", "net-misc/curl-8.5.0", "sys-devel/gcc-15.2.0"):
            self.assertIn(want, got)
        self.assertFalse([x for x in got if "ambig" in x or "nowhere" in x])
        self.assertEqual(len([x for x in got if x.startswith("sys-devel/gcc-")]), 1)     # gcc and gcc-libs are one Gentoo package

    def test_alternatives_pacman_already_satisfies_are_provided(self):
        got = sp.generate(self.env)["provided"]
        self.assertFalse([x for x in got if "app-alternatives" in x])     # nothing in this root owns /usr/bin/lex
        q = Path(self.r, "var/lib/pacman/local/flex-2.6.4-1"); q.mkdir(parents=True)
        (q / "files").write_text("%FILES%\nusr/bin/flex\nusr/bin/lex\n")
        got = sp.generate(self.env)["provided"]
        self.assertIn("app-alternatives/lex-0", got); self.assertNotIn("app-alternatives/yacc-0", got)

    def test_autotools_versions_are_named_for_the_eclass(self):
        for n, v in (("automake", "1:1.18.1-2"), ("autoconf", "2.72-1")):
            q = Path(self.r, f"var/lib/pacman/local/{n}-{v.split(':')[-1]}"); q.mkdir(parents=True)
            (q / "files").write_text(f"%FILES%\nusr/bin/{n}\n")
        sp.generate(self.env)
        self.assertEqual(Path(self.r, "etc/portage/sunshine-provided.conf").read_text().split("\n")[3:5],
                         ['WANT_AUTOMAKE="1.18"', 'WANT_AUTOCONF="2.72"'])
        conf = Path(self.r, "etc/portage/sunshine-provided.conf").read_text()
        self.assertIn('LIBDIR_amd64="lib"', conf)                         # Arch has no /usr/lib64
        self.assertIn('FEATURES="-multilib-strict"', conf)

    def test_python_exec_cannot_write_the_pacman_owned_python_links(self):
        sp.generate(self.env)
        self.assertIn("dev-lang/python-exec -native-symlinks", Path(self.r, "etc/portage/profile/package.use.force").read_text())
        self.assertIn("dev-lang/python-exec -native-symlinks", Path(self.r, "etc/portage/package.use/sunshine-python-exec").read_text())

    def test_python_exec_is_installed_first_when_missing(self):
        Path(self.r, "var/db/repos/gentoo/dev-lang/python-exec").mkdir(parents=True)
        plan = translate(["-S", "--noconfirm", "tree"], self.env)
        self.assertEqual(plan.commands[0][:4], ["emerge", "--oneshot", "--noreplace", "--verbose"])
        self.assertEqual(plan.commands[0][-1], "dev-lang/python-exec"); self.assertEqual(len(plan.commands), 2)
        self.assertEqual(translate(["-Syu", "--noconfirm"], self.env).commands[-2][-1], "dev-lang/python-exec")
        Path(self.r, "usr/lib/python-exec").mkdir(parents=True); Path(self.r, "usr/lib/python-exec/python-exec2").write_text("")
        self.assertEqual(len(translate(["-S", "--noconfirm", "tree"], self.env).commands), 1)

    def test_python_exec_step_is_skipped_without_a_tree(self):
        self.assertEqual(len(translate(["-S", "--noconfirm", "tree"], self.env).commands), 1)

    def test_build_account_is_provided(self):
        Path(self.r, "etc").mkdir(exist_ok=True)
        Path(self.r, "etc/group").write_text("root:x:0:\nportage:x:250:\n"); Path(self.r, "etc/passwd").write_text("portage:x:250:250::/:/x\n")
        got = sp.generate(self.env)["provided"]
        self.assertIn("acct-group/portage-0", got); self.assertIn("acct-user/portage-0", got)

    def test_a_package_that_provides_another_name_counts(self):
        q = Path(self.r, "var/lib/pacman/local/gentoo-sandbox-2.51-1"); q.mkdir(parents=True)
        (q / "files").write_text("%FILES%\nusr/bin/sandbox\n")
        (q / "desc").write_text("%NAME%\ngentoo-sandbox\n\n%PROVIDES%\nsandbox=2.51\nlibsandbox.so=1-64\n\n%DEPENDS%\nglibc\n")
        Path(self.r, "var/db/repos/gentoo/sys-apps/sandbox").mkdir(parents=True)
        Path(self.r, "var/db/repos/gentoo/sys-apps/sandbox/x").write_text("")
        got = sp.generate(self.env)["provided"]
        self.assertIn("sys-apps/sandbox-2.51", got); self.assertFalse([x for x in got if ".so" in x])

    def test_detects_double_ownership(self):
        with open(self.r + "/var/db/pkg/net-misc/curl-8.5.0-r1/CONTENTS", "a") as f: f.write("obj /usr/bin/bash abc 1\n")
        self.assertEqual(sp.generate(self.env)["owned_twice"], ["/usr/bin/bash"])

    def test_gentoo_version(self):
        for a, b in (("1:2.3.4-5", "2.3.4"), ("1.0.r5-1", "1.0"), ("2.0rc1-1", "2.0"), ("3.12.1-1.1", "3.12.1"), ("1.2_p3-1", "1.2_p3")):
            self.assertEqual(sp.gentoo_version(a), b, a)

    def test_guard_script_blocks_collision(self):
        r = mkroot(); d = tempfile.mkdtemp()
        os.makedirs(d + "/usr/bin"); Path(d + "/usr/bin/bash").touch()
        lst = r + "/pl"; Path(lst).write_text("/usr/bin/bash\n"); os.utime(lst, (2**31, 2**31))
        script = Path(HERE, "../data/bashrc.sunshine").read_text().replace("/var/lib/sunshine-portage/pacman-files", lst)
        pre = "die(){ echo DIE; exit 9; }; eerror(){ :; }; CATEGORY=a PF=b; EBUILD_PHASE=preinst; D=%s;\n"
        run = lambda D: subprocess.run(["bash", "-c", pre % D + script], capture_output=True, text=True)
        self.assertEqual(run(d).returncode, 9)
        os.remove(d + "/usr/bin/bash"); Path(d + "/usr/bin/other").touch()
        self.assertEqual(run(d).returncode, 0)



class Setup(unittest.TestCase):
    def setUp(self):
        self.r = mkroot(); self.fake = FakeSystem(self.r); self.fake.tree(); self.env = self.fake.env()

    def test_setup_idempotent(self):
        for _ in range(2): self.assertEqual(setup.main(["--binhost"], self.env), 0)
        mk = Path(self.r + "/etc/portage/make.conf").read_text()
        self.assertEqual(mk.count("source /etc/portage/sunshine.conf"), 1)
        features = Path(self.r + "/etc/portage/sunshine.conf").read_text()
        self.assertIn("getbinpkg", features)
        self.assertIn("userpriv", features)
        self.assertTrue(os.readlink(self.r + "/etc/portage/make.profile").endswith("23.0/systemd"))
        self.assertIn("binpackages/23.0/", Path(self.r + "/etc/portage/binrepos.conf/gentoobinhost.conf").read_text())

    def test_setup_creates_portage_user_when_it_is_missing(self):
        self.fake.no_user = True
        self.assertEqual(setup.main([], self.env), 0)
        self.assertIn(["groupadd", "--system", "portage"], self.fake.calls("groupadd"))
        self.assertIn(["useradd", "--system", "--gid", "portage", "--home-dir", "/var/tmp/portage",
                       "--shell", "/usr/bin/nologin", "portage"], self.fake.calls("useradd"))
        self.assertIn("userpriv", Path(self.r + "/etc/portage/sunshine.conf").read_text())

    def test_setup_refuses_if_the_portage_build_user_is_root(self):
        self.fake.portage_uid = "0"
        self.assertEqual(setup.main([], self.env), 1)
        self.assertFalse(Path(self.r + "/etc/portage/sunshine.conf").exists())

    def test_setup_refuses_if_effective_features_drop_userpriv(self):
        self.fake.features = "collision-protect protect-owned -userpriv"
        self.assertEqual(setup.main([], self.env), 1)
        self.assertFalse(self.fake.calls("emerge"))

    def test_setup_refuses_if_portage_username_is_root(self):
        self.fake.portage_username = "root"
        self.assertEqual(setup.main([], self.env), 1)
        self.assertFalse(self.fake.calls("emerge"))


if __name__ == "__main__":
    unittest.main()


class SyncChoice(unittest.TestCase):
    def test_webrsync_when_rsync_blocked(self):
        r = mkroot(); fake = FakeSystem(r); fake.tree(); env = fake.env()
        setup.main(["--webrsync"], env)
        self.assertIn("sync-type = webrsync", Path(r + "/etc/portage/repos.conf/gentoo.conf").read_text())
        setup.main([], env)
        self.assertIn("sync-type = rsync", Path(r + "/etc/portage/repos.conf/gentoo.conf").read_text())


class ProvidedQuery(unittest.TestCase):
    """Portage's has_version/best_version cannot see package.provided; the bashrc hook asks sunshine-portage instead."""
    def setUp(self):
        self.r = tempfile.mkdtemp(); self.env = Env(root=self.r)
        Path(self.r, "etc/portage/profile").mkdir(parents=True)
        Path(self.r, "etc/portage/profile/package.provided").write_text(
            "# comment\ndev-lang/python-3.14.10\ndev-libs/openssl-3.5.1\ndev-python/setuptools-80.9.0\napp-misc/odd-1.0\n")
        cache = Path(self.r, "var/db/repos/gentoo/metadata/md5-cache/dev-libs"); cache.mkdir(parents=True)
        (cache / "openssl-3.5.1").write_text("EAPI=8\nSLOT=0/3\n")

    def test_provided_packages_have_their_slots(self):
        got = {cp: (v, s) for cp, v, s in sp.provided_packages(self.env)}
        self.assertEqual(got["dev-lang/python"], ("3.14.10", "3.14"))        # python's slot is major.minor
        self.assertEqual(got["dev-libs/openssl"], ("3.5.1", "0/3"))           # from the tree's metadata cache
        self.assertEqual(got["dev-python/setuptools"], ("80.9.0", ""))        # unknown: trust the slot that is asked for
        self.assertNotIn("# comment", got)

    def test_no_provided_file_means_nothing_is_provided(self):
        self.assertEqual(sp.provided_packages(Env(root=tempfile.mkdtemp())), [])

    @unittest.skipUnless(__import__("importlib.util").util.find_spec("portage"), "needs Portage's python modules (the container test covers it)")
    def test_atoms(self):
        q = lambda *a: sp.provided_query("has", list(a), self.env)[0]
        self.assertEqual(q("-b", "dev-lang/python:3.14"), 0)
        self.assertEqual(q("dev-lang/python:3.13"), 1)                      # another slot is not installed
        self.assertEqual(q(">=dev-lang/python-3.12"), 0); self.assertEqual(q("<dev-lang/python-3.10"), 1)
        self.assertEqual(q("dev-lang/python:3.14[xml(+)]"), 0)              # USE dependencies cannot be checked: trust pacman's build
        self.assertEqual(q("dev-libs/openssl:0/3"), 0); self.assertEqual(q("dev-libs/openssl:0/4"), 1)
        self.assertEqual(q("dev-python/setuptools:0"), 0)
        self.assertEqual(q("dev-python/nothing"), 1); self.assertEqual(q("!dev-lang/python"), 1); self.assertEqual(q("not an atom"), 1)
        self.assertEqual(sp.provided_query("best", [">=dev-lang/python-3.12"], self.env), (0, "dev-lang/python-3.14.10\n"))


class BashrcHook(unittest.TestCase):
    """The hook, run by a real bash with a stand-in for Portage's helper (which names the IPC command after its caller)."""
    def run_hook(self, body):
        d = tempfile.mkdtemp()
        Path(d, "asksp").write_text('#!/bin/sh\necho "asked $*" >&2\neval "atom=\\${$#}"; [ "$atom" = "dev-lang/python:3.14" ] && { [ "$1" = best-version ] && echo dev-lang/python-3.14.10; exit 0; }\nexit 1\n')
        os.chmod(Path(d, "asksp"), 0o755)
        script = f'''
___best_version_and_has_version_common() {{ echo "ipc ${{FUNCNAME[1]}} $*" >&2; [[ $* == *dev-libs/real* ]] && {{ [[ ${{FUNCNAME[1]}} == best_version ]] && echo dev-libs/real-1; return 0; }}; return 1; }}
has_version() {{ ___best_version_and_has_version_common "$@"; }}
best_version() {{ ___best_version_and_has_version_common "$@"; }}
export SUNSHINE_PORTAGE_BIN={d}/asksp
source {HERE}/../data/bashrc.sunshine
{body}'''
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True)

    def test_installed_package_is_answered_by_portage_alone(self):
        r = self.run_hook("has_version dev-libs/real; echo rc=$?")
        self.assertIn("rc=0", r.stdout); self.assertNotIn("asked", r.stderr)
        self.assertIn("ipc has_version", r.stderr)                           # the original caller name reaches the helper

    def test_provided_package_is_found_after_portage_says_no(self):
        r = self.run_hook("has_version -b dev-lang/python:3.14; echo rc=$?; has_version dev-lang/python:3.99; echo rc=$?")
        self.assertEqual(r.stdout.split(), ["rc=0", "rc=1"])

    def test_best_version_prints_portages_answer_or_the_provided_one(self):
        r = self.run_hook("best_version dev-libs/real; best_version dev-lang/python:3.14; best_version dev-nothing/x; echo rc=$?")
        self.assertEqual(r.stdout.split(), ["dev-libs/real-1", "dev-lang/python-3.14.10", "rc=0"])
        self.assertIn("ipc best_version", r.stderr)

    def test_sourcing_twice_does_not_stack_wrappers(self):
        r = self.run_hook(f"source {HERE}/../data/bashrc.sunshine; declare -f has_version | grep -c _sp_provided; has_version dev-lang/python:3.14; echo rc=$?")
        self.assertEqual(r.stdout.split(), ["1", "rc=0"])


if __name__ == "__main__":
    unittest.main()
