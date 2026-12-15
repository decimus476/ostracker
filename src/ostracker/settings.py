# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""settings.json: what you follow and how, shared by the command line and (later) the app.

    {"root": "/mnt/user/isos",                  the main download folder
     "folders": {"bsd": "/elsewhere/bsd"},       kinds with a folder of their own
     "cpu": ["x86-64"],                          CPU types to download
     "follow": {"debian": {"channels": ["stable"], "editions": ["netinst"], "lines": null}},
     "keep": {"debian/13": 3, "ubuntu": 2},      keep counts (null = keep all): a release line's
                                                 own, or a whole entry's (its lines without one)
     "keep_default": 0,                          ... for lines without either (null = keep all)
     "keep_ended": true,                         a line past its end of life keeps its last files
     "frequency": {"archlinux": "monthly"},      rolling builds: every / weekly / monthly / quarterly
     "mirror_mode": "official",                  how mirrors are chosen (mirrors.py): official (the
                                                 default), geoip / timezone (nearby), region, manual
     "mirror_region": "NA",                      region mode's continent (EU, NA, SA, AS, OC, AF)
     "mirror_min_speed": 2,                      MB/s: slower downloads switch servers (null = off)
     "mirror": {"debian": "ftp.fau.de"}}         manual: your pick per entry (a mirror's name, or official)

A fresh install follows nothing. "lines": null follows every supported line, or a list of lines;
the word "newest" in the list follows the newest ready release too (process.pick_newest).

Old versions: a fresh install keeps none (keep_default 0: a line's old version is deleted once
its new one is downloaded). A settings file from before 0.3.0 has no keep_default and keeps
every old version, as it did, until one is chosen: an upgrade never deletes anything.
"""
import copy
import json

DEFAULTS = {"root": None, "folders": {}, "cpu": ["x86-64"], "follow": {}, "keep": {}, "keep_default": None,
            "keep_ended": True, "frequency": {},
            "mirror": {}, "mirror_mode": "official", "mirror_region": "", "mirror_min_speed": None}
NEW_KEEP_DEFAULT = 0                 # keep_default of a fresh install (see above)
FREQUENCIES = {"every": 0, "weekly": 7, "monthly": 30, "quarterly": 91}
DEFAULT_FREQUENCY = "monthly"


def settings_path():
    return _appdata.app_dirs()[0] / _appdata.SETTINGS_FILE


def load_settings():
    """The settings, with defaults for anything missing (a damaged file counts as empty)."""
    out = copy.deepcopy(DEFAULTS)
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
    except FileNotFoundError:                        # a fresh install
        out["keep_default"] = NEW_KEEP_DEFAULT
        return out
    except (OSError, ValueError):                    # damaged: deletes nothing more than before
        return out
    if isinstance(data, dict):
        for key, default in DEFAULTS.items():
            if key in data and (default is None or isinstance(data[key], type(default))):
                out[key] = data[key]
        if not _count_ok(out["keep_default"]):
            out["keep_default"] = None
        for key in set(data) - set(DEFAULTS):        # keys a newer version wrote: kept
            out[key] = data[key]
    return out


def save_settings(settings):
    _common.write_safely(settings_path(), json.dumps(settings, indent=2) + "\n")


def _count_ok(n):
    return n is None or (isinstance(n, int) and not isinstance(n, bool) and n >= 0)


def keep_count(settings, eid, line, ended=False):
    """How many old versions a release line keeps (None = every one). The line's own count
    first; then, for a line that reached its end of life (`ended`: nothing current left, its
    last files are in its _archive), everything while keep_ended is on; then the entry's own
    count (which its new lines get too); then keep_default."""
    key = f"{eid}/{line}"
    if key in settings["keep"]:              # its own count (null: every old version)
        return settings["keep"][key]
    if ended and settings.get("keep_ended", True):
        return None
    if eid in settings["keep"]:              # the entry's count
        return settings["keep"][eid]
    return settings.get("keep_default")


def frequency_days(settings, eid):
    """How many days apart rolling builds of an entry are downloaded."""
    return FREQUENCIES.get(settings["frequency"].get(eid, DEFAULT_FREQUENCY), FREQUENCIES[DEFAULT_FREQUENCY])


from . import appdata as _appdata, common as _common  # noqa: E402,F401  (used inside functions; imported last)
