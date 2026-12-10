# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
# (copied from Emu Tracker 1.9.1's delete.py, see docs/copied-from-emutracker.md)
"""An entry's files, and deleting them by hand: one file, or everything.

Used by the command line's delete (and later the app's Files window).
    stored_files(folder)            what's there: the current files (per channel, from
                                    manifest.json) and the older versions in _archive folders
    delete_file(root, folder, path) delete one of them
    delete_all(root, folder)        delete every one of them
Only files the listing shows can be deleted, so a made-up path can't reach anything else,
and links pointing out of the folder are neither listed nor followed. Deleting takes the
collection lock (FolderBusy if another copy of OS Tracker has it) and keeps manifest.json
and the checksum lists in step. Files OS Tracker didn't download are left alone.
"""
import os
from dataclasses import dataclass, field
from pathlib import Path

@dataclass
class StoredFile:
    path: str                 # from the entry's folder, with "/" (what delete_file takes)
    name: str                 # what's shown: 13/debian-13.3.0-amd64-netinst.iso (an archived one without its version)
    size: int = 0
    version: str = ""
    channel: str = ""         # the release line ("13", "testing", "rolling") of a current file, "" for an older one
    folder: bool = False      # a folder (OS Tracker saves files; kept for listings of odd folders)

    @property
    def archived(self):
        return not self.channel


@dataclass
class Stored:
    folder: Path
    current: list = field(default_factory=list)   # [(line, [StoredFile])], lines with files
    older: list = field(default_factory=list)     # [(version, [StoredFile])], newest first

    @property
    def files(self):
        return [f for _, fs in self.current + self.older for f in fs]

    @property
    def size(self):
        return sum(f.size for f in self.files)

    @property
    def empty(self):
        return not self.current and not self.older


def _line_order(line):
    """Numbered lines newest first, then testing, then rolling."""
    return (0, [-int(n) for n in line.split(".") if n.isdigit()]) if line[:1].isdigit() else (1, line)


def _inside(folder, p):
    """p is a real file or folder inside folder, not a link leading somewhere else."""
    try:
        return not p.is_symlink() and p.resolve().is_relative_to(folder.resolve())
    except (OSError, ValueError):
        return False


def archive_folders(folder):
    """The _archive folders OS Tracker made in an entry's folder (beside the files it
    archived, at any depth: 13/_archive, rolling/_archive...). Not one inside an archived folder."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    out = []
    for arch in sorted(folder.rglob(_files.ARCHIVE)):
        if not arch.is_dir() or not _inside(folder, arch):
            continue
        if _files.ARCHIVE in arch.relative_to(folder).parts[:-1]:      # inside an archived folder
            continue
        out.append(arch)
    return out


def stored_files(folder):
    """An entry's files in `folder` (its own folder, e.g. linux/debian): see Stored."""
    folder = Path(folder)
    out = Stored(folder)
    if not folder.is_dir():
        return out
    manifest = _manifest.load_manifest(folder)
    for channel in sorted(manifest, key=_line_order):
        files = []
        for rp, rec in sorted(_manifest.channel_state(manifest, channel)["files"].items()):
            p = folder / rp
            if p.exists() and _inside(folder, p):
                files.append(StoredFile(rp, rp, _files.path_size(p), rec.get("version", ""), channel, p.is_dir()))
        if files:
            out.current.append((channel, files))

    versions = {}                                 # version -> ([StoredFile], newest time)
    for arch in archive_folders(folder):
        sub = arch.parent.relative_to(folder).as_posix()
        for vdir in _files.archived_versions(arch):
            if not _inside(folder, vdir):
                continue
            version = vdir.name
            for p in sorted(vdir.iterdir()):
                if p.name == _files.ARCHIVE_SUMS or not _inside(folder, p):
                    continue
                files, newest = versions.get(version, ([], 0))
                files.append(StoredFile(p.relative_to(folder).as_posix(), p.name if sub == "." else f"{sub}/{p.name}",
                                        _files.path_size(p), version, "", p.is_dir()))
                versions[version] = (files, max(newest, vdir.lstat().st_mtime))
    for version, (files, _) in sorted(versions.items(), key=lambda v: v[1][1], reverse=True):
        out.older.append((version, sorted(files, key=lambda f: f.name)))
    return out


def find(folder, path):
    """The StoredFile at `path` (as stored_files gives it), or None."""
    if not path or "\\" in path or os.path.isabs(path):
        return None
    return next((f for f in stored_files(folder).files if f.path == path), None)


def _remove_empty(folder, start):
    """Remove empty folders from `start` up to and including `folder`."""
    d = start
    while d == folder or folder in d.parents:
        try:
            d.rmdir()
        except OSError:
            return
        d = d.parent


def _delete(folder, manifest, f):
    """Delete one listed file (no lock, manifest saved by the caller)."""
    p = folder / f.path
    if f.archived:
        _files._remove(p)
        sums = _files.read_sums(p.parent)
        if sums.pop(p.name, None) is not None:
            _files.write_sums(p.parent, sums)
        _remove_empty(folder, p.parent)
    else:
        st = _manifest.channel_state(manifest, f.channel)
        st["files"].pop(f.path, None)
        _files._remove(p)
        if st["files"]:
            manifest[f.channel] = st
        else:
            # The line's last file: the checksum files and signatures saved beside it go too,
            # and so does the line's record (the next update starts it afresh)
            for name in st.get("sidecars") or {}:
                side = folder / f.channel / name
                if side.is_file() and _inside(folder, side):
                    side.unlink()
            manifest.pop(f.channel, None)
        _remove_empty(folder, p.parent)
    _logs.LOG.info(f"deleted by hand: {p} ({_files.human(f.size)})")


def _save(folder, manifest):
    """Save the manifest after deleting; with no current files left, a folder that's now
    empty but for it goes too."""
    has_files = any(_manifest.channel_state(manifest, ch)["files"] for ch in manifest)
    if has_files or any(p.name not in ("manifest.json", _files.ARCHIVE_SUMS) for p in folder.iterdir()):
        _manifest.save_manifest(folder, manifest)
    else:
        (folder / "manifest.json").unlink(missing_ok=True)
        (folder / _files.ARCHIVE_SUMS).unlink(missing_ok=True)
        _remove_empty(folder, folder)


def delete_file(root, folder, path):
    """Delete one of the files stored_files lists (`path` as it gives it). Returns the
    StoredFile deleted; FileNotFoundError if the listing has no such file, FolderBusy if
    another copy of OS Tracker is working on the collection (`root`)."""
    folder = Path(folder)
    with _lock.COLLECTION_LOCK.hold(root):
        f = find(folder, path)
        if f is None:
            raise FileNotFoundError(f"not one of the files in {folder}: {path}")
        manifest = _manifest.load_manifest(folder)
        _delete(folder, manifest, f)
        if folder.is_dir():
            _save(folder, manifest)
        return f


def delete_all(root, folder):
    """Delete every file stored_files lists - current and older versions. Returns the
    Stored listing that was deleted (its .files, .size). Files OS Tracker didn't download
    stay, and so does the folder if anything is left in it."""
    folder = Path(folder)
    with _lock.COLLECTION_LOCK.hold(root):
        listing = stored_files(folder)
        if listing.empty:
            return listing
        manifest = _manifest.load_manifest(folder)
        for f in listing.files:
            _delete(folder, manifest, f)
        if folder.is_dir():
            _save(folder, manifest)
        return listing


from . import files as _files, lock as _lock, logs as _logs, manifest as _manifest  # noqa: E402,F401  (used inside functions; imported last)
