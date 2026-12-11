# Newest Release Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A "Newest" choice that follows a system's newest ready release automatically, in OS Tracker (command line, 0.5.0) and then ostracker-web (0.2.0).

**Architecture:** Nothing new is stored beyond the word `"newest"` in a system's `lines` list. `process.plan` fetches every supported release when Newest is on, picks the newest *ready* stable release (every followed edition on every followed CPU type the current release had), and drops the other stable releases it wasn't asked for. The web app reads the choice back from the plan's new fields.

**Tech Stack:** Python (OS Tracker: standard library only, Python 3.10+; web: FastAPI, Jinja, htmx, plain JS), `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-11-newest-release-design.md` (in the ostracker repo). Read it first.

## Global Constraints

- **The maintainer confirms every step that changes code or GitHub:** before Task 1 starts, before each commit and push, before each release tag, before replying to or closing issue #1. "Commit" steps below mean: show the diff summary, ask, then commit.
- Commits: short summary line, blank line, bullet points. Author `decimus476 <181378099+decimus476@users.noreply.github.com>` (already set in both clones). **No AI attribution or Co-Authored-By lines.**
- Text style everywhere (code messages, docs, commits): plain American English, no em dashes, no spaced en dashes.
- OS Tracker backend stays standard library only and must run on Python 3.10 (no 3.11+ syntax). Only 3.13 is available here; say so in each report.
- Source files keep `SPDX-License-Identifier: GPL-3.0-or-later`.
- Tests: OS Tracker `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests` (in `/work/ostracker`); web `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests` (in `/work/ostracker-web`; it imports `../ostracker/src`).
- Versions: OS Tracker **0.5.0**; ostracker-web **0.2.0** with `FROM ghcr.io/decimus476/ostracker:0.5.0`.
- Never delete, archive or move files because Newest moved on. Settings without `"newest"` behave exactly as before.

## Review Focus

1. **A source fails for a channel** (network error): `plan` has errors and no releases; Newest must pick nothing and download nothing, and must not count any release as passed over. Test in Task 1 (`test_newest_source_error_picks_nothing`).
2. **No release is ready yet** (first follow, followed edition only exists for another CPU type): Newest follows nothing and `explain` says why; it must not fall back to every release. Test in Task 1 (`test_newest_nothing_ready`).
3. **Newest's pick is also ticked** (`["newest", "14"]`, newest is 14): the release appears once in the plan, not twice. Test in Task 1 (`test_newest_and_ticked_same_release`).
4. **Old settings** (`lines: null`, a list without `"newest"`): identical plans to today. The existing `test_update.py` tests cover this; Task 1 adds `test_without_newest_unchanged` for a ticked list.
5. **The web page with Newest saved by the command line** (no look-up yet, `available` unknown): the row still shows the Newest box ticked and no tick box named "newest". Test in Task 4 (`test_newest_saved_elsewhere`).

---

## Part A: OS Tracker 0.5.0 (`/work/ostracker`)

### Task 1: Newest in `process.plan`

**Files:**
- Modify: `src/ostracker/process.py` (the `Plan` dataclass; `plan()`; new helpers after `plan()`)
- Test: `tests/test_update.py` (new class `Newest(Update)` reusing the stand-in mirror and `publish()`; add a `publish(..., editions=...)` keyword only if a test needs the DVD file, keeping existing calls unchanged)

**Interfaces:**
- Produces:
  - `process.NEWEST = "newest"` (the word stored in `follow[eid]["lines"]`; reachable as `T.NEWEST`).
  - `Plan.newest: str = ""`: the stable release Newest follows ("" = none, or Newest not on).
  - `Plan.newest_waiting: list`: `[(line, [missing])]`, newer stable releases passed over, newest first; each `missing` item is `"<edition id> (<cpu>)"`.
  - `missing_for(release, editions, cpus, boards, reference) -> list[str]`: what a release lacks; `[]` = ready. `reference` is `{edition: set(cpu)}` from the current release, or `None` (no current release: an edition counts as present with any followed CPU type).
  - `current_newest(manifest, lines) -> str`: the newest numbered line among `lines` that has current files in `manifest` (`manifest.channel_state(manifest, line)["files"]` non-empty), else "". Newest by `sources.version_key(line)`.

