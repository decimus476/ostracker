# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""settings.json: what you follow and how, shared by the command line and (later) the app.

    {"root": "/mnt/user/isos",                  the main download folder
     "folders": {"bsd": "/elsewhere/bsd"},       kinds with a folder of their own
     "cpu": ["x86-64"],                          CPU types to download
     "follow": {"debian": {"channels": ["stable"], "editions": ["netinst"], "lines": null}},
     "keep": {"debian/13": 3},                   keep counts per release line (none = keep all)
     "frequency": {"archlinux": "monthly"}}      rolling builds: every / weekly / monthly / quarterly

A fresh install follows nothing. "lines": null follows every supported line, or a list of lines.
"""
import copy
import json

DEFAULTS = {"root": None, "folders": {}, "cpu": ["x86-64"], "follow": {}, "keep": {}, "frequency": {}}
FREQUENCIES = {"every": 0, "weekly": 7, "monthly": 30, "quarterly": 91}
DEFAULT_FREQUENCY = "monthly"


def settings_path():
    return _appdata.app_dirs()[0] / _appdata.SETTINGS_FILE


def load_settings():
    """The settings, with defaults for anything missing (a damaged file counts as empty)."""
    out = copy.deepcopy(DEFAULTS)
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    if isinstance(data, dict):
        for key, default in DEFAULTS.items():
            if key in data and (default is None or isinstance(data[key], type(default))):
                out[key] = data[key]
        for key in set(data) - set(DEFAULTS):        # keys a newer version wrote: kept
            out[key] = data[key]
    return out


def save_settings(settings):
    _common.write_safely(settings_path(), json.dumps(settings, indent=2) + "\n")


def frequency_days(settings, eid):
    """How many days apart rolling builds of an entry are downloaded."""
    return FREQUENCIES.get(settings["frequency"].get(eid, DEFAULT_FREQUENCY), FREQUENCIES[DEFAULT_FREQUENCY])


from . import appdata as _appdata, common as _common  # noqa: E402,F401  (used inside functions; imported last)
