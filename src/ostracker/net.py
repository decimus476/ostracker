# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
# (copied from Emu Tracker 1.9.1's net.py, see docs/copied-from-emutracker.md)
"""HTTP: http_open, get_json, get_text."""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request


PLAIN_UA = "ostracker/1.0"
# Sites that answer browsers (anything with "Mozilla" in the user agent) with a web page
# instead of the file or data: SourceForge ("your download will start shortly").
PLAIN_UA_HOSTS = ("sourceforge.net", "dl.fedoraproject.org")   # dl.fedoraproject.org: a bot check for browsers


class _GitHubRedirect(urllib.request.HTTPRedirectHandler):
    """Follows redirects like urllib's own, but keeps the GitHub token when GitHub's API sends a
    request on to another address of its own (a renamed or moved repository: 301 to
    api.github.com/repositories/<id>/...). Anywhere else, the token stays behind."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        token = req.unredirected_hdrs.get("Authorization")
        if new is not None and token and _is_github_api(new.full_url):
            new.add_unredirected_header("Authorization", token)
        return new


_GITHUB_OPENER = urllib.request.build_opener(_GitHubRedirect)



VERBOSE = {"on": False}       # print each web request (--verbose)

def _is_github_api(url):
    parts = urllib.parse.urlsplit(url)
    return parts.scheme == "https" and (parts.hostname or "").lower() == "api.github.com"


def http_open(url, retries=2, timeout=20, plain_ua=False, extra_headers=None, method="GET"):
    """Open a URL with the right headers for the site, retrying once on network errors.
    Errors that a retry can't fix (401/403/404/416) are raised straight away."""
    headers = {"User-Agent": _common.UA}
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    if plain_ua or any(host == h or host.endswith("." + h) for h in PLAIN_UA_HOSTS):
        headers["User-Agent"] = PLAIN_UA
    token = _common.GITHUB["token"]
    github_api = _is_github_api(url)
    if github_api:
        headers["Accept"] = "application/vnd.github+json"
    headers.update(extra_headers or {})
    last = None
    for attempt in range(retries):
        said = f"{method} {url}" + (f" (retry {attempt})" if attempt else "")
        _logs.LOG.debug(said)
        if VERBOSE["on"]:
            print("    " + said, flush=True)
        try:
            req = urllib.request.Request(url, headers=headers, method=method)
            if github_api and token:
                # The token goes to GitHub's API only: judged by the real host name (a link like
                # https://api.github.com.example.org/ doesn't get it). It's an "unredirected"
                # header, which urllib doesn't pass on; _GitHubRedirect passes it on within
                # GitHub's API only.
                req.add_unredirected_header("Authorization", f"Bearer {token}")
                return _GITHUB_OPENER.open(req, timeout=timeout)
            return urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            last = e
            print(f"    -> HTTP {e.code} {e.reason}", flush=True)
            if e.code in (401, 403, 404, 416):     # retrying won't help
                break
        except Exception as e:
            last = e
            print(f"    -> {type(e).__name__}: {e}", flush=True)
        time.sleep(2)
    raise last


def get_json(url):
    """Download and parse JSON (release feeds, APIs). If a site sends a web page instead
    (usually a bot check), try once more without a browser user agent, then give a clear error."""
    with http_open(url) as r:
        body = r.read()
    try:
        return json.loads(body)
    except ValueError:
        pass
    print("    (got a web page instead of data: retrying without a browser user agent)")
    with http_open(url, plain_ua=True) as r:
        body = r.read()
    try:
        return json.loads(body)
    except ValueError:
        title = re.search(rb"<title>(.*?)</title>", body, re.I | re.S)
        hint = f' ("{title.group(1).decode("utf-8", "replace").strip()}")' if title else ""
        raise RuntimeError(f"{urllib.parse.urlsplit(url).netloc} sent a web page{hint} instead of "
                           f"release data: the site may be blocking scripts or be down") from None


def head(url):
    """A HEAD request after redirects: (final URL, headers)."""
    with http_open(url, method="HEAD") as r:
        return r.geturl(), r.headers


def resolve(url):
    """Where a link ends up after its redirects, and that file's size (0 if not given): a HEAD
    request, so a "latest" link to a large image isn't downloaded."""
    url, headers = head(url)
    return url, int(headers.get("Content-Length") or 0)


def get_text(url):
    """Download a page as text (mirror folder listings, checksum files, download pages)."""
    with http_open(url) as r:
        return r.read().decode("utf-8", "replace")


from . import logs as _logs, common as _common  # noqa: E402,F401  (used inside functions; imported last)
