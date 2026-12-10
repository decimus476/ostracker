# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
# (copied from Emu Tracker 1.9.1's logs.py, see docs/copied-from-emutracker.md)
"""The log file (<root>/ostracker.log)."""
import logging
import logging.handlers


LOG_FILE = "ostracker.log"
LOG = logging.getLogger("ostracker")
LOG.addHandler(logging.NullHandler())
LOG.propagate = False


def setup_log(root):
    """Start writing to <root>/ostracker.log (rotated at 1 MB, three old logs kept)."""
    root.mkdir(parents=True, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(root / LOG_FILE, maxBytes=1_000_000, backupCount=3,
                                             encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S"))
    LOG.addHandler(h)
    LOG.setLevel(logging.INFO)
