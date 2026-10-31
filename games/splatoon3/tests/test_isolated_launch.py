"""Exercise the experimental launcher core with a synthetic host, never a game."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


MAC = Path(__file__).resolve().parents[1] / "mac"
NS = "org.macnativegames.splatoon3.experimental-v1"
RUNNER = r'''
#include "isolated_launch.h"
int main(int argc, char **argv) {
    return argc == 3 ? s3_isolated_launch(argv[1], argv[2]) : 2;
}
'''
HOST = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
int main(int argc, char **argv) {
    const char *save = getenv("DM_SAVE"), *root = getenv("DM_ROOT");
    if (argc != 2 || !save || !root || getenv("DM_SAVE_SYNC") || getenv("DM_TEST_FS_FAIL") ||
        getenv("DM_GAMES_DIR") || getenv("DYLD_LIBRARY_PATH")) return 10;
    char path[4096], hold[4096], ready[4096], cwd[4096];
    if (!getcwd(cwd, sizeof cwd) || strcmp(cwd, root)) return 11;
    if (snprintf(path, sizeof path, "%s/progress", save) >= sizeof path ||
        snprintf(hold, sizeof hold, "%s/hold", argv[1]) >= sizeof hold ||
        snprintf(ready, sizeof ready, "%s/ready", save) >= sizeof ready) return 12;
    FILE *f = fopen(path, "r"); int value = 0;
    if (f) { if (fscanf(f, "%d", &value) != 1) return 13; fclose(f); }
    f = fopen(path, "w"); if (!f || fprintf(f, "%d", value + 1) < 0 || fclose(f)) return 14;
    f = fopen(ready, "w"); if (!f || fclose(f)) return 15;
    while (!access(hold, F_OK)) usleep(50000);
    return 0;
}
'''


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("clang"),
                     "the launcher core requires macOS and clang")
class IsolatedLaunchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory(prefix="s3-launch-build-")
        cls.build_path = Path(cls.build.name)
        for name, source in (("runner.c", RUNNER), ("fake_host.c", HOST)):
            (cls.build_path / name).write_text(source)
        cls.runner = cls.build_path / "runner"
        cls.host = cls.build_path / "fake_host"
        common = ["clang", "-Wall", "-Werror", "-O1"]
        subprocess.run(common + [f"-I{MAC}", str(cls.build_path / "runner.c"),
                                 str(MAC / "isolated_launch.c"), "-o", str(cls.runner)],
                       check=True, capture_output=True, text=True)
        subprocess.run(common + [str(cls.build_path / "fake_host.c"), "-o", str(cls.host)],
                       check=True, capture_output=True, text=True)

    @classmethod
    def tearDownClass(cls):
        cls.build.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="s3-launch-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.support = self.root / "support"
        self.support.mkdir()
        self.resources = self.root / "bundle/Contents/Resources"
        (self.resources / "dm").mkdir(parents=True)
        macos = self.resources.parent / "MacOS"
        macos.mkdir()
        shutil.copyfile(self.host, macos / "dmhost")
        (macos / "dmhost").chmod(0o755)
        self.old = self.root / "existing-save"
        self.old.mkdir()
        (self.old / "data").write_text("original")
        self.cloud = self.root / "cloud"
        self.cloud.mkdir()
        (self.cloud / "data").write_text("cloud-original")
        self.home = self.root / "home"
        preference = self.home / "Library/Preferences/experimental-cloud.txt"
        preference.parent.mkdir(parents=True)
        preference.write_text(str(self.cloud))
        self.env = os.environ.copy()
        self.env.update(HOME=str(self.home), DM_SAVE=str(self.old), DM_SAVE_SYNC=str(self.cloud),
                        DM_TEST_FS_FAIL="write:1:28", DM_GAMES_DIR=str(self.old),
                        DYLD_LIBRARY_PATH="/nonexistent/test-libraries")

    def run_launcher(self):
        return subprocess.run([str(self.runner), str(self.support), str(self.resources)],
                              env=self.env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=10)

    def assert_originals(self):
        self.assertEqual((self.old / "data").read_text(), "original")
        self.assertEqual((self.cloud / "data").read_text(), "cloud-original")
        self.assertEqual(sorted(p.name for p in self.old.iterdir()), ["data"])
        self.assertEqual(sorted(p.name for p in self.cloud.iterdir()), ["data"])

    def test_persistent_save_and_forbidden_environment_are_isolated(self):
        self.assertEqual(self.run_launcher().returncode, 0)
        self.assertEqual(self.run_launcher().returncode, 0)
        self.assertEqual((self.support / NS / "save/progress").read_text(), "2")
        self.assert_originals()

    def test_unclaimed_namespace_is_never_adopted(self):
        collision = self.support / NS
        collision.mkdir()
        (collision / "data").write_text("keep")
        self.assertNotEqual(self.run_launcher().returncode, 0)
        self.assertEqual(sorted(p.name for p in collision.iterdir()), ["data"])
        self.assertEqual((collision / "data").read_text(), "keep")
        self.assert_originals()

    def test_namespace_symlink_is_refused(self):
        (self.support / NS).symlink_to(self.old, target_is_directory=True)
        self.assertNotEqual(self.run_launcher().returncode, 0)
        self.assert_originals()

    def test_invalid_identity_or_save_symlink_is_refused(self):
        self.assertEqual(self.run_launcher().returncode, 0)
        namespace = self.support / NS
        (namespace / ".identity").write_text("unexpected owner marker")
        self.assertNotEqual(self.run_launcher().returncode, 0)
        self.assertEqual((namespace / "save/progress").read_text(), "1")
        self.assert_originals()
        (namespace / ".identity").write_text("MacNativeGames Splatoon 3 experimental save v1\n")
        shutil.rmtree(namespace / "save")
        (namespace / "save").symlink_to(self.old, target_is_directory=True)
        self.assertNotEqual(self.run_launcher().returncode, 0)
        self.assert_originals()

    def test_lock_symlink_is_refused(self):
        self.assertEqual(self.run_launcher().returncode, 0)
        lock = self.support / NS / ".launch-lock"
        lock.unlink()
        lock.symlink_to(self.cloud / "data")
        self.assertNotEqual(self.run_launcher().returncode, 0)
        self.assertEqual((self.support / NS / "save/progress").read_text(), "1")
        self.assert_originals()

    def test_concurrent_host_keeps_lock_after_launcher_is_killed(self):
        hold = self.resources / "dm/hold"
        hold.touch()
        proc = subprocess.Popen([str(self.runner), str(self.support), str(self.resources)],
                                env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        ready = self.support / NS / "save/ready"
        deadline = time.monotonic() + 10
        while not ready.exists() and time.monotonic() < deadline and proc.poll() is None:
            time.sleep(.05)
        self.assertTrue(ready.exists(), "synthetic host did not start")
        self.assertNotEqual(self.run_launcher().returncode, 0)
        proc.kill()
        proc.wait(timeout=5)
        self.assertNotEqual(self.run_launcher().returncode, 0)
        hold.unlink()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if self.run_launcher().returncode == 0:
                break
            time.sleep(.05)
        else:
            self.fail("synthetic host did not release its lock after exit")
        self.assertEqual((self.support / NS / "save/progress").read_text(), "2")
        self.assert_originals()


if __name__ == "__main__":
    unittest.main()
