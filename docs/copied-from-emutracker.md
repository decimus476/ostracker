# Code copied from Emu Tracker

OS Tracker started from a copy of Emu Tracker's general-purpose code (version 1.9.1, commit
`18b0dc2` in `decimus476/emutracker`). The two projects don't share code: a fix made in one is
ported to the other by hand. This list says where each copied file came from, so that's easy.

When a file here changes in a way Emu Tracker would want too (or the other way round), make the
same change there or open an issue in that repository.

## Backend (`src/ostracker/`)

| OS Tracker | From Emu Tracker 1.9.1 | What changed |
|---|---|---|
| `common.py` | `common.py` | Names and user agent; `ALL_OSES` removed. |
| `logs.py` | `logs.py` | `ostracker.log`; the rename of pre-1.7.0 log names removed. |
| `model.py` | `model.py` | `Asset` has `edition`, `cpu`, `kind`, `checksums`, `signature`, `signs`, `folder` instead of `os` and `extra`; `Release` has `line` and `channel`. |
| `net.py` | `net.py` | Names; only SourceForge needs the plain user agent; the pj64-emu.com referer removed; each request is logged and printed only with `--verbose` (`VERBOSE`). |
| `programs.py` | `unpack.py` (`child_env`) | New module: `child_env` plus `find_program`. Unpacking and 7-Zip not copied. |
| `appdata.py` | `appdata.py` | Names; the pre-1.7.0 folder migration removed; `gui.json` lookups became `settings.json` (`settings_value`, `settings_folder`). |
| `tokens.py` | `tokens.py` | Names, `OSTRACKER_GITHUB_TOKEN`; asking for a token at the keyboard (`ask_for_github_token`) not copied: it depended on `selection.py`. |
| `lock.py` | `lock.py` | `.ostracker.lock` and messages. |
| `files.py` | `files.py` | No unpacking space; archiving goes into `_archive/<version>/` folders (`archive_file`, `archived_versions`) instead of `_archive/<version>__<file>`, so `prune_archive` keeps whole versions (and doesn't print: callers report what it removed); the keep count is passed in (`None` = keep all); `trim_archives` and `show_usage` not copied (`collection.py` does trimming). |
| `download.py` | `download.py` | Archive tests (`test_archive`, 7-Zip, py7zr) removed; the progress example and messages. |
| `manifest.py` | `manifest.py` | Keyed by release line (`"13"`, `"rolling"`) instead of channel; old manifest formats and Emu Tracker's OS folder layouts removed. |
| `delete.py` | `delete.py` | Lists files by release line and walks the `_archive/<version>/` folders; deleting a line's last current file also removes its checksum files and its manifest record; unpacked folders removed. |
| `tracker.py` | `tracker.py` | Same idea (a live index of every module's names), but the list of owners is built automatically when it loads, and the standard library isn't reachable through it. |

## Tests (`tests/`)

| OS Tracker | From Emu Tracker 1.9.1 |
|---|---|
| `_isolate.py` | `_isolate.py` |
| `test_download.py` | `test_download.py` (assets built the new way; `time.sleep` patched on the download module) |
| `test_data_location.py` | `test_data_location.py` (`settings.json` instead of `gui.json`; the 1.7.0 rename tests dropped) |
| `test_files.py` | parts of `test_files.py`: write_safely, manifests, the GitHub token, the lock, deleting files (Debian-shaped folders, version folders). New: the index, the keep count. |

## Not copied yet

- **Written new for OS Tracker** (Emu Tracker's versions are built around emulators; the ideas
  carried over, the code didn't): `lists.py`, `keys.py`, `sorting.py`, `sources.py`, `eol.py`,
  `checks.py`, `settings.py`, `folders.py`, `process.py`, `collection.py`, `cli.py`, and the tests
  `test_update.py`, `test_lists.py`, `test_signatures.py`.
- **Written new, after Emu Tracker's:** `scripts/format_list.py` (OS Tracker's list is nested
  deeper: editions and channels are opened up).
- **Written after Emu Tracker's:** `scripts/list_health.py` (the issue handling and the report are
  Emu Tracker's; the checks are new: they go through `process.plan` and check signatures) and
  `.github/workflows/list-health.yml`.
- **Copied from Emu Tracker 1.11.0 for 0.1.0:** `packaging/release.sh`, `packaging/version.sh`,
  `packaging/changelog.py` and its tests (`tests/test_releases.py`), and the release step of
  its build workflow (`.github/workflows/release.yml`: notes only, no packages yet).
- **After Emu Tracker 1.11.0's Docker image for 0.2.0:** `packaging/docker/` (Dockerfile,
  entrypoint, compose file, README; the entrypoint differs: no interactive setup run, commands
  are passed on) and the Docker job of its build workflow (`.github/workflows/docker.yml`).
- **For a desktop app, if one comes later:** Emu Tracker's `app/`, packaging and CI build
  workflow, from whatever its version is then. (The web app, 0.3.0, is a separate repository,
  `ostracker-web`, starting from emutracker-web.)
