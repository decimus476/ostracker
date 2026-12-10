#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Make a key file for definitions/keys from a downloaded public key (armored or binary): keeps
only the key itself, its names (user IDs), its subkeys and its own signatures on them. Signatures
by other people's keys go, and so does anything gpg 2.2 can't read (newer-format signatures key
servers add, photos).

    python3 scripts/clean_key.py downloaded.asc FINGERPRINT [FINGERPRINT ...] > definitions/keys/<file>.asc

Only the keys named by fingerprint are kept (check them against the project's own documentation
first). Then check the result reads:  gpg --show-keys definitions/keys/<file>.asc
"""
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from ostracker import keys  # noqa: E402

PUBKEY, SIG, UID, SUBKEY = 6, 2, 13, 14


def _subpackets(data):
    i = 0
    while i < len(data):
        first = data[i]
        if first < 192:
            length, i = first, i + 1
        elif first < 255:
            length, i = ((first - 192) << 8) + data[i + 1] + 192, i + 2
        else:
            length, i = int.from_bytes(data[i + 1:i + 5], "big"), i + 5
        yield data[i] & 0x7F, data[i + 1:i + length]
        i += length


def issuer(sig):
    """The key ID (last 16 hex digits) of a version 4 signature's issuer, or None."""
    if sig[:1] != b"\x04":
        return None
    hashed = int.from_bytes(sig[4:6], "big")
    unhashed = int.from_bytes(sig[6 + hashed:8 + hashed], "big")
    for kind, body in list(_subpackets(sig[6:6 + hashed])) + list(_subpackets(sig[8 + hashed:8 + hashed + unhashed])):
        if kind == 33:                       # issuer fingerprint
            return body[1:].hex().upper()[-16:]
        if kind == 16:                       # issuer key ID
            return body.hex().upper()
    return None


def _packet(tag, body):
    n = len(body)
    if n < 192:
        length = bytes([n])
    elif n < 8384:
        n -= 192
        length = bytes([(n >> 8) + 192, n & 0xFF])
    else:
        length = b"\xff" + n.to_bytes(4, "big")
    return bytes([0xC0 | tag]) + length + body


def clean(raw, wanted):
    """raw: the key file's bytes, armored (-----BEGIN PGP...) or binary (.gpg)."""
    wanted = {keys.normal(fp) for fp in wanted}
    data = keys.dearmor(raw.decode("ascii", "replace")) if b"-----BEGIN PGP" in raw[:200] else raw
    out, keep, own = b"", False, None
    for tag, body in keys._packets(data):
        if tag == PUBKEY:
            fp = keys._fingerprint(body)
            keep, own = fp in wanted, fp[-16:]
            wanted.discard(fp) if keep else None
        elif tag not in (SIG, UID, SUBKEY):
            continue                         # photos, trust packets...
        if not keep or (tag == SIG and issuer(body) != own):
            continue
        out += _packet(tag, body)
    if wanted:
        sys.exit(f"not in the file: {', '.join(sorted(wanted))}")
    return out


def armor(data):
    b64 = base64.b64encode(data).decode()
    crc = base64.b64encode(keys._crc24(data).to_bytes(3, "big")).decode()
    lines = [b64[i:i + 64] for i in range(0, len(b64), 64)]
    return "-----BEGIN PGP PUBLIC KEY BLOCK-----\n\n" + "\n".join(lines) + f"\n={crc}\n-----END PGP PUBLIC KEY BLOCK-----\n"


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    sys.stdout.write(armor(clean(Path(argv[0]).read_bytes(), argv[1:])))


if __name__ == "__main__":
    main(sys.argv[1:])
