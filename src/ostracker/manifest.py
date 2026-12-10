# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
# (copied from Emu Tracker 1.9.1's manifest.py, see docs/copied-from-emutracker.md)
"""manifest.json and checksums.sha256 for each entry.

    {"13": {"channel": "stable", "version": "13.8.0", "key": ..., "checked": ..., "downloaded": ...,
            "files": {"13/debian-13.8.0-amd64-netinst.iso": {"key": ..., "version": "13.8.0",
                                                              "sig": ..., "sha256": ...}}},
     "rolling": {...}}

One state per release line (the line's folder name: "13", "testing", "rolling"). Each file
remembers which release it came from, so a run that covers only some editions or CPU types
replaces only those files; the rest keep their own version until a run covers them.
"""
import json


def load_manifest(entry_dir):
    """An entry folder's manifest.json as a dict ({} if missing or damaged)."""
    p = entry_dir / "manifest.json"
    if p.exists():
        try:
            return json.loads(p.read_text())
        except json.JSONDecodeError:
            pass
    return {}


def save_manifest(entry_dir, manifest):
    """Write an entry folder's manifest.json (and its checksums.sha256)."""
    entry_dir.mkdir(parents=True, exist_ok=True)
    _common.write_safely(entry_dir / "manifest.json", json.dumps(manifest, indent=2))
    write_current_sums(entry_dir, manifest)


def write_current_sums(entry_dir, manifest):
    """checksums.sha256 in an entry's folder: the current files and their SHA-256, in the
    sha256sum format with paths from that folder, so a copy of the collection can be checked
    anywhere, without this program: cd <folder> && sha256sum -c checksums.sha256
    (old versions have their own list in each _archive folder)."""
    sums = {}
    for channel in manifest:
        for rp, rec in channel_state(manifest, channel)["files"].items():
            if rec.get("sha256") and (entry_dir / rp).is_file():
                sums[rp] = rec["sha256"]
    try:
        _files.write_sums(entry_dir, sums)
    except OSError as e:
        print(f"    (couldn't write {entry_dir / _files.ARCHIVE_SUMS}: {e})")


def channel_state(manifest, line):
    """A release line's state, with an empty "files" if it has none."""
    st = dict(manifest.get(line) or {})
    st["files"] = dict(st.get("files") or {})
    return st


from . import common as _common, files as _files  # noqa: E402,F401  (used inside functions; imported last)
