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
| `model.py` | `model.py` | `Asset` has `edition`, `cpu`, `kind` instead of `os` and `extra`. |
| `net.py` | `net.py` | Names; only SourceForge needs the plain user agent; the pj64-emu.com referer removed. |
| `programs.py` | `unpack.py` (`child_env`) | New module: `child_env` plus `find_program`. Unpacking and 7-Zip not copied. |
| `appdata.py` | `appdata.py` | Names; the pre-1.7.0 folder migration removed; `gui.json` lookups became `settings.json` (`settings_value`, `settings_folder`). |
| `tokens.py` | `tokens.py` | Names, `OSTRACKER_GITHUB_TOKEN`; asking for a token at the keyboard (`ask_for_github_token`) not copied: it depended on `selection.py`. |
| `lock.py` | `lock.py` | `.ostracker.lock` and messages. |
| `files.py` | `files.py` | No unpacking space; the keep count is passed in (`None` = keep all) instead of a global setting; `trim_archives` and `show_usage` not copied (they need the folder layout). |
| `download.py` | `download.py` | Archive tests (`test_archive`, 7-Zip, py7zr) removed; the progress example and messages. |
| `manifest.py` | `manifest.py` | Channels are stable / testing / rolling; old manifest formats and Emu Tracker's OS folder layouts removed. |
| `delete.py` | `delete.py` | The new channels; unpacked folders removed. |
| `tracker.py` | `tracker.py` | Same idea (a live index of every module's names), but the list of owners is built automatically when it loads, and the standard library isn't reachable through it. |

## Tests (`tests/`)

| OS Tracker | From Emu Tracker 1.9.1 |
|---|---|
| `_isolate.py` | `_isolate.py` |
| `test_download.py` | `test_download.py` (assets built the new way; `time.sleep` patched on the download module) |
| `test_data_location.py` | `test_data_location.py` (`settings.json` instead of `gui.json`; the 1.7.0 rename tests dropped) |
| `test_files.py` | parts of `test_files.py`: write_safely, manifests, the GitHub token, the lock, deleting files (Debian-shaped folders). New: the index, the keep count. |

## Not copied yet

- **To be written new for OS Tracker in 0.1.0:** the list (`lists.py`), folders, sorting files
  (`classify.py`), fetchers (`sources.py`), `process.py`, `verify.py`, `health.py`, the command
  line, `scripts/list_health.py`, `scripts/format_list.py`. Emu Tracker's versions are built
  around emulators; the ideas carry over, the code mostly doesn't.
- **Copied at 0.3.0:** the desktop app (`app/`), packaging, the release script and the CI
  workflow, from whatever Emu Tracker's version is then.
