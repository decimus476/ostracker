# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
# (child_env copied from Emu Tracker 1.9.1's unpack.py, see docs/copied-from-emutracker.md)
"""Starting other programs (sqv, gpg, the file manager...) safely from a bundled build."""
import os
import shutil
import sys


def child_env():
    """The environment for other programs OS Tracker starts. A bundled build (PyInstaller:
    AppImage, Windows, macOS) points LD_LIBRARY_PATH, QT_PLUGIN_PATH, SSL_CERT_FILE... at its own
    folder. The system's programs then load the bundle's older libraries and don't start at all
    (Emu Tracker's AppImage hit this with 7-Zip: "CXXABI_1.3.15 not found"), so each such setting
    goes back to what it was before the bundle changed it (PyInstaller keeps that in
    <name>_ORIG), or is removed. Returns None (= use the normal environment) when not running
    as a bundle."""
    bundle = getattr(sys, "_MEIPASS", None)
    if not getattr(sys, "frozen", False) or not bundle:
        return None
    env = {}
    for name, value in os.environ.items():
        if name.startswith("_PYI_") or name.endswith("_ORIG"):
            continue
        if bundle in value:
            value = os.environ.get(name + "_ORIG")
            if not value:
                continue
        env[name] = value
    return env


def find_program(*names):
    """Path of the first of `names` installed (e.g. "sqv", "gpg"), or None."""
    for exe in names:
        found = shutil.which(exe)
        if found:
            return found
    return None
