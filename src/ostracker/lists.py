# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""The list of operating systems (definitions/os.json): loading it and checking each entry.

The file:
    {"schema": 1, "app_version": "0.1.0",
     "entries": {"<id>": {
         "name": "Debian", "kind": "linux", "section": "distributions",
         "home": "https://www.debian.org/",
         "eol": "debian",                    endoflife.date product, or {"<line>": "YYYY-MM-DD"}
         "keys": {"file": "debian.asc", "fingerprints": ["DF9B...", ...]},   or absent
         "cpu": {"x86-64": "amd64", "arm64": "arm64", "riscv64": "riscv64"},  the source's names
         "editions": [{"id": "netinst", "name": "Net install", "kind": "netinst",
                       "match": "-netinst\\.iso$", "main": true}, ...],
         "channels": {"stable": {"source": "mirror", ...}, "rolling": {...}},
         "why": "notes for the maintainer"}}}

Files are only ever downloaded when they match one of the entry's editions, so a listing's
other files (logs, package lists, DVD 2 to 20...) are never picked by accident.
"""
import json
import re
from pathlib import Path


DEFINITIONS_FILE = Path(__file__).resolve().parent.parent.parent / "definitions" / "os.json"
KEYS_DIR = DEFINITIONS_FILE.parent / "keys"
SCHEMA = 1

KINDS = {"linux": "Linux", "bsd": "BSD", "windows": "Windows", "macos": "macOS", "mobile": "Mobile"}
SECTIONS = {"distributions": "Distributions", "tools": "Tools", "appliances": "Appliances"}
CHANNELS = ("stable", "testing", "rolling")
CPU_TYPES = ("x86-64", "arm64", "riscv64")          # anything else is "other" (hoarding only)
IMAGE_KINDS = ("installer", "netinst", "dvd", "live", "board")

ENTRY_KEYS = {"name", "kind", "section", "home", "eol", "keys", "cpu", "editions", "channels", "mirrors",
              "unverified", "why"}
EDITION_KEYS = {"id", "name", "kind", "match", "main", "why"}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")     # entry and edition ids: also folder names


class ListError(ValueError):
    """An entry (or the whole list) that can't be used."""


def _check_regex(where, pattern):
    try:
        re.compile(pattern)
    except (re.error, TypeError) as e:
        raise ListError(f"{where}: not a valid pattern ({e})") from None


def _https(where, url):
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ListError(f"{where}: links must start with https:// ({url!r})")


