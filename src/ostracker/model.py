# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
# (copied from Emu Tracker 1.9.1's model.py, see docs/copied-from-emutracker.md)
"""Data types: Asset (one file of a release) and Release."""
from dataclasses import dataclass, field


@dataclass
class Asset:
    """One downloadable file in a release.

    name: filename; url: where to get it; size: bytes (0 = unknown); digest: "sha256:..." (or
    another hashlib name) from the project's checksum file or feed; sig: identifies this exact
    upload (digest, or upload time + size, or ETag), so an unchanged file is recognized even in
    a newer listing.
    edition: the id of the entry's edition it belongs to (from the list); cpu: x86-64 / arm64 /
    riscv64 / other; kind: installer / netinst / dvd / live / board.
    checksums: link to the checksum file that lists it (SHA256SUMS...), "" when the digest came
    with the listing; signature: link to that checksum file's signature (or the file's own,
    for projects that sign each image), "" if none. folder: a short name for where it came from,
    used when two folders of one release have checksum files of the same name (Debian's iso-cd
    and iso-hybrid both have SHA256SUMS).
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
    checksums: str = ""
    signature: str = ""
    folder: str = ""
    signs: str = "checksums"  # what the signature covers: "checksums" (the checksum file), "file",
                              # or "inline" (the checksum file is clearsigned: no signature file)
    published: str = ""       # the name in the project's checksum file, when the file is saved
                              # under another (cd80.iso saved as cd80-amd64.iso: sources.cpu_in_name)
    version: str = ""         # the file's own version, when it isn't the release's (an edition
                              # the newest version doesn't have, taken from the one before)


@dataclass
class Release:
    """One release of one release line, as a fetcher finds it.

    version: label shown to you and used to name archived versions; key: changes whenever
    the release changes (so OS Tracker knows it is new); assets: its files; line: the release
    line ("13" for Debian 13.8.0; "testing" or "rolling" for those channels); channel: stable /
    testing / rolling.
    """
    version: str              # human readable
    key: str                  # changes whenever the files change
    assets: list = field(default_factory=list)
    notes: str = ""           # release notes, if the source gives any
    date: str = ""            # release date, YYYY-MM-DD, if known
    url: str = ""             # this release's own page, if known
    line: str = ""
    channel: str = "stable"


NOTES_LIMIT = 20_000          # characters of release notes kept (some changelogs are huge)


def _notes(text):
    """Release notes, cut down to NOTES_LIMIT characters."""
    text = (text or "").strip().replace("\r\n", "\n")
    if len(text) > NOTES_LIMIT:
        text = text[:NOTES_LIMIT].rstrip() + "\n\n*(cut short: see the release page for the rest)*"
    return text
