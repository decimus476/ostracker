# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Releases: CHANGELOG.md and packaging/changelog.py (used by packaging/release.sh and the release
workflow), and packaging/version.sh. Offline.

Run from the project folder:  python3 -m unittest discover -s tests
"""
import _isolate  # noqa: F401  (first: throwaway settings folders)
import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import ostracker  # noqa: E402

spec = importlib.util.spec_from_file_location("changelog", ROOT / "packaging" / "changelog.py")
changelog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(changelog)


class Changelog(unittest.TestCase):
    TEXT = ("# Changelog\n\nIntro.\n\n## Unreleased\n\n- New thing\n\n"
            "## 0.2.0 (2026-12-20)\n\n- Docker image\n  **on** two lines\n\n"
            "## 0.1.0 (2026-12-10)\n\n- First\n- Command\nline\n\nEarlier versions: see the commit history.\n")

    def test_notes(self):
        self.assertEqual(changelog.notes(self.TEXT, "0.2.0"), "- Docker image **on** two lines")
        self.assertEqual(changelog.notes(self.TEXT, "0.1.0"), "- First\n- Command line")    # not the footer
        self.assertEqual(changelog.notes(self.TEXT, "0.0.9"), "")

    def test_release(self):
        out = changelog.release(self.TEXT, "0.3.0", today="2027-01-05")
        self.assertIn("## 0.3.0 (2027-01-05)\n\n- New thing", out)
        self.assertNotIn("Unreleased", out)
        self.assertEqual(changelog.notes(out, "0.3.0"), "- New thing")
        with self.assertRaises(SystemExit):                    # nothing written for it yet
            changelog.release(out, "0.4.0")
        with self.assertRaises(SystemExit):                    # already released
            changelog.release(self.TEXT, "0.2.0")

    def test_this_version_has_notes(self):
        """The real CHANGELOG.md: this version's notes are there (the release workflow needs
        them), or new ones are waiting under Unreleased."""
        text = changelog.FILE.read_text(encoding="utf-8")
        self.assertTrue(changelog.notes(text, ostracker.__version__) or changelog.sections(text).get("Unreleased"),
                        f"CHANGELOG.md has no notes for {ostracker.__version__} and nothing under Unreleased")

    def test_version_script(self):
        out = subprocess.run(["sh", str(ROOT / "packaging" / "version.sh")], capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout.strip(), ostracker.__version__)


if __name__ == "__main__":
    unittest.main()
