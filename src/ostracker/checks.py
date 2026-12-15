# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Checks: reading checksum files, and checking signatures with sqv or gpg.

    parse_checksums(text)                     {file name: "sha256:<hex>"} from SHA256SUMS-style files
                                              (a bare hash, as some per-file .sha256 files hold: name "")
    verify_signature(data, sig, entry)        "ok" or "not checked: ..."; raises BadSignature
                                              (sig None: data is clearsigned, split_clearsigned)
    signed_text(text)                         what a self-signed file's signature covers (clearsigned
                                              or signify -e): the only part checksums are read from

Checksum files come in two styles, both read here (and both may sit inside a clearsigned PGP
message, as Fedora's CHECKSUM files do):
    GNU   <hex>  <name>      or  <hex> *<name>        (sha256sum, Debian, Ubuntu...)
    BSD   SHA256 (<name>) = <hex>                     (FreeBSD, Fedora)

Signatures are checked against the entry's key file in definitions/keys, never against keys from
anywhere else: with sqv (Sequoia's small verifier, preferred) or gpg, whichever is installed.
OpenBSD signs with signify instead (keys "signify": one key file per release), checked with the
signify program (signify-openbsd on Debian and Ubuntu); OPNsense with a plain RSA key (keys
"openssl": a PEM public key per release), checked with openssl.
Without either the file is kept and noted "not checked"; a signature that is checked and fails
raises BadSignature, and the caller deletes what it covers.
"""
import base64
import re
import subprocess
import tempfile
from pathlib import Path

ALGOS = {32: "md5", 40: "sha1", 64: "sha256", 128: "sha512"}
NOT_CHECKED = "not checked"
# sqv's words for a signature it won't consider because of its format, not its content
OUTDATED = re.compile(r"Policy rejected|not considered secure")


class BadSignature(RuntimeError):
    """A signature that doesn't verify against the entry's pinned key."""


def parse_checksums(text):
    """{file name: "<algo>:<hex>"} from a checksum file's text (GNU or BSD style). A file listed
    with several hashes keeps the strongest. Sections headed "### SHA256SUMS:" (GParted,
    Clonezilla) say which hash follows; a section of one not known here (B2SUMS: BLAKE2, as long
    as SHA-512) is skipped."""
    out = {}
    rank = ["md5", "sha1", "sha256", "sha512"]
    section = None
    for line in text.splitlines():
        line = line.strip()
        head = re.match(r"^#+\s*(MD5|SHA1|SHA224|SHA256|SHA384|SHA512|B2|BLAKE2B?|BLAKE3)SUMS:?$", line)
        if head:
            section = head.group(1).lower()
            continue
        if section is not None and section not in rank:
            continue
        m = re.match(r"^(MD5|SHA1|SHA256|SHA512)\s*\((.+)\)\s*=\s*([0-9a-fA-F]+)$", line)
        if m:
            algo, name, hexd = m.group(1).lower(), m.group(2), m.group(3).lower()
        else:
            m = re.match(r"^([0-9a-fA-F]{32,128})(?:\s+\*?(.+))?$", line)
            if not m or len(m.group(1)) not in ALGOS:
                continue
            hexd, name = m.group(1).lower(), (m.group(2) or "").strip()     # "": a bare hash
            algo = ALGOS[len(hexd)]
        if {"md5": 32, "sha1": 40, "sha256": 64, "sha512": 128}[algo] != len(hexd):
            continue
        if section is not None and section != algo:
            continue
        name = name.lstrip("./") if name.startswith("./") else name
        if name in out and rank.index(out[name].split(":")[0]) > rank.index(algo):
            continue
        out[name] = f"{algo}:{hexd}"
    return out


def key_file(entry, keys_dir=None):
    """The entry's key file, or None if the list gives it none."""
    keys = entry.get("keys")
    return (Path(keys_dir or _lists.KEYS_DIR) / keys["file"]) if keys and "file" in keys else None


def split_clearsigned(text):
    """(signed text, armored signature) from a clearsigned file (-----BEGIN PGP SIGNED
    MESSAGE-----), as the OpenPGP standard defines the signed text: dash-escaping removed,
    trailing spaces and tabs removed from each line, no line break after the last line.
    Raises BadSignature if it isn't one."""
    m = re.search(r"-----BEGIN PGP SIGNED MESSAGE-----\r?\n(.*?)\r?\n\r?\n(.*?)\r?\n"
                  r"(-----BEGIN PGP SIGNATURE-----.*?-----END PGP SIGNATURE-----)", text, re.S)
    if not m:
        raise BadSignature("not a clearsigned file (no signed message and signature in it)")
    lines = [line[2:] if line.startswith("- ") else line for line in m.group(2).splitlines()]
    return "\n".join(line.rstrip(" \t") for line in lines), m.group(3) + "\n"


def signed_text(text):
    """The part of a file carrying its own signature that the signature covers: an OpenPGP
    clearsigned file's text (split_clearsigned), or what follows the two signature lines of a
    signify file made with -e (OpenBSD's SHA256.sig). Raises BadSignature for anything else."""
    if text.startswith("untrusted comment:"):
        lines = text.split("\n", 2)
        if len(lines) < 3:
            raise BadSignature("not a signify signature with the signed text in it")
        return lines[2]
    return split_clearsigned(text)[0]


def verify_signature(data, sig, entry, keys_dir=None):
    """Check that `sig` is a good signature over `data` (both files) by a key in the entry's key
    file; sig None: `data` is clearsigned (carries its signature inside). Returns "ok", or
    "not checked: <why>" when it can't be checked here; raises BadSignature when it's checked
    and wrong."""
    if "signify" in (entry.get("keys") or {}):
        return _verify_signify(data, sig, entry, keys_dir)
    if "openssl" in (entry.get("keys") or {}):
        return _verify_openssl(data, sig, entry, keys_dir)
    keyring = key_file(entry, keys_dir)
    if keyring is None or not keyring.is_file():
        return f"{NOT_CHECKED}: the list has no signing key for {entry.get('name', 'this entry')}"
    if sig is None:
        return _verify_clearsigned(data, entry, keyring, keys_dir)
    sqv = _programs.find_program("sqv")
    if sqv:
        r = subprocess.run([sqv, "--keyring", str(keyring)] + _sqv_args(sqv, sig, data),
                           capture_output=True, text=True, env=_programs.child_env())
        if r.returncode == 0:
            return "ok"
        if not OUTDATED.search(r.stderr + r.stdout):
            raise BadSignature(f"bad signature on {Path(data).name}: {(r.stderr or r.stdout).strip()[-300:]}")
        # sqv refuses signatures in formats it no longer trusts (version 3 signatures, SHA-1 key
        # bindings) whatever they say; gpg still checks them, so it does, and the result says so
        gpg = _programs.find_program("gpg")
        if not gpg:
            return f"{NOT_CHECKED}: signed in an old format sqv refuses (install gpg to check it)"
        return _verify_gpg(gpg, keyring, data, sig, entry) + " (by gpg: an old signature format sqv refuses)"
    gpg = _programs.find_program("gpg")
    if gpg:
        return _verify_gpg(gpg, keyring, data, sig, entry)
    return f"{NOT_CHECKED}: install sqv (or gpg) to check signatures"


def signify_program():
    """signify-openbsd (Debian, Ubuntu), else a signify that is OpenBSD's (on some systems that
    name is an unrelated e-mail signature program): None if there's neither."""
    prog = _programs.find_program("signify-openbsd")
    if prog:
        return prog
    prog = _programs.find_program("signify")
    if prog:
        r = subprocess.run([prog], capture_output=True, text=True, env=_programs.child_env())
        if "-V" in r.stderr + r.stdout:                 # its usage lists -C, -G, -S, -V
            return prog
    return None


def _verify_signify(data, sig, entry, keys_dir=None):
    """signify: sig None means `data` is the signature with the signed text inside it (signify -e,
    OpenBSD's SHA256.sig). Its comment line names the key ("verify with openbsd-80-base.pub"),
    which must be one the entry pins; without one, each pinned key is tried."""
    sig_file = Path(data if sig is None else sig)
    first = sig_file.read_text(encoding="utf-8", errors="replace").split("\n", 1)[0]
    pinned = entry["keys"]["signify"]
    m = re.match(r"untrusted comment: verify with (\S+)$", first.strip())
    if m and m.group(1) not in pinned:
        raise BadSignature(f"{sig_file.name} is signed with {m.group(1)}, which the list doesn't have")
    prog = signify_program()
    if not prog:
        return f"{NOT_CHECKED}: install signify (signify-openbsd) to check OpenBSD's signatures"
    errors = []
    with tempfile.TemporaryDirectory() as tmp:
        for name in [m.group(1)] if m else pinned:
            key = Path(keys_dir or _lists.KEYS_DIR) / name
            if sig is None:
                args = ["-V", "-e", "-p", str(key), "-x", str(data), "-m", str(Path(tmp) / "message")]
            else:
                args = ["-V", "-p", str(key), "-x", str(sig), "-m", str(data)]
            r = subprocess.run([prog] + args, capture_output=True, text=True, env=_programs.child_env())
            if r.returncode == 0:
                return "ok"
            errors.append((r.stderr or r.stdout).strip()[-300:])
    raise BadSignature(f"bad signature on {Path(data).name}: {'; '.join(errors)}")


def _verify_openssl(data, sig, entry, keys_dir=None):
    """An RSA or ECDSA signature over SHA-256, base64 (OPNsense's .sig files, Bazzite's cosign
    signatures over each image) or raw, against each of the
    entry's pinned public keys: `openssl dgst -sha256 -verify KEY -signature SIG DATA`."""
    if sig is None:
        raise BadSignature("openssl signatures sit in a file of their own; the list says inline")
    raw = Path(sig).read_bytes()
    try:
        raw = base64.b64decode(b"".join(raw.split()), validate=True)
    except ValueError:
        pass                                             # not base64: a raw signature already
    prog = _programs.find_program("openssl")
    if not prog:
        return f"{NOT_CHECKED}: install openssl to check {entry.get('name', 'this entry')}'s signatures"
    errors = []
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / "signature.bin"
        binary.write_bytes(raw)
        for name in entry["keys"]["openssl"]:
            key = Path(keys_dir or _lists.KEYS_DIR) / name
            r = subprocess.run([prog, "dgst", "-sha256", "-verify", str(key), "-signature", str(binary), str(data)],
                               capture_output=True, text=True, env=_programs.child_env())
            if r.returncode == 0:
                return "ok"
            errors.append(name)
    raise BadSignature(f"bad signature on {Path(data).name}: it doesn't verify with {', '.join(errors)}")


_SQV_FORM = {}


def _sqv_help(sqv):
    """sqv's --help text, read once per program (what it can do depends on its version)."""
    if sqv not in _SQV_FORM:
        r = subprocess.run([sqv, "--help"], capture_output=True, text=True, env=_programs.child_env())
        _SQV_FORM[sqv] = r.stdout + r.stderr
    return _SQV_FORM[sqv]


def _sqv_args(sqv, sig, data):
    """Newer sqv takes --signature-file SIG FILE; older ones (Debian 12's 1.1) take SIG FILE."""
    return (["--signature-file", str(sig), str(data)] if "--signature-file" in _sqv_help(sqv) else [str(sig), str(data)])


def _verify_clearsigned(data, entry, keyring, keys_dir=None):
    """A clearsigned file, read whole by the checker where it can: sqv --cleartext (sqv 1.2
    and later), else gpg. Only an older sqv without gpg gets the signed text taken out
    (split_clearsigned) and checked as a detached signature: sqv versions disagree on whether
    that text ends with a line break (1.1 wants none, 1.5 wants one), so it's the last resort."""
    sqv = _programs.find_program("sqv")
    gpg = _programs.find_program("gpg")
    if sqv and "--cleartext" in _sqv_help(sqv):
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([sqv, "--keyring", str(keyring), "--output", str(Path(tmp) / "text"),
                                "--cleartext", str(data)], capture_output=True, text=True, env=_programs.child_env())
        if r.returncode == 0:
            return "ok"
        if not OUTDATED.search(r.stderr + r.stdout):
            raise BadSignature(f"bad signature on {Path(data).name}: {(r.stderr or r.stdout).strip()[-300:]}")
        if not gpg:
            return f"{NOT_CHECKED}: signed in an old format sqv refuses (install gpg to check it)"
        return _verify_gpg(gpg, keyring, data, None, entry) + " (by gpg: an old signature format sqv refuses)"
    if gpg:
        split_clearsigned(Path(data).read_text(encoding="utf-8", errors="replace"))   # is it one?
        return _verify_gpg(gpg, keyring, data, None, entry)
    text, armored = split_clearsigned(Path(data).read_text(encoding="utf-8", errors="replace"))
    if not sqv:
        return f"{NOT_CHECKED}: install sqv (or gpg) to check signatures"
    with tempfile.TemporaryDirectory() as tmp:
        body, detached = Path(tmp) / Path(data).name, Path(tmp) / "signature.asc"
        body.write_text(text, encoding="utf-8")
        detached.write_text(armored, encoding="utf-8")
        return verify_signature(body, detached, entry, keys_dir)


def _verify_gpg(gpg, keyring, data, sig, entry):
    """gpg in a throwaway home folder holding only the entry's keys (sig None: data is clearsigned)."""
    pinned = {_keys.normal(fp) for fp in entry["keys"]["fingerprints"]}
    with tempfile.TemporaryDirectory() as home:
        base = [gpg, "--batch", "--no-tty", "--homedir", home]
        r = subprocess.run(base + ["--import", str(keyring)], capture_output=True, text=True,
                           env=_programs.child_env())
        if r.returncode != 0:
            return f"{NOT_CHECKED}: gpg couldn't read the key file ({r.stderr.strip()[-200:]})"
        r = subprocess.run(base + ["--status-fd", "1", "--verify"] + ([str(sig)] if sig else []) + [str(data)],
                           capture_output=True, text=True, env=_programs.child_env())
    valid = [l.split() for l in r.stdout.splitlines() if l.startswith("[GNUPG:] VALIDSIG ")]
    if r.returncode == 0 and valid and valid[0][-1].upper() in pinned:
        return "ok"
    raise BadSignature(f"bad signature on {Path(data).name}: {(r.stderr or r.stdout).strip()[-300:]}")


from . import keys as _keys, lists as _lists, programs as _programs  # noqa: E402,F401  (used inside functions; imported last)
