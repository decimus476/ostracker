# Design: follow the newest release ("Newest")

Asked for in issue #1 ("Option to follow only the newest release line"); designed with
the maintainer on December 11, 2026. Covers OS Tracker (`decimus476/ostracker`) and the web app
(`decimus476/ostracker-web`).

## Why

A system with end-of-life dates (Ubuntu, Debian, Fedora...) follows the releases you ticked, or
with `--line all` every supported release. Neither covers "always the newest release, and only
that": a new release isn't followed until it's ticked by hand. Issue #1 describes working around
this with a script that moves the ticks before each update. Newest does it instead.

## What it does

- **Newest** is a choice beside a system's release tick boxes: on the command line
  `ostracker follow fedora --line newest`, on the web app's Follow page a **Newest** tick box
  before the release boxes.
- With Newest on, each update follows the newest supported release that offers **every followed
  edition** (see "Ready", below). When Fedora 44 comes out with all your editions, the next update
  follows 44 instead of 43.
- **It doesn't switch early:** a newer release that is missing a followed edition is passed over,
  and Newest stays on the release before, until a later check finds the newer one complete.
- **It never deletes anything.** When Newest moves on, the release it leaves is simply no longer
  followed: its files stay where they are, as for a release you untick today. When that release
  reaches its end of life, the existing rules apply (it moves to its `_archive`; `keep_ended`,
  on by default, keeps its last files). Removing it is up to the user (`trim`, `delete`, the web
  app's Files page).
- **Keep counts are unchanged.** They still work inside each release (how many older 44.x versions
  44 keeps), and apply to whichever release Newest follows, as to any other.
- **Ticked releases are unchanged.** Newest can be combined with ticked releases (Newest plus
  24.04): a ticked release is kept up to date and stays until the user trims or deletes it,
  exactly as today. Newest doesn't tick, untick or otherwise change those boxes.

### Ready: when a release counts as offering the followed editions

A release is ready when it has a file for **every followed edition on every followed CPU type**
(decided by the maintainer: wait, don't switch early). One exception, so Newest can't wait forever
for an image a project never builds: a CPU type only counts for an edition if the release Newest
follows now has that edition for that CPU type. Nothing is stored for this: "the release Newest
follows now" is the newest stable release that has current files on disk (its manifest record). (A board edition counts for any CPU type, as
`process.plan` already treats board editions.) When Newest follows nothing yet, the newest
release with every followed edition on at least one followed CPU type is taken.

## Goals

- One setting that always tracks a system's newest release, with no ticking by hand.
- The same choice and the same behavior on the command line and in the web app (both read and
  write the shared `settings.json`).

## Non-goals

- Keep counts limiting how many old **releases** are kept (decided: the user trims or deletes).
- "Newest LTS" or any other kind of newest (Ubuntu's Newest follows 26.10, then 27.04...).
- Newest for the testing or rolling channels: those already follow their one line.
- Newest for systems without end-of-life dates: they already follow their newest release, and have
  no release tick boxes.

## Anti-goals (a failure even if it works)

- Deleting or archiving files because Newest moved on.
- Switching to a release that lacks a followed edition.
- Changing what an existing settings file follows: a file without Newest behaves exactly as before.

## Approaches considered

1. **Decided at each check, nothing stored (chosen).** Settings say "newest"; each check looks up
   the supported releases (as following every release does now) and picks the newest ready one.
   Nothing to keep in step between the command line and the web app; a few more web requests per
   check than following one release.
2. **Remember the current newest release in settings** (`"newest": "26.10"`) and only look for a
   newer ready one. Slightly fewer requests, but a stored value that can go stale or disagree with
   the disk, and code to keep it right when releases are ticked by hand. Rejected for that.

## How it fits the code

### Settings

`follow[eid]["lines"]` may hold the word `"newest"` beside release names:
`["newest"]` = Newest only, `["newest", "24.04"]` = Newest plus 24.04. `null` still means every
supported release. No other new keys. (No real release is called "newest".) Document it in the
`settings.py` docstring.

### OS Tracker

- **`process.plan`:** when `lines` holds `"newest"`, the fetchers are asked for every supported
  line (`eol.line_filter`, as for `lines: null`). From the stable releases found, Newest's release
  is the newest ready one (newest by the line's version number, `sources.version_key`). The plan
  keeps that release, the ticked ones, and channel lines (testing, rolling) as now; it drops the
  other stable releases before anything is downloaded.
- **Numbered lines on other channels** (builder check; FreeBSD's rolling snapshots are numbered
  "15", "14"): today a ticked release filters those too (ticking 15 follows the 15 snapshots).
  Newest keeps that: the followed lines are the ticked ones plus the release Newest picked, and
  that set filters numbered lines on every channel, as the ticked ones alone do now. So FreeBSD
  with Newest on 15 also follows the 15 snapshots if the rolling channel is followed, and doesn't
  start following every snapshot line. (Our call.)
- **The plan says what Newest chose:** new `Plan` fields: the release Newest follows (or none),
  and the newer releases passed over with the followed editions they lack. `explain` and the web
  app show them.
- **End of life:** unchanged. A release that is no longer listed and past its end of life is
  retired as now. Releases fetched but dropped by Newest still count as seen, so a supported
  release is never retired early.
- **`follow`:** `--line newest` adds Newest; `--drop-line newest` removes it; `--line all` still
  means every supported release (and so replaces Newest). Newest only for systems whose releases
  are chosen one by one (`cli._choosable`); for the others it stops with a message saying they
  already follow their newest release. Dropping Newest when it's the last choice and only the
  stable channel is followed stops, as dropping the last release does now.
- **`explain`:** says which release Newest follows, and for each passed-over release which followed
  editions it lacks ("27.04: waiting for desktop").
- **`list`:** shows Newest among what's followed.
- **README:** the `follow` row; **CHANGELOG:** a line under "Unreleased"; **roadmap:** the
  decision; **tests:** the stand-in mirror in `test_update.py` / `test_sources.py` style:
  switching when ready, not switching while an edition is missing, Newest plus a ticked release,
  nothing deleted or archived when Newest moves on, settings without Newest unchanged.

### Web app

- **Follow page:** a **Newest** tick box first in the Releases cell, sent as `line:<id>=newest`
  (so `follow.save()` stores it with the rest). Beside it, the release it follows now, from the
  last check ("following 44"; "44, waiting for 45: no server image" when one is passed over).
- **Rows that follow every release** (`lines: null`) show every box ticked, and saving writes
  them back as a list. Ticking Newest there would pin every current release beside it. So on
  such a row, ticking Newest unticks the release boxes the row ticked only because it followed
  every release; boxes the user ticks after that are kept. It happens once, when Newest is ticked:
  unticking Newest doesn't tick them again, and nothing changes until Save (Undo still works).
  Rows where the user picked releases keep their boxes as they are. (Our call, builder check.)
- `_known_lines` must not list `"newest"` as a release (no keep menu row for it, no tick box named
  "newest").
- The row's text (`lines_text`): "Newest (44)" first, then ticked releases.
- **Checks (`releases.py`):** `summary()` carries what Newest chose and passed over. A check with
  Newest already looks up every supported release, so it can store `available` as a `lines: null`
  check does, and the page can list every release box without a separate look-up.
- **Catalogue:** no change needed beyond showing what is followed; the check's result already
  holds only the releases followed.
- Docker image: `FROM ghcr.io/decimus476/ostracker:<the release with Newest>`. CHANGELOG line;
  roadmap: remove the note that OS Tracker has no "newest line only".

### Older versions reading the same settings.json

An older OS Tracker reads `"newest"` as a release name that never appears, so it follows only
the ticked releases. That only happens when two copies of different versions share one
`settings.json` (the web image includes its own matching command line). Accepted: the CHANGELOG
says a settings file with Newest needs this version or newer. (Our call, builder check.)

## Order of work

1. OS Tracker: the feature, tests, docs; a release (needs the maintainer's yes to commit, tag and
   push).
2. The web app on that release: the feature, tests, docs; a release.
3. Reply on issue #1 and close it (with the maintainer's yes).

## Left to the builder

- Names of the new `Plan` fields and how they're carried in the web app's `summary()`.
- Exact wording of messages and labels, within the projects' text style (plain American English,
  no em dashes).
- How the tests build their stand-in releases.

## Versions (decided by the maintainer)

- OS Tracker **0.5.0**. Its roadmap section "0.5.0: web app" is renamed so it no longer claims
  that number, and points at ostracker-web's own roadmap for the web app's work.
- ostracker-web **0.2.0**, its image `FROM ghcr.io/decimus476/ostracker:0.5.0`.

## Confirmations

Nothing is built, committed or pushed without the maintainer's yes at each step: before writing
code, before each commit and push, before each release tag, and before replying to or closing
issue #1.
