# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Which release lines are still supported: endoflife.date, or the list's own dates.

An entry's "eol" is either an endoflife.date product name ("debian") or {line: "YYYY-MM-DD"}
(which wins). endoflife.date's answer is cached for a day in the cache folder; if it can't be
reached, the cached copy is used however old, and without one nothing is known.
"""
import json
import time
from datetime import date

API = "https://endoflife.date/api/v1/products/{product}/"
CACHE_DAYS = 1


def _cache_file(product):
    return _appdata.app_dirs()[1] / "eol" / f"{product}.json"


def product_releases(product):
    """endoflife.date's releases of a product ([{"name", "eolFrom", ...}]), or None if unknown."""
    path = _cache_file(product)
    cached = None
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
        if time.time() - path.stat().st_mtime < CACHE_DAYS * 86400:
            return cached
    except (OSError, ValueError):
        pass
    try:
        data = _net.get_json(API.format(product=product))
        releases = data["result"]["releases"]
        _common.write_safely(path, json.dumps(releases))
        return releases
    except Exception as e:                       # offline, moved, changed: use what we have
        _logs.LOG.warning(f"endoflife.date {product}: {e}")
        return cached


def end_of_life(entry, line, version=""):
    """The date a release line's support ends ("YYYY-MM-DD"), "" if it has no end date, or None
    if nothing is known about it."""
    own = entry.get("eol")
    if isinstance(own, dict):
        return own.get(line)
    if not own:
        return None
    releases = product_releases(own) or []
    for name in (version, line):
        for r in releases:
            if name and str(r.get("name")) == name:
                eol = r.get("eolFrom")
                return eol if isinstance(eol, str) else ""
    return None


def supported(entry, line, version="", today=None):
    """True / False, or None if nothing is known about the line. `today`: a date or YYYY-MM-DD."""
    end = end_of_life(entry, line, version)
    if end is None:
        return None
    today = today or date.today()
    return not end or end > (today if isinstance(today, str) else today.isoformat())


def line_filter(entry, today=None):
    """A function (line, version) -> bool for sources.Want: supported lines, plus, for lines
    nothing is known about, only the newest one (fetchers ask newest first)."""
    state = {"accepted": False}

    def ok(line, version):
        if line in _lists.CHANNELS:              # one line for a whole channel: always followed
            return True
        known = supported(entry, line, version, today)
        good = known if known is not None else not state["accepted"]
        state["accepted"] = state["accepted"] or good
        return good
    return ok


from . import appdata as _appdata, common as _common, lists as _lists, logs as _logs, net as _net  # noqa: E402,F401  (used inside functions; imported last)
