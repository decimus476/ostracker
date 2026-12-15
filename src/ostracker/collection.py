# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Looking after what's been downloaded.

    entry_folders(root, settings)          every entry folder on disk: [(kind, id, folder)]
    verify_folder(folder)                  is every file still what was downloaded? [Check]
    trim_folder(eid, folder, settings)     apply the keep counts to every release line's archive
    move_kind(root, settings, kind, new)   move a kind's entry folders to another folder

Verify reads; it changes nothing and doesn't take the collection lock. Its checksums come from
what was recorded at download time: manifest.json for the current files, and the
checksums.sha256 in each _archive/<version>/ folder for older ones (the same lists
`sha256sum -c` reads). Trim deletes, so it runs inside the lock.
"""
import shutil
from dataclasses import dataclass
from pathlib import Path

OK, CHANGED, MISSING, UNKNOWN = "ok", "changed", "missing", "no checksum"


@dataclass
class Check:
    path: str            # from the entry's folder: 13/debian-13.8.0-amd64-netinst.iso
    state: str           # OK, CHANGED, MISSING or UNKNOWN
    size: int = 0


def entry_folders(root, settings):
    """[(kind, entry id, folder)] for every entry folder there is, whether the entry is still
    followed or still in the list or not: an entry folder is one holding a manifest.json or an
    _archive folder."""
    out = []
    for kind in _lists.KINDS:
        base = _folders.kind_folder(root, settings, kind)
        if not base.is_dir():
            continue
        for folder in sorted(p for p in base.iterdir() if p.is_dir() and not p.is_symlink()):
            if (folder / "manifest.json").is_file() or _delete.archive_folders(folder):
                out.append((kind, folder.name, folder))
    return out


def _check(folder, path, expected):
    p = folder / path
    if not p.is_file() or p.is_symlink():
        return Check(path, MISSING)
    size = p.stat().st_size
    if not expected:
        return Check(path, UNKNOWN, size)
    return Check(path, OK if _download.sha256_of(p) == expected.lower() else CHANGED, size)


def verify_folder(folder, each=None):
    """Check every file OS Tracker keeps in an entry's folder against the checksum recorded
    when it was downloaded. `each(check)` is called after each file (for progress).
    Returns [Check]."""
    folder = Path(folder)
    out = []

    def add(c):
        out.append(c)
        if each:
            each(c)

    manifest = _manifest.load_manifest(folder)
    listed = _files.read_sums(folder)            # checksums.sha256: also covers older setups
    for line in sorted(manifest, key=_delete._line_order):
        for rp, rec in sorted(_manifest.channel_state(manifest, line)["files"].items()):
            add(_check(folder, rp, rec.get("sha256") or listed.get(rp)))
    for arch in _delete.archive_folders(folder):
        for vdir in sorted(_files.archived_versions(arch)):
            sums = _files.read_sums(vdir)
            names = {p.name for p in vdir.iterdir() if p.is_file() and p.name != _files.ARCHIVE_SUMS}
            for name in sorted(names | set(sums)):
                add(_check(folder, (vdir / name).relative_to(folder).as_posix(), sums.get(name)))
    return out


def _lines(eid, folder):
    """[(line, its _archive folder, ended)] in an entry's folder. A line has ended when nothing
    of it is current any more (no manifest record): its last files are in its _archive (it
    reached its end of life, or stopped being followed)."""
    current = set(_manifest.load_manifest(folder))
    return [(line, arch, line not in current)
            for arch in _delete.archive_folders(folder)
            for line in [arch.parent.relative_to(folder).as_posix()]]


def trim_folder(eid, folder, settings, dry_run=False):
    """Apply the keep counts (settings.keep_count: the line's own, else the entry's, else
    keep_default; an ended line keeps everything while keep_ended is on) to each release line's _archive in an entry's
    folder. Returns [(line, version, bytes)] removed (with dry_run: that would be)."""
    folder = Path(folder)
    out = []
    for line, arch, ended in _lines(eid, folder):
        keep = _settings.keep_count(settings, eid, line, ended)
        stuck = []
        for version, size in _files.prune_archive(arch, keep, dry_run, stuck=stuck):
            out.append((line, version, size))
        for version, problem in stuck:
            print(f"{eid} {line}: couldn't remove {version}: {problem}", flush=True)
    return out


def lines_without_keep(eid, folder, settings):
    """Release lines with old versions and no keep count to apply (they keep everything,
    though nobody chose that). Ended lines kept on purpose (keep_ended) aren't among them."""
    folder = Path(folder)
    return [line for line, arch, ended in _lines(eid, folder)
            if _files.archived_versions(arch) and _settings.keep_count(settings, eid, line, ended) is None
            and not (ended and settings.get("keep_ended", True))]


def kind_entries(root, settings, kind):
    """The entry folders in a kind's folder now: [folder]."""
    return [f for k, _, f in entry_folders(root, settings) if k == kind]


def move_kind(root, settings, kind, new, report=None):
    """Move every entry folder of `kind` from where it is now to the folder `new` (created if
    needed), inside the collection lock. Stops before moving anything if `new` already holds an
    entry folder of the same name. Returns the folders moved. Doesn't change the settings."""
    new = Path(new)
    with _lock.COLLECTION_LOCK.hold(root):
        folders = kind_entries(root, settings, kind)
        clash = [f.name for f in folders if (new / f.name).exists()]
        if clash:
            raise FileExistsError(f"{new} already has {', '.join(clash)}")
        new.mkdir(parents=True, exist_ok=True)
        moved = []
        for f in folders:
            (report or print)(f"Moving {f} to {new / f.name}")
            shutil.move(str(f), str(new / f.name))       # another drive: copied, then deleted
            moved.append(new / f.name)
        return moved


from . import (delete as _delete, download as _download, files as _files, folders as _folders,  # noqa: E402,F401
               lists as _lists, lock as _lock, manifest as _manifest,  # (used inside functions; imported last)
               settings as _settings)
