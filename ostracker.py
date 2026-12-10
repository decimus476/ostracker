#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Starts OS Tracker's command line from the source folder: python3 ostracker.py --help"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from ostracker import cli  # noqa: E402

if __name__ == "__main__":
    try:
        sys.exit(cli.main())
    except KeyboardInterrupt:
        sys.exit(130)
