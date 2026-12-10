# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""The folder layout:

    <main folder>/
      linux/ bsd/ windows/ macos/ mobile/      (each may be elsewhere: settings "folders")
        <entry>/                               manifest.json, checksums.sha256
          <line>/                              13/, testing/, rolling/
            images, checksum files, signatures, .torrent
            _archive/<old version>/

The main folder holds the lock (.ostracker.lock) and the log (ostracker.log), so the app, the
command line and Docker keep out of each other's way even when kinds have folders of their own.
"""
from pathlib import Path  # noqa: F401  (also used by cli)


class NoFolder(RuntimeError):
    """No download folder chosen yet, or it isn't there."""


def main_folder(settings, override=None):
    """The main download folder: `override` (--dir), else the settings' root. Raises NoFolder."""
    root = override or settings.get("root")
    if not root:
        raise NoFolder("no download folder chosen yet: set one with  ostracker folder <path>")
    root = Path(root).expanduser()
    if not root.is_dir():
        raise NoFolder(f"the download folder {root} isn't there (drive not connected?)")
    return root


def kind_folder(root, settings, kind):
    """Where a kind's entries go: its own folder if one is set, else <main folder>/<kind>."""
    own = (settings.get("folders") or {}).get(kind)
    return Path(own).expanduser() if own else Path(root) / kind


def entry_folder(root, settings, eid, entry):
    return kind_folder(root, settings, entry["kind"]) / eid
