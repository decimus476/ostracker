# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
# (copied from Emu Tracker 1.9.1's tests/test_data_location.py)
"""Where OS Tracker keeps its data: this computer by default, or a chosen folder (e.g. with the
collection on a drive or NAS), with the token and cache each on this computer or with the data.
The app and the command line both find their files through app_dirs() / token_file(), so these
decide where everything is read and written.

Run from the project folder:  python3 -m unittest discover -s tests
"""
import _isolate  # noqa: F401  (first: throwaway settings folders)
import json
import os
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from ostracker import tracker as T  # noqa: E402


class DataLocation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.home = self.tmp / "config"          # this computer's settings folder
        self.home_cache = self.tmp / "cache"
        self.nas = self.tmp / "nas" / "app-data"   # a chosen data folder
        patches = [mock.patch.object(T, "default_app_dirs", return_value=(self.home, self.home_cache)),
                   mock.patch.object(T, "DATA_FALLBACK", False)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_default_is_this_computer(self):
        self.assertEqual(T.data_location(), T.DATA_DEFAULTS)
        self.assertEqual(T.app_dirs(), (self.home, self.home_cache))
        self.assertEqual(T.token_file(), self.home / T.TOKEN_FILE)
        self.assertFalse(T.token_kept_apart())
        self.assertIsNone(T.data_folder_missing())

    def test_data_folder_with_token_and_cache_on_this_computer(self):
        self.nas.mkdir(parents=True)
        T.save_data_location(self.nas)
        self.assertTrue((self.home / T.DATA_POINTER).is_file())   # the pointer stays on this computer
        self.assertEqual(T.app_dirs(), (self.nas, self.home_cache))
        self.assertEqual(T.token_file(), self.home / T.TOKEN_FILE)
        self.assertTrue(T.token_kept_apart())

    def test_everything_with_the_data(self):
        self.nas.mkdir(parents=True)
        T.save_data_location(self.nas, token="data", cache="data")
        self.assertEqual(T.app_dirs(), (self.nas, self.nas / "cache"))
        self.assertEqual(T.token_file(), self.nas / T.TOKEN_FILE)
        self.assertFalse(T.token_kept_apart())

    def test_missing_folder_and_fallback(self):
        T.save_data_location(self.nas, token="data", cache="data")      # the drive isn't connected
        self.assertEqual(T.data_folder_missing(), self.nas)
        with mock.patch.object(T, "DATA_FALLBACK", True):               # "use this computer's settings"
            self.assertEqual(T.app_dirs(), (self.home, self.home_cache))
            self.assertEqual(T.token_file(), self.home / T.TOKEN_FILE)
            self.assertFalse(T.token_kept_apart())

    def test_damaged_or_odd_pointer(self):
        self.home.mkdir(parents=True)
        pointer = self.home / T.DATA_POINTER
        pointer.write_text("{not json", encoding="utf-8")
        self.assertEqual(T.data_location(), T.DATA_DEFAULTS)
        pointer.write_text(json.dumps({"folder": 5, "token": "elsewhere", "cache": "data"}), encoding="utf-8")
        self.assertEqual(T.data_location(), dict(T.DATA_DEFAULTS, cache="data"))

    def test_settings_follow_the_data(self):
        # settings.json is read from wherever the data is
        self.nas.mkdir(parents=True)
        (self.nas / T.SETTINGS_FILE).write_text(json.dumps({"root": str(self.tmp / "isos")}), encoding="utf-8")
        T.save_data_location(self.nas)
        self.assertEqual(T.settings_folder("root"), self.tmp / "isos")
        self.assertIsNone(T.settings_folder("bsd_folder"))

    def test_missing_or_damaged_settings(self):
        self.assertIsNone(T.settings_value("root"))
        self.home.mkdir(parents=True)
        (self.home / T.SETTINGS_FILE).write_text("[1, 2", encoding="utf-8")
        self.assertIsNone(T.settings_value("root"))
        (self.home / T.SETTINGS_FILE).write_text("[1, 2]", encoding="utf-8")     # not an object
        self.assertIsNone(T.settings_value("root"))

    def test_token_page_link(self):
        url = T.token_create_url()
        self.assertTrue(url.startswith("https://github.com/settings/personal-access-tokens/new?"))
        self.assertIn("expires_in=366", url)
        name = dict(p.split("=", 1) for p in url.split("?", 1)[1].split("&"))["name"]
        self.assertLessEqual(len(urllib.parse.unquote_plus(name)), 40)   # GitHub's limit


class TokenSources(unittest.TestCase):
    """The token: the OSTRACKER_GITHUB_TOKEN environment variable (containers), else the file."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        for p in (mock.patch.object(T, "default_app_dirs", return_value=(home, home / "cache")),
                  mock.patch.object(T, "DATA_FALLBACK", False),
                  mock.patch.dict(T.GITHUB, {"token": "", "source": ""})):
            p.start()
            self.addCleanup(p.stop)
        T.save_github_token("github_pat_FROMFILE")

    def test_environment_variable_wins(self):
        with mock.patch.dict(os.environ, {T.TOKEN_ENV: " github_pat_FROMENV "}):
            self.assertIn(T.TOKEN_ENV, T.load_github_token())
        self.assertEqual(T.GITHUB["token"], "github_pat_FROMENV")

    def test_file_without_the_variable(self):
        with mock.patch.dict(os.environ, {T.TOKEN_ENV: ""}):
            self.assertEqual(T.load_github_token(), str(T.token_file()))
        self.assertEqual(T.GITHUB["token"], "github_pat_FROMFILE")


if __name__ == "__main__":
    unittest.main()
