#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""List health: check every entry in the list without downloading any images.

    python3 scripts/list_health.py                 report to the terminal
    python3 scripts/list_health.py --only debian freebsd
    python3 scripts/list_health.py --issue         also update the "List health" issue on GitHub
                                                   (needs GITHUB_TOKEN and GITHUB_REPOSITORY)

Run weekly by .github/workflows/list-health.yml. Each entry is looked at as if every channel,
edition and CPU type were followed (as `explain` does): its checksum files and signatures are
fetched and checked, its images aren't. What it reports (see docs/roadmap.md):

  Broken      a source fails; a channel finds no release; the main edition has no image; a
              signature doesn't check out (a changed key?); an image isn't in its checksum file
  For review  QUIET (no release in 1 year); EOL (every stable release line has ended); broken
              3 weeks in a row (a candidate for retiring)

The issue is opened (or reopened) while anything is broken and closed when nothing is; the
review list is shown either way. How many weeks each entry has been broken is kept in the
issue itself, in a hidden comment, so nothing else needs storing.
"""
import argparse
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from email.utils import parsedate_to_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from ostracker import tracker as T  # noqa: E402

ISSUE_TITLE = "List health"
ISSUE_LABEL = "list-health"
STATE_RE = re.compile(r"<!-- list-health-state: (\{.*?\}) -->", re.S)
RETIRE_AFTER = 3             # weeks broken in a row before an entry is suggested for retiring
QUIET_DAYS = 365             # the list rules: no release or snapshot in 1 year


class Result:
    def __init__(self, eid, entry):
        self.eid, self.name = eid, entry["name"]
        self.versions = []          # "stable 13: 13.8.0"
        self.broken, self.review, self.notes = [], [], []


def settings_for(eid, entry):
    """Settings that follow every channel, edition and CPU type of one entry."""
    cpus = [c for c in T.CPU_TYPES if c in entry.get("cpu", {})] or ["x86-64"]
    return dict(T.DEFAULTS, cpu=cpus, keep={}, frequency={},
                follow={eid: {"channels": list(entry["channels"]), "lines": None,
                              "editions": [ed["id"] for ed in entry["editions"]]}})


def release_date(release):
    """A release's date (a date), from the source, else from its first image's Last-Modified."""
    if release.date:
        try:
            return date.fromisoformat(release.date[:10])
        except ValueError:
            pass
    for a in release.assets[:1]:
        try:
            _, headers = T.head(a.url)
            if headers.get("Last-Modified"):
                return parsedate_to_datetime(headers["Last-Modified"]).date()
        except Exception:
            pass
    return None


def check_release(p, release, wanted, res, cache, tmp):
    """Checksum files and signatures of one release."""
    for a in wanted:
        if not a.checksums:
            continue
        try:
            sums, status, _, _ = T._checked_sums(p, a.checksums, T.sums_signature(a), cache, tmp)
        except T.BadSignature as e:
            msg = f"the signature of `{a.checksums.rsplit('/', 1)[-1]}` doesn't check out (a changed key?): {e}"
            if msg not in res.broken:
                res.broken.append(msg)
            continue
        except Exception as e:
            msg = f"can't read `{a.checksums}`: {e}"
            if msg not in res.broken:
                res.broken.append(msg)
            continue
        if str(status).startswith("not checked") and status not in res.notes:
            res.notes.append(status)
        if not (a.digest or sums.get(a.published or a.name) or T._in_a_folder(a, sums) or T._per_file_hash(a, sums)):
            res.broken.append(f"`{a.name}` isn't in its checksum file `{a.checksums.rsplit('/', 1)[-1]}`")


def check(item, today=None):
    """Check one entry: a Result."""
    eid, entry = item
    today = today or date.today()
    res = Result(eid, entry)
    main = T.main_edition(entry)
    newest = None
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        p = T.plan(eid, entry, settings_for(eid, entry), tmp / "collection", today)
        for channel, msg in p.errors:
            res.broken.append(f"{channel}: the source fails: {msg}")
        found = {}
        for r, wanted in p.releases + [(r, r.assets) for r, _ in p.waiting]:
            found.setdefault(r.channel, []).append(r)
            res.versions.append(f"{r.channel}" + (f" {r.line}" if r.line != r.channel else "") + f": {r.version}")
            check_release(p, r, wanted, res, {}, tmp)
            d = release_date(r)
            if d and (newest is None or d > newest):
                newest = d
        failed = {ch for ch, _ in p.errors}
        for channel in entry["channels"]:
            if channel in failed:
                continue
            rels = found.get(channel, [])
            if not rels:
                if channel == "testing":
                    continue                            # between test seasons: nothing is normal
                if channel == "stable" and entry.get("eol") and _all_ended(entry, today):
                    res.review.append("EOL: every stable release line has reached its end of life")
                else:
                    res.broken.append(f"{channel}: no release found")
            elif channel != "testing" and not any(a.edition == main for r in rels for a in r.assets):
                ed = next(e for e in entry["editions"] if e["id"] == main)
                res.broken.append(f"{channel}: no image of the main edition ({ed['name']}) was found")
    if newest and (today - newest).days > QUIET_DAYS:
        res.review.append(f"QUIET: nothing new for {(today - newest).days // 30} months (newest {newest})")
    return res


def _all_ended(entry, today):
    """True if the entry's release lines are known and every one has ended."""
    own = entry["eol"]
    names = list(own) if isinstance(own, dict) else [str(r.get("name")) for r in T.product_releases(own) or []]
    states = [T.supported(entry, n, "", today.isoformat()) for n in names]
    return bool(states) and all(s is False for s in states)


