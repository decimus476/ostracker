# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Checks: reading checksum files, and checking signatures with sqv or gpg.

    parse_checksums(text)                     {file name: "sha256:<hex>"} from SHA256SUMS-style files
    verify_signature(data, sig, entry)        "ok" or "not checked: ..."; raises BadSignature

Checksum files come in two styles, both read here (and both may sit inside a clearsigned PGP
message, as Fedora's CHECKSUM files do):
    GNU   <hex>  <name>      or  <hex> *<name>        (sha256sum, Debian, Ubuntu...)
    BSD   SHA256 (<name>) = <hex>                     (FreeBSD, Fedora)

Signatures are checked against the entry's key file in definitions/keys, never against keys from
anywhere else: with sqv (Sequoia's small verifier, preferred) or gpg, whichever is installed.
Without either the file is kept and noted "not checked"; a signature that is checked and fails
raises BadSignature, and the caller deletes what it covers.
"""
import re
import subprocess
import tempfile
from pathlib import Path

ALGOS = {32: "md5", 40: "sha1", 64: "sha256", 128: "sha512"}
NOT_CHECKED = "not checked"


class BadSignature(RuntimeError):
    """A signature that doesn't verify against the entry's pinned key."""


def parse_checksums(text):
    """{file name: "<algo>:<hex>"} from a checksum file's text (GNU or BSD style)."""
    out = {}
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r"^(MD5|SHA1|SHA256|SHA512)\s*\((.+)\)\s*=\s*([0-9a-fA-F]+)$", line)
        if m:
            algo, name, hexd = m.group(1).lower(), m.group(2), m.group(3).lower()
        else:
            m = re.match(r"^([0-9a-fA-F]{32,128})\s+\*?(.+)$", line)
            if not m or len(m.group(1)) not in ALGOS:
                continue
            hexd, name = m.group(1).lower(), m.group(2).strip()
            algo = ALGOS[len(hexd)]
        if {"md5": 32, "sha1": 40, "sha256": 64, "sha512": 128}[algo] != len(hexd):
            continue
        name = name.lstrip("./") if name.startswith("./") else name
        out[name] = f"{algo}:{hexd}"
    return out


def key_file(entry, keys_dir=None):
    """The entry's key file, or None if the list gives it none."""
    keys = entry.get("keys")
    return (Path(keys_dir or _lists.KEYS_DIR) / keys["file"]) if keys else None


def verify_signature(data, sig, entry, keys_dir=None):
    """Check that `sig` is a good signature over `data` (both files) by a key in the entry's key
    file. Returns "ok", or "not checked: <why>" when it can't be checked here; raises
    BadSignature when it's checked and wrong."""
    keyring = key_file(entry, keys_dir)
    if keyring is None or not keyring.is_file():
        return f"{NOT_CHECKED}: the list has no signing key for {entry.get('name', 'this entry')}"
    sqv = _programs.find_program("sqv")
    if sqv:
        r = subprocess.run([sqv, "--keyring", str(keyring)] + _sqv_args(sqv, sig, data),
                           capture_output=True, text=True, env=_programs.child_env())
        if r.returncode == 0:
            return "ok"
        raise BadSignature(f"bad signature on {Path(data).name}: {(r.stderr or r.stdout).strip()[-300:]}")
    gpg = _programs.find_program("gpg")
    if gpg:
        return _verify_gpg(gpg, keyring, data, sig, entry)
    return f"{NOT_CHECKED}: install sqv (or gpg) to check signatures"


_SQV_FORM = {}


def _sqv_args(sqv, sig, data):
    """Newer sqv takes --signature-file SIG FILE; older ones (Debian 12's 1.1) take SIG FILE.
    Which one is read from its --help, once per program."""
    if sqv not in _SQV_FORM:
        r = subprocess.run([sqv, "--help"], capture_output=True, text=True, env=_programs.child_env())
        _SQV_FORM[sqv] = "--signature-file" in (r.stdout + r.stderr)
    return (["--signature-file", str(sig), str(data)] if _SQV_FORM[sqv] else [str(sig), str(data)])


def _verify_gpg(gpg, keyring, data, sig, entry):
    """gpg in a throwaway home folder holding only the entry's keys."""
    pinned = {_keys.normal(fp) for fp in entry["keys"]["fingerprints"]}
    with tempfile.TemporaryDirectory() as home:
        base = [gpg, "--batch", "--no-tty", "--homedir", home]
        r = subprocess.run(base + ["--import", str(keyring)], capture_output=True, text=True,
                           env=_programs.child_env())
        if r.returncode != 0:
            return f"{NOT_CHECKED}: gpg couldn't read the key file ({r.stderr.strip()[-200:]})"
        r = subprocess.run(base + ["--status-fd", "1", "--verify", str(sig), str(data)],
                           capture_output=True, text=True, env=_programs.child_env())
    valid = [l.split() for l in r.stdout.splitlines() if l.startswith("[GNUPG:] VALIDSIG ")]
    if r.returncode == 0 and valid and valid[0][-1].upper() in pinned:
        return "ok"
    raise BadSignature(f"bad signature on {Path(data).name}: {(r.stderr or r.stdout).strip()[-300:]}")


from . import keys as _keys, lists as _lists, programs as _programs  # noqa: E402,F401  (used inside functions; imported last)
