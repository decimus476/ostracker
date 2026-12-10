#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Tidy definitions/os.json (the list) into its standard layout:

    python3 scripts/format_list.py                 rewrite the file in the standard layout
    python3 scripts/format_list.py --stamp 0.1.0   ... and set "app_version" (the release script)
    python3 scripts/format_list.py --check         only say whether the file is in the layout

The layout: one setting per line; each edition on a line of its own; each channel opened up,
one setting per line, with a list of {...} (versions) one item per line; anything else on one
line. Entries, and the settings in them, stay in the order they're written.
Edit the file by hand, then run this (the tests fail if it hasn't been run).
"""
import argparse
import json
import sys
from pathlib import Path

LIST = Path(__file__).resolve().parent.parent / "definitions" / "os.json"


def one_line(value):
    return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))


def _block(open_, close, rows, pad):
    """Lines for a { } or [ ] holding `rows` (each already a list of lines), commas between."""
    out = [open_]
    for i, row in enumerate(rows):
        row = list(row)
        if i < len(rows) - 1:
            row[-1] += ","
        out += [pad + line for line in row]
    return out + [close]


def _items(values):
    """A list of {...}, one item per line."""
    return _block("[", "]", [[one_line(v)] for v in values], "  ")


def _setting(key, value, opened):
    """The lines of one `"key": value`, the value opened up by `opened(value)` if it gives lines."""
    lines = opened(value) if opened else None
    if not lines:
        return [f"{one_line(key)}: {one_line(value)}"]
    return [f"{one_line(key)}: {lines[0]}"] + lines[1:]


def _channel(spec):
    return _block("{", "}", [_setting(k, v, _items if isinstance(v, list) and v and all(isinstance(x, dict) for x in v) else None)
                             for k, v in spec.items()], "  ")


def _entry(entry):
    def opened(key):
        if key == "editions":
            return lambda v: _items(v) if isinstance(v, list) and v else None
        if key == "channels":
            return lambda v: _block("{", "}", [_setting(c, s, _channel) for c, s in v.items()], "  ") \
                if isinstance(v, dict) and v else None
        return None
    return _block("{", "}", [_setting(k, v, opened(k)) for k, v in entry.items()], "  ")


def format_list(data):
    """The standard text of a list (a dict)."""
    def opened(key):
        if key == "entries":
            return lambda v: _block("{", "}", [_setting(eid, e, _entry) for eid, e in v.items()], "  ") \
                if isinstance(v, dict) and v else None
        return None
    text = "\n".join(_block("{", "}", [_setting(k, v, opened(k)) for k, v in data.items()], "  ")) + "\n"
    assert json.loads(text) == data, "the tidied list reads differently"
    return text


def main():
    ap = argparse.ArgumentParser(description="Tidy definitions/os.json into its standard layout.")
    ap.add_argument("--stamp", metavar="X.Y.Z", help='also set "app_version"')
    ap.add_argument("--check", action="store_true", help="only check the layout (exit 1 if it isn't)")
    args = ap.parse_args()
    text = LIST.read_text(encoding="utf-8")
    data = json.loads(text)
    if args.stamp:
        data["app_version"] = args.stamp
    tidy = format_list(data)
    if args.check:
        if tidy != text:
            sys.exit(f"{LIST} isn't in the standard layout: run python3 scripts/format_list.py")
        print("ok")
        return
    LIST.write_text(tidy, encoding="utf-8")
    print(f"wrote {LIST}: {len(data.get('entries', {}))} entries")


if __name__ == "__main__":
    main()
