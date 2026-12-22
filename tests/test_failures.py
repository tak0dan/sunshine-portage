# SPDX-License-Identifier: GPL-3.0-or-later
"""Every test here reproduces a way the 0.1.0 code reported success (or merged files) although something had failed."""
import io, os, shutil, subprocess, sys, tempfile, time, types, unittest
from unittest import mock
from pathlib import Path
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import sunshine_portage as sp
from sunshine_portage import Env, translate, run_plan, setup
from test_portage import mkroot, FakeSystem

CLI = os.path.join(HERE, "../bin/sunshine-portage")
LIST = "/var/lib/sunshine-portage/pacman-files"


class OwnershipMap(unittest.TestCase):
    def setUp(self):
        self.r = mkroot(); self.env = Env(root=self.r)

    def test_missing_pacman_database_is_an_error_not_an_empty_list(self):
        shutil.rmtree(self.r + "/var/lib/pacman")
        with self.assertRaises(sp.MapError):
            sp.generate(self.env)
        self.assertFalse(os.path.exists(self.r + LIST))

    def test_broken_package_entry_drops_the_old_list(self):
        sp.generate(self.env)
        os.remove(self.r + "/var/lib/pacman/local/glibc-2.40-1/files")
        with self.assertRaises(sp.MapError):
            sp.generate(self.env)
        self.assertFalse(os.path.exists(self.r + LIST), "a stale list must not survive a failed refresh")

    def test_database_version_file_is_not_a_package(self):
        Path(self.r + "/var/lib/pacman/local/ALPM_DB_VERSION").write_text("9\n")
        sp.generate(self.env)

    def test_merged_usr_aliases_count_as_the_same_file(self):
        with open(self.r + "/var/db/pkg/net-misc/curl-8.5.0-r1/CONTENTS", "a") as f: f.write("obj /bin/bash abc 1\n")
        self.assertEqual(sp.generate(self.env)["owned_twice"], ["/usr/bin/bash"])

    def test_check_without_pacman_database_does_not_say_ok(self):
        shutil.rmtree(self.r + "/var/lib/pacman")
        p = self.cli("check")
        self.assertNotEqual(p.returncode, 0); self.assertNotIn("ok:", p.stdout)

    def test_map_exits_nonzero_when_a_file_is_owned_twice(self):
        with open(self.r + "/var/db/pkg/net-misc/curl-8.5.0-r1/CONTENTS", "a") as f: f.write("obj /usr/bin/bash abc 1\n")
        self.assertEqual(self.cli("map").returncode, 1)

    def cli(self, *a):
        return subprocess.run([sys.executable, CLI, *a], capture_output=True, text=True,
                              env=dict(os.environ, SUNSHINE_PORTAGE_ROOT=self.r))


class Guard(unittest.TestCase):
    def setUp(self):
        self.r = mkroot(); self.img = tempfile.mkdtemp()

    def run_guard(self, *files, extra=""):
        for f in files:
            os.makedirs(os.path.dirname(self.img + f), exist_ok=True); Path(self.img + f).touch()
        script = Path(HERE, "../data/bashrc.sunshine").read_text()
        script = script.replace("/var/lib/", self.r + "/var/lib/")
        pre = 'die(){ echo "DIE $*"; exit 9; }; eerror(){ :; }; CATEGORY=a PF=b; EBUILD_PHASE=preinst; D=%s;\n' % self.img
        return subprocess.run(["bash", "-c", pre + extra + script], capture_output=True, text=True).returncode

    def test_fresh_list_allows_a_new_file(self):
        sp.generate(Env(root=self.r))
        self.assertEqual(self.run_guard("/usr/bin/new"), 0)

    def test_no_list_refuses(self):
        self.assertEqual(self.run_guard("/usr/bin/new"), 9)

    def test_empty_list_refuses(self):
        os.makedirs(self.r + "/var/lib/sunshine-portage"); Path(self.r + LIST).touch()
        self.assertEqual(self.run_guard("/usr/bin/new"), 9)

    def test_list_older_than_the_pacman_database_refuses(self):
        sp.generate(Env(root=self.r))
        os.utime(self.r + LIST, (1, 1))
        self.assertEqual(self.run_guard("/usr/bin/new"), 9)

    def test_alias_path_is_still_a_collision(self):
        sp.generate(Env(root=self.r))
        self.assertEqual(self.run_guard("/bin/bash"), 9)

    def test_failing_comparison_refuses(self):
        sp.generate(Env(root=self.r))
        self.assertEqual(self.run_guard("/usr/bin/new", extra="comm(){ return 2; }\n"), 9)


