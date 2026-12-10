# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
# (copied from Emu Tracker 1.9.1's model.py, see docs/copied-from-emutracker.md)
"""Data types: Asset (one file of a release) and Release."""
from dataclasses import dataclass, field


@dataclass
class Asset:
    """One downloadable file in a release.

    name: filename; url: where to get it; size: bytes (0 = unknown); digest: "sha256:..." (or
    another hashlib name) from the project's checksum file or the host, if given; sig: identifies
    this exact upload (digest, or upload time + size, or ETag), so an unchanged file is recognized
    even in a newer listing. edition, cpu, kind: how the file was sorted (Workstation / x86-64 /
    live...), "" until the sorting for OS Tracker is written (0.1.0).
    """
    name: str
    url: str
    size: int = 0
    digest: str = ""          # e.g. "sha256:abcd..."
    sig: str = ""             # identifies this exact file; an unchanged sig means the file on
                              # disk is still current
    edition: str = ""
    cpu: str = ""
    kind: str = ""


@dataclass
class Release:
    """What a fetcher returns for a release.

    version: label shown to you and used to name archived files; key: changes whenever
    the release changes (so OS Tracker knows it is new); assets: its files.
    """
    version: str              # human readable
    key: str                  # changes whenever the files change
    assets: list = field(default_factory=list)
    notes: str = ""           # release notes, if the source gives any
    date: str = ""            # release date, YYYY-MM-DD, if known
    url: str = ""             # this release's own page, if known


NOTES_LIMIT = 20_000          # characters of release notes kept (some changelogs are huge)


def _notes(text):
    """Release notes, cut down to NOTES_LIMIT characters."""
    text = (text or "").strip().replace("\r\n", "\n")
    if len(text) > NOTES_LIMIT:
        text = text[:NOTES_LIMIT].rstrip() + "\n\n*(cut short: see the release page for the rest)*"
    return text