def report(results, weeks, total):
    """The issue / terminal text."""
    broken = [r for r in results if r.broken]
    review = [r for r in results if r.review or weeks.get(r.eid, 0) >= RETIRE_AFTER]
    lines = [f"Checked {total} entries: **{len(broken)} broken**, {len(review)} for review.", ""]
    if broken:
        lines += ["## Broken", ""]
        for r in sorted(broken, key=lambda r: r.name.lower()):
            streak = weeks.get(r.eid, 1)
            lines.append(f"- **{r.name}** (`{r.eid}`)" + (f": broken {streak} weeks in a row" if streak > 1 else ""))
            lines += [f"  - {p}" for p in r.broken]
        lines.append("")
    if review:
        lines += ["## For review", ""]
        for r in sorted(review, key=lambda r: r.name.lower()):
            items = list(r.review)
            if weeks.get(r.eid, 0) >= RETIRE_AFTER:
                items.append(f"broken {weeks[r.eid]} weeks in a row: retire it? (see the list rules)")
            lines.append(f"- **{r.name}** (`{r.eid}`): " + "; ".join(items))
        lines.append("")
    notes = sorted({n for r in results for n in r.notes})
    if notes:
        lines += ["## Not checked here", ""] + [f"- {n}" for n in notes] + [""]
    if not broken and not review:
        lines += ["Everything passes.", ""]
    lines.append("_Made by scripts/list_health.py (weekly, .github/workflows/list-health.yml). "
                 "The rules are in docs/roadmap.md._")
    return "\n".join(lines)


# ---------------------------------------------------------------------------- GitHub issue
def api(method, path, body=None):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                 "Accept": "application/vnd.github+json", "User-Agent": "ostracker-list-health"})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read()
    return json.loads(text) if text else None


def find_issue():
    """The "List health" issue made by an earlier run, or None."""
    for issue in api("GET", f"/issues?state=all&labels={ISSUE_LABEL}&per_page=20") or []:
        if issue.get("title") == ISSUE_TITLE and "pull_request" not in issue:
            return issue
    return None


def previous_weeks(issue):
    """{entry id: weeks broken in a row} as of the last run."""
    m = STATE_RE.search((issue or {}).get("body") or "")
    try:
        return {k: int(v) for k, v in json.loads(m.group(1)).get("weeks", {}).items()} if m else {}
    except (ValueError, AttributeError):
        return {}


def update_issue(issue, body, any_broken):
    if issue is None:
        if not any_broken:
            return "nothing broken, no issue needed"
        with contextlib.suppress(urllib.error.HTTPError):       # 422: the label exists already
            api("POST", "/labels", {"name": ISSUE_LABEL, "color": "d93f0b",
                                    "description": "The weekly check of the list"})
        new = api("POST", "/issues", {"title": ISSUE_TITLE, "body": body, "labels": [ISSUE_LABEL]})
        return f"opened issue #{new['number']}"
    state = "open" if any_broken else "closed"
    api("PATCH", f"/issues/{issue['number']}", {"body": body, "state": state})
    return f"{'updated' if state == issue['state'] else ('reopened' if any_broken else 'closed')} issue #{issue['number']}"


def main():
    ap = argparse.ArgumentParser(description="Check every entry in the list (downloads no images).")
    ap.add_argument("--only", nargs="+", metavar="ID", help="check only these entries")
    ap.add_argument("--issue", action="store_true", help='update the "List health" issue on GitHub')
    ap.add_argument("--jobs", type=int, default=6, help="entries checked at once (default 6)")
    args = ap.parse_args()

    T.GITHUB["token"] = os.environ.get("GITHUB_TOKEN", "")
    entries, problems = T.load()
    if problems:
        sys.exit("The list doesn't load:\n" + "\n".join(problems))
    unknown = [i for i in args.only or [] if i not in entries]
    if unknown:
        sys.exit(f"Not in the list: {', '.join(unknown)}")
    todo = [(eid, e) for eid, e in entries.items() if not args.only or eid in args.only]
    with contextlib.redirect_stdout(io.StringIO()), ThreadPoolExecutor(args.jobs) as ex:
        results = list(ex.map(check, todo))

    issue = find_issue() if args.issue else None
    before = previous_weeks(issue)
    weeks = {r.eid: before.get(r.eid, 0) + 1 for r in results if r.broken}
    body = report(results, weeks, len(todo))
    print(body)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("# List health\n\n" + body + "\n")
    if args.issue:
        body += f"\n<!-- list-health-state: {json.dumps({'weeks': weeks})} -->\n"
        print("\n" + update_issue(issue, body, any(r.broken for r in results)))


if __name__ == "__main__":
    main()
