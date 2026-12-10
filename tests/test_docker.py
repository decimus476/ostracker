# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""The container's start script (packaging/docker/entrypoint.sh), run here as a plain user with
temporary folders in place of /data and /config: the download folder is set to /data, a run
without a command stops with a hint while nothing is followed, and other commands are passed
on. Offline. (The image itself is built and tried in .github/workflows/docker.yml.)

Run from the project folder:  python3 -m unittest discover -s tests
"""
import _isolate  # noqa: F401  (first: throwaway settings folders)
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "packaging" / "docker" / "entrypoint.sh"


@unittest.skipUnless(shutil.which("sh"), "no sh")
class Entrypoint(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data, self.config = Path(tmp.name) / "data", Path(tmp.name) / "config"
        self.data.mkdir()
        self.config.mkdir()

    def run_it(self, *args):
        env = {"PATH": os.environ["PATH"], "PUID": str(os.getuid()), "PGID": str(os.getgid()),
               "XDG_CONFIG_HOME": str(self.config), "XDG_CACHE_HOME": str(self.config / "cache"),
               "HOME": str(self.config), "OSTRACKER_APP": str(ROOT), "OSTRACKER_DATA": str(self.data)}
        return subprocess.run(["sh", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60)

    def settings(self):
        return json.loads((self.config / "ostracker" / "settings.json").read_text())

    def test_nothing_followed(self):
        r = self.run_it()
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("you don't follow anything yet", r.stdout)
        self.assertEqual(self.settings()["root"], str(self.data))

    def test_commands_are_passed_on(self):
        r = self.run_it("folder")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, str(self.data)), r.stderr)
        r = self.run_it("--version")
        self.assertTrue(r.stdout.startswith("OS Tracker "), r.stdout + r.stderr)

    def test_folder_comes_back_to_data(self):
        self.run_it("folder")
        s = self.settings()
        s["root"] = "/elsewhere"
        (self.config / "ostracker" / "settings.json").write_text(json.dumps(s))
        self.run_it("folder")
        self.assertEqual(self.settings()["root"], str(self.data))


if __name__ == "__main__":
    unittest.main()
