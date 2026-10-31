"""Exercise save recovery using only synthetic data in a temporary directory."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
HOST = RUNTIME / "host"
NATIVE_TESTS = HOST / "tests"
GAME = "0100C2500FC20000"


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("clang"),
                     "the host save implementation requires macOS and clang")
class SaveRestartTests(unittest.TestCase):
    def test_commits_survive_fresh_process_and_failed_write(self):
        # Never inherit a caller's save, cloud, profile or fault-injection settings.
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("DM_") and k not in ("PYTHONPATH", "PYTHONHOME")}
        with tempfile.TemporaryDirectory(prefix="splatoon-save-test-") as temp:
            temp = Path(temp)
            env["TMPDIR"] = str(temp)
            subprocess.run([sys.executable, str(RUNTIME / "games/game.py"),
                            "header", GAME, str(temp / "game_profile.h")],
                           env=env, check=True, capture_output=True, text=True)
            binary = temp / "save_restart"
            subprocess.run(["clang", "-O1", "-Wall", "-Werror", "-Wno-unused-function",
                            f"-I{HOST}", f"-I{temp}",
                            f"-I{RUNTIME / 'games' / GAME}", "-o", str(binary),
                            str(NATIVE_TESTS / "t_splatoon_save_restart.c"),
                            str(NATIVE_TESTS / "t_fs_stub.c"),
                            str(HOST / "hle_bigstack.c"), str(HOST / "save_sync.c")],
                           env=env, check=True, capture_output=True, text=True)
            result = subprocess.run([str(binary)], env=env, check=True,
                                    capture_output=True, text=True, timeout=60)
            self.assertIn("4 independent process stages passed", result.stdout)


if __name__ == "__main__":
    unittest.main()
