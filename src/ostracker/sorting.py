# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Sorting files: which of an entry's editions a file belongs to.

Each edition in the list has a "match" pattern for its file names. A file matching none of them
isn't an image OS Tracker wants (logs, package lists, the other discs of a set...) and is left
out. The first edition that matches wins, so the list can put specific patterns first.
"""
import re


def edition_of(entry, name):
    """The edition (dict from the list) a file name belongs to, or None."""
    for ed in entry["editions"]:
        if re.search(ed["match"], name):
            return ed
    return None


def edition(entry, edition_id):
    """An edition by id, or None."""
    return next((ed for ed in entry["editions"] if ed["id"] == edition_id), None)
