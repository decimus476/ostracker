# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
# (copied from Emu Tracker 1.9.1's tokens.py, see docs/copied-from-emutracker.md)
"""The GitHub token: its file and the environment variable. A few entries (tools published as
GitHub releases) are checked through GitHub's API, which allows 60 checks an hour without one."""
import contextlib
import io
import os
import re
import urllib.error


def _read_token_file(path):
    """The token in a github_token.txt: the first line that isn't blank or a # comment."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return ""
    return next((l.strip() for l in lines if l.strip() and not l.strip().startswith("#")), "")


TOKEN_TEMPLATE = """# GitHub token for OS Tracker: the app and the command line (optional)
#
# Without a token GitHub allows 60 checks an hour. With one it allows 5,000.
#
# To make one: github.com > Settings > Developer settings > Personal access tokens >
# Fine-grained tokens > Generate new token. Repository access: "Public repositories
# (read-only)". No permissions are needed. Give it an expiry date.
#
# Paste the token on its own line below (lines starting with # are ignored).
# Keep this file private.

"""


def token_file():
    """Where the GitHub token is kept: github_token.txt in this computer's settings folder
    (e.g. ~/.config/ostracker/), shared by the app and the command line. Only if the user chose
    to keep it with the data (after a warning) is it in the data folder, which may be on a
    shared drive."""
    return (_appdata.default_app_dirs()[0] if _appdata.token_kept_apart() else _appdata.app_dirs()[0]) / _common.TOKEN_FILE


def save_github_token(token):
    """Write the token (or none) to token_file(), with the instructions above it."""
    _common._write_private(token_file(), TOKEN_TEMPLATE + (token + "\n" if token else ""))


TOKEN_ENV = "OSTRACKER_GITHUB_TOKEN"       # e.g. set in a container's settings


def load_github_token():
    """The GitHub token: from the TOKEN_ENV environment variable if it's set (how containers
    are usually given settings), else from token_file(), creating that file (with
    instructions, no token) if it doesn't exist. Returns where it came from, or "" if there's
    no token."""
    env = os.environ.get(TOKEN_ENV, "").strip()
    if env:
        _common.GITHUB.update(token=env, source=f"the {TOKEN_ENV} environment variable")
        return _common.GITHUB["source"]
    path = token_file()
    if not path.exists():
        try:
            _common._write_private(path, TOKEN_TEMPLATE)
        except OSError:
            pass
    token = _read_token_file(path)
    _common.GITHUB.update(token=token, source=str(path) if token else "")
    if token and not re.fullmatch(r"[A-Za-z0-9_]+", token):
        print(f"  !! The GitHub token in {path} contains spaces or other unexpected "
              f"characters: check it was copied correctly.")
    return _common.GITHUB["source"]


def check_github_token():
    """Ask GitHub whether the token works. Returns (ok, message). Checking the rate
    limit doesn't use up any of the hourly checks."""
    try:
        with contextlib.redirect_stdout(io.StringIO()):          # no "GET ..." line
            info = _net.get_json("https://api.github.com/rate_limit")
        core = info["resources"]["core"]
        if core.get("limit", 0) <= 60:
            return False, "GitHub didn't accept it as a token (still limited to 60 checks an hour)"
        return True, f"GitHub accepted it: {core['limit']:,} checks an hour ({core['remaining']:,} left now)"
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return False, "GitHub rejected it (HTTP 401): it's mistyped, expired or revoked"
        return None, f"couldn't check it with GitHub (HTTP {e.code}); using it anyway"
    except Exception as e:
        return None, f"couldn't check it with GitHub ({e}); using it anyway"


from . import appdata as _appdata, common as _common, net as _net  # noqa: E402,F401  (used inside functions; imported last)