- [ ] **Step 1: Write the failing tests** in `class Newest(Update)` (settings `lines: ["newest"]`; entry's `eol` gets `"14": "2099-01-01"` so 13 and 14 are both supported):
  - `test_newest_follows_the_newest_ready_release`: publish 13.7.0 and 14.1.0; plan has exactly one stable release, line "14"; `p.newest == "14"`; `p.newest_waiting == []`.
  - `test_newest_waits_for_every_followed_edition`: follow editions netinst and dvd; 13 has both, 14 has netinst only; first update downloads 13; next plan: `p.newest == "13"`, `p.newest_waiting == [("14", ["dvd (x86-64)"])]`; then publish 14's DVD: `p.newest == "14"`.
  - `test_newest_waits_for_every_followed_cpu_the_current_release_had`: two CPU types (x86-64, arm64); 13 on disk has netinst for both; 14 netinst x86-64 only: stays on 13, missing `["netinst (arm64)"]`.
  - `test_newest_ignores_a_cpu_the_current_release_never_had`: 13 on disk has netinst x86-64 only (arm64 followed); 14 has netinst x86-64 only: `p.newest == "14"`.
  - `test_moving_on_keeps_the_old_release`: update on 13, then 14 appears and is ready; run the update; 13's current files are still in `13/` and not in `13/_archive`; manifest still has "13".
  - `test_newest_and_ticked_release`: `["newest", "13"]` with 14 ready: plan has 13 and 14.
  - `test_newest_and_ticked_same_release`: `["newest", "14"]`: line 14 appears once.
  - `test_newest_nothing_ready`: follow DVD only, no release has a DVD: `p.newest == ""`, no stable releases in the plan.
  - `test_newest_source_error_picks_nothing`: mirror index returns 404: `p.errors` non-empty, `p.newest == ""`, `p.newest_waiting == []`.
  - `test_newest_numbered_lines_on_other_channels`: fake fetcher (as in `test_board_editions_whatever_the_cpu_types`) returning stable 14 and 15 plus rolling lines "14" and "15" (channel "rolling"); channels stable and rolling; `["newest"]`: rolling keeps only line "15".
  - `test_without_newest_unchanged`: `lines: ["13"]` with 14 published: only 13 in the plan, `p.newest == ""`.

- [ ] **Step 2: Run them and see them fail**
  Run: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_update.Newest -v`
  Expected: errors (`NEWEST` / `Plan.newest` missing).

- [ ] **Step 3: Implement.** In `plan()`: `lines = follow.get("lines")`; `newest_on = lines is not None and NEWEST in lines`; fetch with `eol.line_filter` when `lines is None or newest_on`, otherwise as now with the ticked set. After the channel loop: if `newest_on` and no errors, pick from the stable releases newest first (`version_key(r.line)`): the reference is the current release's (`current_newest(manifest, stable lines)`) edition-to-CPU map taken from **that release's fetched assets**; the first with `missing_for(...) == []` is `p.newest`, newer ones go to `p.newest_waiting`. Then keep in `p.releases` (and `p.waiting`) only releases whose line is a channel name, or in the ticked lines, or equal to `p.newest`. `seen_lines` stays built from everything fetched, so end-of-life retiring is unchanged. Board editions count for any CPU (as `boards` already does).

- [ ] **Step 4: Run the new tests, then the whole suite**
  Run: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests`
  Expected: `OK` (1 skipped: the online test).

- [ ] **Step 5: Commit** (after the maintainer's yes) `process.py`, `tests/test_update.py`: "Newest: follow the newest ready release".

### Task 2: The command line (`follow`, `explain`, `list`)

**Files:**
- Modify: `src/ostracker/cli.py` (`cmd_follow`, `cmd_explain`, `cmd_list`, the `--line` help text)
- Test: `tests/test_update.py` (`Newest` class)

**Interfaces:**
- Consumes: `T.NEWEST`, `Plan.newest`, `Plan.newest_waiting` (Task 1).

- [ ] **Step 1: Write the failing tests:**
  - `test_follow_newest_command`: with the patched `_entries` as in `test_follow_command_releases`: `follow debian --line newest` on a new follow gives `lines == ["newest"]`; on `["13"]` it gives `["13", "newest"]`; `--drop-line newest` on `["13", "newest"]` gives `["13"]`; `--drop-line newest` on `["newest"]` with only stable followed prints the existing "no releases" message and changes nothing; `--line all` on `["newest", "13"]` gives `None`.
  - `test_follow_newest_needs_release_choices`: entry without `eol`: `follow debian --line newest` exits with a message containing "already follows its newest release"; settings unchanged.
  - `test_explain_says_what_newest_does`: 14 missing the DVD: `explain debian` output contains "Newest: 13" and "14: waiting for dvd (x86-64)".
  - `test_list_shows_newest`: `list` output for a system with `["newest"]` contains "newest".

- [ ] **Step 2: Run them and see them fail**
  Run: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_update.Newest -v`

- [ ] **Step 3: Implement.** `--line newest` is accepted only when `_choosable(e)`; added like any line (keeps order, no duplicates) without looking releases up first: a **new** follow with `--line newest` alone is `["newest"]`, not the supported releases plus newest. `_supported_lines` look-ups for `--drop-line` keep "newest" if it was there. `explain`: after the releases, `Newest: <line>` (or "Newest: nothing ready yet") and one `<line>: waiting for <missing, comma separated>` line per passed-over release. `list`: add `; newest` to the "(following: ...)" text when it's on.

- [ ] **Step 4: Run the whole suite.** Expected: `OK`.

- [ ] **Step 5: Commit** (after the maintainer's yes): "Newest on the command line".

### Task 3: Docs and the 0.5.0 release

**Files:**
- Modify: `src/ostracker/settings.py` (docstring: `"lines"` may hold `"newest"`), `README.md` (the `follow` row), `CHANGELOG.md` (under `## Unreleased`: Newest, how it waits, that it deletes nothing, and that a settings file using it needs 0.5.0 or newer), `docs/roadmap.md` (rename "### 0.5.0: web app (...)" so it no longer claims 0.5.0 and point to ostracker-web's roadmap; add "### 0.5.0: Newest" with the decision and a ticked item; "What gets downloaded": a line on Newest), `CLAUDE.md` (design notes: one bullet on Newest), and add the spec and this plan.

- [ ] **Step 1: Write the docs.** `test_releases.py` already checks `CHANGELOG.md` has notes under Unreleased.
- [ ] **Step 2: Run the whole suite and a real look-up** (downloads nothing):
  `XDG_CONFIG_HOME=/tmp/x/cfg XDG_CACHE_HOME=/tmp/x/cache python3 ostracker.py follow fedora --line newest` then `... explain fedora`. Expected: a "Newest: <version>" line. (Network: public servers only.)
- [ ] **Step 3: Commit** (after the maintainer's yes): "Newest: docs".
- [ ] **Step 4: Release, only after the maintainer's yes:** `packaging/release.sh 0.5.0` (sets the version, runs the tests, commits "Version 0.5.0", tags v0.5.0, prints the push command). Push `main` and the tag only after a second yes. Then wait for the Docker workflow to publish `ghcr.io/decimus476/ostracker:0.5.0` (check `https://api.github.com/repos/decimus476/ostracker/actions/runs`).

---

## Part B: ostracker-web 0.2.0 (`/work/ostracker-web`)

### Task 4: Newest on the Follow page

**Files:**
- Modify: `src/ostracker_web/releases.py` (`summary()`: add `"newest": p.newest` and `"newest_waiting": [[line, missing], ...]`), `src/ostracker_web/follow.py` (`Row`: `newest: bool = False`, `newest_text: str = ""`, `all_ticked: bool = False`; `rows()`; `_known_lines()` drops `"newest"`), `src/ostracker_web/templates/_follow_lines.html` (the Newest box first), `src/ostracker_web/catalogue.py` only if it reads `lines` names (check `_known_lines` users)
- Test: `tests/test_follow.py`

**Interfaces:**
- Consumes: `T.NEWEST`, `Plan.newest`, `Plan.newest_waiting` through `summary()`.
- Produces: `Row.newest` (ticked), `Row.newest_text` ("following 14", "following 13, 14 waiting for dvd (x86-64)", or "nothing ready yet"; "" before a check), `Row.all_ticked` (the row followed every release: `lines is None`), and the form field `line:<id>=newest`.

- [ ] **Step 1: Write the failing tests** (in `FollowTest`, using the test source the file already uses):
  - `test_newest_box`: Debian with tick boxes shows `name="line:debian" value="newest"` before the first release box; saving `line:debian=["newest"]` stores `["newest"]`; after the check the page shows it checked and "following 14".
  - `test_newest_and_releases`: saving `["newest", "13"]` stores both; the page shows both ticked.
  - `test_newest_saved_elsewhere`: settings written directly with `["newest"]`, no check yet: the page shows the Newest box checked and no `value="newest"` keep row or release box besides the Newest box.
  - `test_row_text_with_newest`: `lines_text` starts with "Newest" ("Newest (14), 13" after a check).
  - `test_all_ticked_row_is_marked`: a row with `lines: None` renders `data-newest-clears` on its release fieldset; a row with a list doesn't.

- [ ] **Step 2: Run them and see them fail**
  Run: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_follow -v`

- [ ] **Step 3: Implement** as in the Interfaces block. `save()` needs no change (it already stores every `line:<id>` value); keep its "Tick at least one release" check counting Newest as a release.

- [ ] **Step 4: Run the whole suite.** Expected: `OK`.

- [ ] **Step 5: Commit** (after the maintainer's yes): "Follow page: Newest".

### Task 5: Ticking Newest on an "every release" row

**Files:**
- Modify: `src/ostracker_web/static/js/app.js` (in the Follow form's setup), `src/ostracker_web/templates/_follow_lines.html` (`data-newest-clears` when `r.all_ticked`, `data-newest` on the Newest box)

- [ ] **Step 1: Implement:** on `change` of a `[data-newest]` box that becomes checked inside a `[data-newest-clears]` fieldset, untick that fieldset's other boxes and remove the `data-newest-clears` attribute (so it happens once). Dispatch the same change handling the form already uses, so the row is marked as changed and Undo works. No inline scripts (the Content-Security-Policy forbids them).
- [ ] **Step 2: Check it in a real browser** with headless Chromium against a local run (`OSTRACKER_WEB_PASSWORD=test ... python -m ostracker_web`, throwaway folders, as in CLAUDE.md): tick Newest on a `lines: null` row; the release boxes untick; tick one back, untick Newest: the box stays as left; Save stores `["13"]`. Report what was checked.
- [ ] **Step 3: Run the whole suite.** Expected: `OK`.
- [ ] **Step 4: Commit** (after the maintainer's yes): "Follow page: Newest unticks an every-release row once".

### Task 6: Image, docs and the 0.2.0 release

**Files:**
- Modify: `docker/Dockerfile` (`FROM ghcr.io/decimus476/ostracker:0.5.0`), `CHANGELOG.md` (Unreleased: Newest; built on OS Tracker 0.5.0), `README.md` (Follow page bullet: Newest), `docs/roadmap.md` (remove "OS Tracker has no ... 'newest line only'"; add the item, ticked), `CLAUDE.md` (Layout row for `follow.py`: Newest).

- [ ] **Step 1: Write the changes** (only after `ostracker:0.5.0` is published, Task 3 Step 4).
- [ ] **Step 2: Run the whole suite.** Expected: `OK`.
- [ ] **Step 3: Commit and push** (after the maintainer's yes): "Image: build on OS Tracker 0.5.0" and the docs. CI builds `:dev`.
- [ ] **Step 4: Release, only after the maintainer's yes:** set `__version__ = "0.2.0"`, `python3 scripts/changelog.py release 0.2.0`, commit "Version 0.2.0", tag `v0.2.0`. The maintainer pushes the tag unless they ask otherwise. Then update `unraid-templates/templates/ostracker-web.xml` `<Changes>` and `<Date>` (ask before committing).

### Task 7: Issue #1

- [ ] **Step 1:** Draft a short reply on issue #1 (what Newest does, that it waits for every followed edition and CPU type, that nothing is deleted, the versions). Show it to the maintainer. Post and close only after a yes (needs `gh auth login` by the maintainer, or the maintainer posts it).
