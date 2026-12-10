# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
# (copied from Emu Tracker 1.9.1's appdata.py, see docs/copied-from-emutracker.md)
"""Where OS Tracker keeps its settings and cache, and where its data can be moved to."""
import json
import os
import platform
import sys
import urllib.parse
from pathlib import Path


APP_DIR_NAME = "ostracker"
SETTINGS_FILE = "settings.json"     # shared by the command line and the app


def _os_app_dirs(name):
    """(settings folder, cache folder) called `name`, in this OS's usual places."""
    home = Path.home()
    if sys.platform == "win32":
        roaming = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
        local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        return roaming / name, local / name / "cache"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / name, home / "Library" / "Caches" / name
    return (Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / name,
            Path(os.environ.get("XDG_CACHE_HOME") or home / ".cache") / name)


def default_app_dirs():
    """(settings folder, cache folder) on this computer, in each OS's usual place:
    Linux    ~/.config/ostracker                        ~/.cache/ostracker   (XDG_* respected)
    Windows  %APPDATA%\\ostracker                       %LOCALAPPDATA%\\ostracker\\cache
    macOS    ~/Library/Application Support/ostracker   ~/Library/Caches/ostracker"""
    return _os_app_dirs(APP_DIR_NAME)


# Where OS Tracker keeps its data. By default everything is on this computer (default_app_dirs).
# It can keep it somewhere else instead, e.g. with the collection on an external drive or NAS,
# so another computer picks up the same settings. Where it went is written in a small file that
# always stays in this computer's settings folder (it can't be kept with the data: it's how the
# data is found):
#   data_location.json  {"folder": "<path>" or "" (this computer),
#                        "token": "computer" | "data",   where the GitHub token is kept
#                        "cache": "computer" | "data"}   where release info is cached
# The token stays on this computer unless chosen otherwise: shared drives often can't keep a
# file private.
DATA_POINTER = "data_location.json"
DATA_DEFAULTS = {"folder": "", "token": "computer", "cache": "computer"}
DATA_IN_COLLECTION = "app-data"     # "With my collection": <main download folder>/app-data
DATA_FALLBACK = False               # True: the data folder isn't there; this run uses this computer's


def data_location():
    """The data location (see DATA_POINTER), with defaults filled in."""
    loc = dict(DATA_DEFAULTS)
    try:
        saved = json.loads((default_app_dirs()[0] / DATA_POINTER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return loc
    if isinstance(saved, dict):
        if isinstance(saved.get("folder"), str):
            loc["folder"] = saved["folder"].strip()
        for key in ("token", "cache"):
            if saved.get(key) in ("computer", "data"):
                loc[key] = saved[key]
    return loc


def save_data_location(folder, token="computer", cache="computer"):
    """Choose where OS Tracker keeps its data ("" = this computer). Only writes the pointer:
    moving the files is the caller's job (copy them first, then restart)."""
    loc = {"folder": str(folder or ""), "token": token, "cache": cache}
    _common.write_safely(default_app_dirs()[0] / DATA_POINTER, json.dumps(loc, indent=2) + "\n")


def data_folder():
    """The folder chosen for the data, or None when it's this computer's (the default, or for
    this run only, because the chosen folder isn't there: DATA_FALLBACK)."""
    folder = data_location()["folder"]
    if not folder or DATA_FALLBACK:
        return None
    return Path(folder).expanduser()


def data_folder_missing():
    """The data folder that was chosen, if it isn't there now (drive not connected, NAS
    offline...); else None."""
    folder = data_location()["folder"]
    if folder and not Path(folder).expanduser().is_dir():
        return Path(folder).expanduser()
    return None


def app_dirs():
    """(settings folder, cache folder) in use: this computer's (default_app_dirs), or the chosen
    data folder, with the cache in its cache/ folder if that was chosen too."""
    settings, cache = default_app_dirs()
    folder = data_folder()
    if folder is not None:
        settings = folder
        if data_location()["cache"] == "data":
            cache = folder / "cache"
    return settings, cache


def token_create_url():
    """GitHub's page for a new fine-grained token, filled in for OS Tracker: a name (with this
    computer's, as token names must be unique), a description and an expiry of a year. GitHub's
    defaults do the rest: public repositories, read-only, no permissions."""
    name = f"OS Tracker ({platform.node() or 'this computer'})"[:40]
    query = urllib.parse.urlencode({"name": name, "expires_in": 366,
                                    "description": "OS Tracker: checks OS releases (read-only)"})
    return f"https://github.com/settings/personal-access-tokens/new?{query}"


def token_kept_apart():
    """True when the settings are away from this computer but the token stays here: then the
    settings file must not hold a copy of the token either."""
    return data_folder() is not None and data_location()["token"] == "computer"


def settings_value(key):
    """One value from settings.json, or None if it isn't there (or the file is missing or damaged)."""
    try:
        data = json.loads((app_dirs()[0] / SETTINGS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data.get(key) if isinstance(data, dict) else None


def settings_folder(key="root"):
    """A folder from settings.json, or None: "root" = the main download folder."""
    path = settings_value(key)
    return Path(path).expanduser() if isinstance(path, str) and path.strip() else None


from . import common as _common  # noqa: E402,F401  (used inside functions; imported last)