def validate_entry(eid, e, keys_dir=None):
    """Check one entry; raises ListError saying what's wrong. Returns the entry."""
    keys_dir = keys_dir or KEYS_DIR
    if not ID_RE.match(eid):
        raise ListError(f"{eid!r}: ids are lowercase letters, digits and hyphens")
    if not isinstance(e, dict):
        raise ListError(f"{eid}: not an object")
    extra = set(e) - ENTRY_KEYS
    if extra:
        raise ListError(f"{eid}: unknown keys {sorted(extra)}")
    for key in ("name", "kind", "section", "editions", "channels"):
        if key not in e:
            raise ListError(f"{eid}: {key} is missing")
    if e["kind"] not in KINDS:
        raise ListError(f"{eid}: kind must be one of {list(KINDS)}")
    if e["section"] not in SECTIONS:
        raise ListError(f"{eid}: section must be one of {list(SECTIONS)}")
    if "home" in e:
        _https(f"{eid}: home", e["home"])
    eol = e.get("eol")
    if eol is not None and not isinstance(eol, (str, dict)):
        raise ListError(f"{eid}: eol is an endoflife.date product name or {{line: date}}")
    if isinstance(eol, dict):
        for line, date in eol.items():
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(date)):
                raise ListError(f"{eid}: eol date for {line} must be YYYY-MM-DD")
    cpu = e.get("cpu", {})
    if not isinstance(cpu, dict) or set(cpu) - set(CPU_TYPES) - {"other"}:
        raise ListError(f"{eid}: cpu names must be among {list(CPU_TYPES)} and other")

    editions = e["editions"]
    if not isinstance(editions, list) or not editions:
        raise ListError(f"{eid}: needs at least one edition")
    seen = set()
    for ed in editions:
        if not isinstance(ed, dict) or set(ed) - EDITION_KEYS or not {"id", "name", "kind", "match"} <= set(ed):
            raise ListError(f"{eid}: each edition has id, name, kind and match (and maybe main, why)")
        if not ID_RE.match(ed["id"]) or ed["id"] in seen:
            raise ListError(f"{eid}: edition id {ed['id']!r} is invalid or used twice")
        seen.add(ed["id"])
        if ed["kind"] not in IMAGE_KINDS:
            raise ListError(f"{eid}/{ed['id']}: kind must be one of {list(IMAGE_KINDS)}")
        _check_regex(f"{eid}/{ed['id']}", ed["match"])
    if sum(bool(ed.get("main")) for ed in editions) != 1:
        raise ListError(f"{eid}: exactly one edition is the main one (\"main\": true)")

    channels = e["channels"]
    if not isinstance(channels, dict) or not channels or set(channels) - set(CHANNELS):
        raise ListError(f"{eid}: channels are among {list(CHANNELS)}")
    for ch, spec in channels.items():
        if not isinstance(spec, dict):
            raise ListError(f"{eid}/{ch}: not an object")
        source = spec.get("source")
        if source not in _sources.FETCHERS:
            raise ListError(f"{eid}/{ch}: unknown source {source!r} (known: {sorted(_sources.FETCHERS)})")
        _sources.check_spec(f"{eid}/{ch}", spec)
        if spec["source"] == "mirror" and "checksums" not in spec and "unverified" not in e:
            raise ListError(f"{eid}/{ch}: mirror needs checksums (only an entry marked unverified goes without)")
    _mirrors.check_mirrors(eid, e)
    if "unverified" in e:
        u = e["unverified"]
        if not isinstance(u, dict) or set(u) != {"page", "download", "why"}:
            raise ListError(f"{eid}: unverified is {{page, download, why}}")
        _https(f"{eid}: unverified page", u["page"])
        _https(f"{eid}: unverified download", u["download"])

    keys = e.get("keys")
    if isinstance(keys, dict) and len(keys) == 1 and set(keys) <= {"signify", "openssl"}:
        (kind, names), = keys.items()
        if not isinstance(names, list) or not names:
            raise ListError(f"{eid}: keys {kind} is a list of key files")
        for name in names:
            path = keys_dir / name
            if path.parent != keys_dir or not path.is_file():
                raise ListError(f"{eid}: key file {name} isn't in {keys_dir}")
            try:
                (_keys.signify_key if kind == "signify" else _keys.openssl_key)(path.read_text(encoding="utf-8"))
            except (OSError, _keys.KeyFileError) as err:
                raise ListError(f"{eid}: can't read {name}: {err}") from None
    elif keys is not None:
        if not isinstance(keys, dict) or set(keys) != {"file", "fingerprints"}:
            raise ListError(f"{eid}: keys has file and fingerprints (or signify / openssl: key files)")
        path = keys_dir / keys["file"]
        if path.parent != keys_dir or not path.is_file():
            raise ListError(f"{eid}: key file {keys['file']} isn't in {keys_dir}")
        try:
            found = _keys.fingerprints(path.read_text(encoding="utf-8"))
        except (OSError, _keys.KeyFileError) as err:
            raise ListError(f"{eid}: can't read {keys['file']}: {err}") from None
        pinned = [_keys.normal(fp) for fp in keys["fingerprints"]]
        if sorted(found) != sorted(pinned):
            raise ListError(f"{eid}: {keys['file']} holds {found}, but the entry pins {pinned}")
    return e


def load(path=None, keys_dir=None):
    """The list as {id: entry}, plus the problems found ([message]). An entry with a problem is
    left out (with a message) rather than stopping everything; a list that can't be read at all
    raises ListError."""
    path = Path(path or DEFINITIONS_FILE)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ListError(f"can't read {path}: {e}") from None
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("entries"), dict):
        raise ListError(f"{path}: not a schema {SCHEMA} list")
    entries, problems = {}, []
    for eid, e in data["entries"].items():
        try:
            entries[eid] = validate_entry(eid, e, keys_dir)
        except ListError as err:
            problems.append(str(err))
    return entries, problems


def main_edition(entry):
    """The entry's main edition id."""
    return next(ed["id"] for ed in entry["editions"] if ed.get("main"))


def first_channel(entry):
    """The channel following an entry starts with: stable if it has one, else rolling (or testing)."""
    return next(ch for ch in ("stable", "rolling", "testing") if ch in entry["channels"])


from . import keys as _keys, mirrors as _mirrors, sources as _sources  # noqa: E402,F401  (used inside functions; imported last)
