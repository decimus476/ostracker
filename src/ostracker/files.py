# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
# (copied from Emu Tracker 1.9.1's files.py, see docs/copied-from-emutracker.md)
"""Archiving old versions (into _archive/<version>/), checksum lists, disk space, usage and the keep count."""
import os
import re
import shutil
import time
from datetime import datetime
from pathlib import Path


# --------------------------------------------------------------------------
# Download / file management
# --------------------------------------------------------------------------
DISK_MARGIN = 500 * 1024 ** 2      # always leave this much free (500 MB)


def check_disk_space(folder, todo):
    """None if the downloads in `todo` ([(asset, rel path)]) fit on the disk holding
    `folder`, else a message saying how much is needed and free. Downloads whose size the
    host doesn't announce count as 0."""
    need = sum(a.size or 0 for a, _ in todo)
    if not need:
        return None
    probe = folder
    while not probe.exists() and probe != probe.parent:   # first folder that exists
        probe = probe.parent
    free = shutil.disk_usage(probe).free
    if need + DISK_MARGIN <= free:
        return None
    return (f"not enough disk space: needs {human(need)} (+{human(DISK_MARGIN)} kept free), "
            f"only {human(free)} free on the drive")


def human(n):
    """A byte count in readable form, e.g. 7.3 MB."""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}"
        n /= 1024


def safe_name(name):
    """A filename with characters Windows doesn't allow replaced."""
    return re.sub(r'[<>:"/\\|?*]', "_", name)


def _remove(path):
    """Delete a file or a whole folder."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


ARCHIVE_SUMS = "checksums.sha256"     # in every entry folder and _archive folder; sha256sum format


def read_sums(arch):
    """{filename: sha256} from an _archive folder's checksums.sha256."""
    sums = {}
    try:
        for line in (arch / ARCHIVE_SUMS).read_text(encoding="utf-8").splitlines():
            m = re.match(r"([0-9a-f]{64}) [ *](.+)$", line.strip())
            if m:
                sums[m.group(2)] = m.group(1)
    except OSError:
        pass
    return sums


def write_sums(arch, sums):
    """Rewrite an _archive folder's checksums.sha256 (the same format as the sha256sum
    tool, so `sha256sum -c checksums.sha256` also checks it)."""
    path = arch / ARCHIVE_SUMS
    if not sums:
        path.unlink(missing_ok=True)
        return
    _common.write_safely(path, "".join(f"{h} *{n}\n" for n, h in sorted(sums.items())))


ARCHIVE = "_archive"


def archive_file(path, old_version, sha256=None):
    """Move an old file to the _archive folder beside it, into a folder for its version:
    13/debian-13.7.0-amd64-netinst.iso -> 13/_archive/13.7.0/debian-13.7.0-amd64-netinst.iso.
    Its SHA-256 (the one recorded when it was downloaded, or worked out now) goes in that version
    folder's checksums.sha256, so verify can check it later. Returns the new path."""
    if not path.exists():
        return None
    folder = path.parent / ARCHIVE / safe_name(old_version)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / path.name
    if target.exists():
        _remove(target)                      # the same file archived before
    shutil.move(str(path), str(target))
    os.utime(folder)                         # archive time = now (the keep count goes by it)
    _logs.LOG.info(f"archived {path} -> {target}")
    if target.is_file() and sha256 is not False:
        sums = read_sums(folder)
        sums[target.name] = sha256 or _download.sha256_of(target)
        write_sums(folder, sums)
    return target


def path_size(path):
    """Bytes used by a file, or by everything in a folder (links aren't followed)."""
    try:
        if path.is_symlink() or not path.is_dir():
            return path.lstat().st_size
    except OSError:
        return 0
    total = 0
    for dp, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(dp, f)).st_size
            except OSError:
                pass
    return total


def folder_usage(folder):
    """(current, archived) bytes in an entry's folder: old versions are whatever is
    inside an _archive folder, everything else counts as current."""
    current = archived = 0
    for dp, _dirs, files in os.walk(folder):
        old = ARCHIVE in Path(dp).relative_to(folder).parts
        for f in files:
            try:
                n = os.lstat(os.path.join(dp, f)).st_size
            except OSError:
                continue
            if old:
                archived += n
            else:
                current += n
    return current, archived


def archived_versions(arch):
    """The version folders in an _archive folder, newest (most recently archived) first."""
    if not arch.is_dir():
        return []
    folders = [p for p in arch.iterdir() if p.is_dir() and not p.is_symlink()]
    return sorted(folders, key=lambda p: p.lstat().st_mtime, reverse=True)


def prune_archive(arch, keep=None, dry_run=False, stuck=None):
    """Keep only the newest `keep` versions in an _archive folder (None = keep them all: a
    release line without a keep count keeps everything; 0 = keep none). Returns
    [(version, bytes)] removed (with dry_run: that would be).
    A version that can't be removed (something else has a file in it open, or put one there:
    on network and Unraid shares an open file that's deleted leaves a hidden .nfs* or
    .fuse_hidden* file behind) is left for the next run, not an error: it's added to `stuck`
    as (version, message) when a list is given, and logged."""
    if keep is None:
        return []
    old = archived_versions(arch)[keep:]
    gone = [(p.name, path_size(p)) for p in old]
    if dry_run:
        return gone
    removed = []
    for p, item in zip(old, gone):
        problem = _remove_folder(p)
        if problem:
            _logs.LOG.warning(f"could not remove archived version {p}: {problem}")
            if stuck is not None:
                stuck.append((p.name, problem))
            continue
        removed.append(item)
        _logs.LOG.info(f"removed archived version {p} (keeping the last {keep})")
    try:
        if arch.is_dir() and not any(arch.iterdir()):
            arch.rmdir()
    except OSError:
        pass                                 # an empty _archive folder left behind is harmless
    return removed


def _remove_folder(path, tries=3, pause=1.0):
    """Delete a folder and everything in it, trying again after a pause (a share can take a
    moment to let go of a file just closed). Returns None, or what stopped it, with the
    names still in the folder."""
    for i in range(tries):
        try:
            _remove(path)
            return None
        except FileNotFoundError:
            return None
        except OSError as e:
            error = e
            if i + 1 < tries:
                time.sleep(pause)
    try:
        left = sorted(n.name for n in path.iterdir())
    except OSError:
        left = []
    shown = ", ".join(left[:5]) + (", ..." if len(left) > 5 else "")
    return f"{error.strerror or error}" + (f" (still in it: {shown})" if left else "")


from . import common as _common, download as _download, logs as _logs  # noqa: E402,F401  (used inside functions; imported last)
