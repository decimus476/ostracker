# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
# OS Tracker is free software under the GNU General Public License, version 3 or later;
# it comes with NO WARRANTY. See the LICENSE file for details.
"""OS Tracker's backend (standard library only): the index of its modules.

Every name the modules below define can be reached here (tracker.download_part,
tracker.COLLECTION_LOCK...), always live: reading tracker.X reads it from the module that owns
it, and setting tracker.X (as tests do, e.g. mock.patch.object(tracker, "http_open", ...)) sets
it there. Unlike Emu Tracker's index, the list of owners is built when this module loads, from
what each module defines itself (not what it imports), and two modules defining the same name
is an error.

    common     shared values: the GitHub token holder, user agent, write_safely
    logs       ostracker.log
    model      Asset, Release
    net        http_open, get_json, get_text
    programs   starting other programs (child_env, find_program)
    appdata    where the settings and cache are kept; settings.json values
    tokens     the GitHub token file and environment variable
    lock       one copy at a time (.ostracker.lock)
    files      archiving old versions, checksum lists, disk space, usage, the keep count
    download   download_part (resume + verify) and the progress bars
    manifest   manifest.json and checksums.sha256 per entry
    delete     an entry's files, and deleting them by hand
    keys       signing key files: the fingerprints in them
    lists      the list (definitions/os.json): loading and checking entries
    sorting    which edition a file belongs to
    sources    fetchers: one per way projects publish (FETCHERS), Want
    eol        which release lines are supported (endoflife.date, the list's own dates)
    checks     checksum files, signatures (sqv / gpg)
    settings   settings.json: what you follow and how
    folders    the folder layout: <main folder>/<kind>/<entry>/<line>/
    process    plan() and run(): updating one entry
    collection verify and trim: looking after what's been downloaded
    cli        the command line: main()
"""
import importlib
import inspect
import sys
import types

MODULES = ("common", "logs", "model", "net", "programs", "appdata", "tokens", "lock", "files",
           "download", "manifest", "delete", "keys", "lists", "sorting", "sources", "eol", "checks", "settings", "folders",
           "mirrors", "process", "collection", "cli")


def _owned(module):
    """The names `module` defines itself: its functions, classes and values, but not modules
    or functions and classes it imported from elsewhere."""
    for name, value in vars(module).items():
        if name.startswith("__") or isinstance(value, types.ModuleType):
            continue
        if (inspect.isfunction(value) or inspect.isclass(value)) and value.__module__ != module.__name__:
            continue
        yield name


_OWNER = {}
for _m in MODULES:
    _mod = importlib.import_module(f"{__package__}.{_m}")
    for _name in _owned(_mod):
        if _name in _OWNER:
            raise ImportError(f"{_name} is defined in both {_OWNER[_name]} and {_m}: rename one")
        _OWNER[_name] = _m
del _m, _mod, _name


class _Index(types.ModuleType):
    """Reads, writes and deletes of a name go to the module that owns it."""
    def __getattr__(self, name):
        if name in _OWNER:
            return getattr(sys.modules[f"{__package__}.{_OWNER[name]}"], name)
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    def __setattr__(self, name, value):
        if name in _OWNER:
            setattr(sys.modules[f"{__package__}.{_OWNER[name]}"], name, value)
        else:
            super().__setattr__(name, value)

    def __delattr__(self, name):
        if name in _OWNER:
            delattr(sys.modules[f"{__package__}.{_OWNER[name]}"], name)
        else:
            super().__delattr__(name)

    def __dir__(self):
        return sorted(set(super().__dir__()) | set(_OWNER))


sys.modules[__name__].__class__ = _Index
