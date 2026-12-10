# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Imported first by every test module: point the settings and cache folders at a throwaway
folder, so no test can touch the real settings, token or cache of whoever runs the tests.
(Copied from Emu Tracker 1.9.1's tests/_isolate.py.)"""
import atexit
import os
import shutil
import tempfile

_home = tempfile.mkdtemp(prefix="ostracker-tests-")
atexit.register(shutil.rmtree, _home, ignore_errors=True)
for var, sub in (("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"),
                 ("APPDATA", "appdata"), ("LOCALAPPDATA", "localappdata")):
    os.environ[var] = os.path.join(_home, sub)
os.environ["HOME"] = _home                     # macOS: ~/Library/...
