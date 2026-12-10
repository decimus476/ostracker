#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Prints OS Tracker's version (the single source is __version__ in src/ostracker/__init__.py).
sed -n 's/^__version__ = "\([^"]*\)".*/\1/p' "$(dirname "$0")/../src/ostracker/__init__.py"