class Setup(unittest.TestCase):
    def setUp(self):
        self.r = mkroot(); self.fake = FakeSystem(self.r); self.env = self.fake.env()
        self.fake.tree()

    def run_setup(self, *a):
        return setup.main(list(a), self.env)

    def conf(self, p):
        return os.path.exists(self.r + "/etc/portage/" + p)

    def test_complete_setup_succeeds(self):
        self.assertEqual(self.run_setup("--binhost"), 0)

    def test_prefixed_portage_is_refused(self):
        self.fake.prefix = "/usr"
        self.assertNotEqual(self.run_setup(), 0)
        self.assertFalse(self.conf("repos.conf/gentoo.conf"))

    def test_missing_download_tool_is_refused(self):
        self.fake.missing.add("wget")     # Portage's default fetcher; without it every install fails after a "successful" setup
        self.assertEqual(self.run_setup("--sync"), 1)

    def test_missing_gtar_is_refused(self):
        self.fake.missing.add("gtar")     # Portage unpacks with `gtar`, the name Gentoo gives GNU tar; Arch only has `tar`
        self.assertEqual(self.run_setup("--sync"), 1)

    def test_missing_sandbox_is_refused_not_silently_unsandboxed(self):
        self.fake.missing.add("sandbox")  # Portage then prints "Problem with sandbox binary. Disabling" and builds unconfined
        self.assertEqual(self.run_setup("--sync"), 1)
        self.assertFalse(self.conf("repos.conf/gentoo.conf"))

    def test_broken_portageq_is_refused(self):
        self.fake.fail.add("portageq")
        self.assertNotEqual(self.run_setup(), 0)

    def test_missing_release_key_is_refused(self):
        os.remove(self.r + setup.KEY)
        self.assertNotEqual(self.run_setup(), 0)

    def test_missing_gemato_is_refused(self):
        self.fake.gemato = False
        self.assertNotEqual(self.run_setup(), 0)

    def test_binhost_without_getuto_is_refused_and_not_configured(self):
        self.fake.missing.add("getuto")
        self.assertNotEqual(self.run_setup("--binhost"), 0)
        self.assertFalse(self.conf("binrepos.conf/gentoobinhost.conf"))

    def test_failing_getuto_is_refused(self):
        self.fake.fail.add("getuto")
        self.assertNotEqual(self.run_setup("--binhost"), 0)
        self.assertFalse(self.conf("binrepos.conf/gentoobinhost.conf"))

    def test_binary_packages_require_signatures(self):
        self.run_setup("--binhost")
        self.assertIn("binpkg-request-signature", Path(self.r + "/etc/portage/sunshine.conf").read_text())

    def test_without_a_tree_setup_is_incomplete(self):
        shutil.rmtree(self.r + "/var/db/repos/gentoo")
        self.assertNotEqual(self.run_setup(), 0)

    def test_failed_sync_is_an_error(self):
        self.fake.fail.add("emerge")
        self.assertNotEqual(self.run_setup("--sync"), 0)

    def test_sync_that_leaves_no_tree_is_an_error(self):
        shutil.rmtree(self.r + "/var/db/repos/gentoo")
        self.assertNotEqual(self.run_setup("--sync"), 0)

    def test_sync_then_profile(self):
        shutil.rmtree(self.r + "/var/db/repos/gentoo")
        self.fake.sync_creates_tree = True
        self.assertEqual(self.run_setup("--sync"), 0)
        self.assertTrue(os.readlink(self.r + "/etc/portage/make.profile").endswith("systemd"))

    def test_bad_ownership_map_is_an_error(self):
        shutil.rmtree(self.r + "/var/lib/pacman")
        self.assertNotEqual(self.run_setup(), 0)

    def test_double_ownership_is_an_error(self):
        with open(self.r + "/var/db/pkg/net-misc/curl-8.5.0-r1/CONTENTS", "a") as f: f.write("obj /usr/bin/bash abc 1\n")
        self.assertNotEqual(self.run_setup(), 0)

    def test_missing_guard_file_stops_the_merge(self):
        self.run_setup()
        line = [l for l in Path(self.r + "/etc/portage/bashrc").read_text().splitlines() if "bashrc.sunshine" in l][0]
        r = subprocess.run(["bash", "-c", "die(){ exit 9; }\n" + line.replace("/usr/share/", "/nonexistent/")], capture_output=True)
        self.assertEqual(r.returncode, 9)

    def test_user_creation_failure_is_an_error(self):
        self.fake.fail |= {"groupadd", "useradd"}; self.fake.no_user = True
        with self.assertRaises(setup.SetupError):
            setup.ensure_user(self.env)


