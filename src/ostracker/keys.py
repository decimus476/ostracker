# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Signing key files (definitions/keys/<entry>.asc): reading the fingerprints in them.

Checking a signature is left to sqv / gpg (see checks.py). This only reads OpenPGP key files far
enough to list the fingerprints of the keys in them, so the list check can make sure each
entry's key file holds exactly the keys its "fingerprints" pin (a swapped or damaged file is
caught before anything trusts it).

    fingerprints(text)   the primary keys' fingerprints in an armored key file, uppercase hex
    signify_key(text)    the key ID of a signify public key file (OpenBSD's openbsd-80-base.pub)
    openssl_key(text)    the SHA-256 of a PEM public key's DER bytes (OPNsense's OPNsense-26.7.pub)
"""
import base64
import hashlib
import re


class KeyFileError(ValueError):
    """The key file isn't a readable OpenPGP public key file."""


_ARMOR = re.compile(r"-----BEGIN PGP PUBLIC KEY BLOCK-----\r?\n(.*?)-----END PGP PUBLIC KEY BLOCK-----", re.S)


def _crc24(data):
    """The armor checksum (RFC 4880, 6.1)."""
    crc = 0xB704CE
    for byte in data:
        crc ^= byte << 16
        for _ in range(8):
            crc <<= 1
            if crc & 0x1000000:
                crc ^= 0x1864CFB
    return crc & 0xFFFFFF


def dearmor(text):
    """The binary data of every armored public key block in `text`, joined."""
    blocks = _ARMOR.findall(text)
    if not blocks:
        raise KeyFileError("no PGP PUBLIC KEY BLOCK in it")
    out = b""
    for block in blocks:
        lines = [l.strip() for l in block.splitlines()]
        if "" in lines:                          # headers ("Comment: ...") end at a blank line
            lines = lines[lines.index("") + 1:]
        crc = next((l for l in lines if l.startswith("=")), None)
        body = "".join(l for l in lines if l and not l.startswith("="))
        try:
            data = base64.b64decode(body, validate=True)
        except ValueError:
            raise KeyFileError("damaged armor (not base64)") from None
        if crc and int.from_bytes(base64.b64decode(crc[1:]), "big") != _crc24(data):
            raise KeyFileError("damaged armor (checksum mismatch)")
        out += data
    return out


def _packets(data):
    """(tag, body) for each OpenPGP packet."""
    i = 0
    while i < len(data):
        head = data[i]
        if not head & 0x80:
            raise KeyFileError("not an OpenPGP packet")
        if head & 0x40:                          # new format
            tag, i = head & 0x3F, i + 1
            first = data[i]
            if first < 192:
                length, i = first, i + 1
            elif first < 224:
                length, i = ((first - 192) << 8) + data[i + 1] + 192, i + 2
            elif first == 255:
                length, i = int.from_bytes(data[i + 1:i + 5], "big"), i + 5
            else:
                raise KeyFileError("partial packet lengths aren't used in key files")
        else:                                    # old format
            tag, ltype, i = (head >> 2) & 0x0F, head & 3, i + 1
            if ltype == 3:
                raise KeyFileError("indeterminate packet length")
            n = (1, 2, 4)[ltype]
            length, i = int.from_bytes(data[i:i + n], "big"), i + n
        if i + length > len(data):
            raise KeyFileError("cut short")
        yield tag, data[i:i + length]
        i += length


def _fingerprint(body):
    """A public key packet's fingerprint (version 4: SHA-1; version 6: SHA-256)."""
    if body[:1] == b"\x04":
        return hashlib.sha1(b"\x99" + len(body).to_bytes(2, "big") + body).hexdigest().upper()
    if body[:1] == b"\x06":
        return hashlib.sha256(b"\x9b" + len(body).to_bytes(4, "big") + body).hexdigest().upper()
    raise KeyFileError(f"key version {body[0]} isn't supported")


def fingerprints(text):
    """The fingerprints of the primary keys (not subkeys) in an armored key file."""
    out = []
    for tag, body in _packets(dearmor(text)):
        if tag == 6 and _fingerprint(body) not in out:     # (a key server may send one twice)
            out.append(_fingerprint(body))
    return out


def signify_key(text):
    """A signify public key file is a comment line and the key: base64 of "Ed", an 8-byte key ID
    and the 32-byte Ed25519 key. Returns the key ID (hex); raises KeyFileError if it isn't one."""
    lines = [line for line in text.splitlines() if line.strip()]
    try:
        if len(lines) != 2 or not lines[0].startswith("untrusted comment: "):
            raise ValueError
        raw = base64.b64decode(lines[1].strip(), validate=True)
    except ValueError:
        raise KeyFileError("not a signify public key file (a comment line, then the key)") from None
    if len(raw) != 42 or raw[:2] != b"Ed":
        raise KeyFileError("not a signify Ed25519 public key")
    return raw[2:10].hex()


def openssl_key(text):
    """A PEM public key file (-----BEGIN PUBLIC KEY-----): the SHA-256 of its key (hex), as
    `openssl pkey -pubin -outform DER | sha256sum` gives it. Raises KeyFileError if it isn't one."""
    m = re.fullmatch(r"\s*-----BEGIN PUBLIC KEY-----\s*([A-Za-z0-9+/=\s]+?)\s*-----END PUBLIC KEY-----\s*", text)
    try:
        if not m:
            raise ValueError
        der = base64.b64decode("".join(m.group(1).split()), validate=True)
    except ValueError:
        raise KeyFileError("not a PEM public key file (-----BEGIN PUBLIC KEY-----)") from None
    if der[:1] != b"\x30":                               # a DER SEQUENCE
        raise KeyFileError("not a PEM public key file (no key inside)")
    return hashlib.sha256(der).hexdigest()


def normal(fp):
    """A fingerprint as uppercase hex without spaces."""
    return re.sub(r"\s+", "", fp).upper()