class Run(unittest.TestCase):
    def setUp(self):
        self.r = mkroot(); self.fake = FakeSystem(self.r); self.env = self.fake.env()

    def run_(self, *a):
        err = io.StringIO()
        return run_plan(translate(list(a), self.env), io.StringIO(), err, env=self.env), err.getvalue()

    def test_install_refused_without_ownership_list(self):
        rc, err = self.run_("-S", "--noconfirm", "tree")
        self.assertNotEqual(rc, 0); self.assertEqual(self.fake.calls("emerge"), [])

    def guarded(self):
        sp.generate(self.env)
        os.makedirs(self.r + "/etc/portage", exist_ok=True)
        Path(self.r + "/etc/portage/bashrc").write_text("source /usr/share/sunshine-portage/bashrc.sunshine || die x\n")

    def test_install_without_pacman_is_midra_and_runs(self):
        shutil.rmtree(self.r + "/var/lib/pacman")
        self.assertEqual(self.run_("-S", "--noconfirm", "tree")[0], 0)

    def test_install_refused_with_prefixed_portage(self):
        self.guarded(); self.fake.prefix = "/usr"
        rc, err = self.run_("-S", "--noconfirm", "tree")
        self.assertNotEqual(rc, 0); self.assertEqual(self.fake.calls("emerge"), [])

    def test_install_runs_when_guarded(self):
        self.guarded()
        self.assertEqual(self.run_("-S", "--noconfirm", "tree")[0], 0)
        self.assertEqual(len(self.fake.calls("emerge")), 1)

    def test_root_install_refuses_when_userpriv_is_disabled(self):
        self.guarded(); self.fake.features = "collision-protect protect-owned -userpriv"
        with mock.patch("sunshine_portage.os.geteuid", return_value=0):
            rc, err = self.run_("-S", "--noconfirm", "tree")
        self.assertNotEqual(rc, 0)
        self.assertIn("userpriv", err)
        self.assertEqual(self.fake.calls("emerge"), [])

    def test_killed_command_is_a_positive_failure_status(self):
        self.guarded(); self.fake.emerge_rc = -9
        self.assertEqual(self.run_("-S", "--noconfirm", "tree")[0], 137)

    def test_clean_without_eclean_does_not_pretend(self):
        self.assertTrue(translate(["-Sc"], Env(root=self.r, which=lambda n: None)).error)

    def test_info_without_target_is_an_error(self):
        self.assertTrue(translate(["-Si"], self.env).error)


if __name__ == "__main__":
    unittest.main()
