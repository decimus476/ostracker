# CLAUDE.md: notes for working on OS Tracker

OS Tracker downloads operating system images (Linux, BSD; later macOS, Windows, open source mobile
systems) from their official sources, checks their checksums and signatures, and keeps an archive
of old versions. It collects files; it doesn't install, write USB sticks, create VMs or flash
phones. See `README.md` for the user-facing description.

**Plan:** `docs/roadmap.md` holds every agreed decision (scope, list rules, channels, folders,
checks, Windows / macOS / Mobile, Docker, the app's design) and the work per version. Read it before
starting work, tick items off there as they land, and update it when a decision changes.

**Status:** 0.1.0 (Linux and BSD on the command line) is being built. So far the repository holds
the plan and the general-purpose code copied from Emu Tracker; there is no list, fetcher or
command line yet.

## Relation to Emu Tracker

OS Tracker started from a copy of Emu Tracker 1.9.1's general-purpose code (`decimus476/emutracker`,
on this machine at `/work/emutracker`). **Never change Emu Tracker from here.** Read it for ideas and
for code to copy; `docs/copied-from-emutracker.md` records each copied file and what changed. When
you copy more, add it there; when a copied file gets a fix Emu Tracker would want, say so to the
maintainer (a fix there is a separate job in that repository).

## Layout

| Path | What it is |
|---|---|
| `src/ostracker/__init__.py` | `__version__`, the one place the version is set. |
| `src/ostracker/tracker.py` | **The index** of the backend: every name the modules define, reachable as `T.<name>` and always live (reading `T.x` reads the owning module's `x`; setting it, or `mock.patch.object(T, "x")`, sets it there). Owners are found automatically when it loads; two modules defining the same name is an error. Standard library modules are not reachable through it: patch them on the module that uses them (`sys.modules["ostracker.download"].time`). Its docstring lists the modules. |
| `src/ostracker/<module>.py` | The backend, one area each: `common` (`write_safely`, shared values), `logs`, `model` (`Asset`, `Release`), `net`, `programs` (`child_env`, `find_program`), `appdata` (settings and cache folders, `settings.json` values), `tokens`, `lock`, `files` (archiving, checksum lists, keep count), `download` (`download_part`, progress bars), `manifest`, `delete`. They refer to each other as `_module.name`, imported at the end of each file (no half-loaded modules in import cycles). A new module goes in `tracker.MODULES`. |
| `tests/` | `unittest`, offline, in temporary folders. `_isolate.py` is imported first by every test module (throwaway settings folders); keep that in new test files. |
| `definitions/` | The list (`os.json`, to come) and signing keys (`keys/<entry>.asc`). |
| `docs/` | `roadmap.md`, `copied-from-emutracker.md`. |

## Running and testing

- Tests: `python3 -m unittest discover -s tests` (a second or two, offline). Run them before
  reporting a change, and add a test with a fix where one fits.
- Python 3.10 is the oldest supported version. Check syntax with
  `python3 -c "import ast,glob; [ast.parse(open(f).read(), f, feature_version=(3, 10)) for f in glob.glob('src/ostracker/*.py')]"`,
  and where podman is available run the tests on 3.10:
  `podman run --rm -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/src:ro,Z" -w /src docker.io/library/python:3.10-slim python -m unittest discover -s tests`
- A development run must use throwaway folders, so the real settings aren't touched:
  `XDG_CONFIG_HOME=/tmp/x/cfg XDG_CACHE_HOME=/tmp/x/cache python3 ...`

## Conventions

- **The backend is standard library only.** Other programs (`sqv`, `gpg`, `signify`) are optional
  and started with `env=_programs.child_env()`.
- Save files in the download folders with `write_safely` (temporary file, then swapped in), never a
  plain `write_text`.
- Work that changes the download folders runs inside `with T.COLLECTION_LOCK.hold(root):`, so the
  app, the command line and Docker never work on them at once. Read-only work doesn't take it.
- Nothing is deleted without a keep count chosen: `prune_archive(arch, keep=None)` keeps everything.
- Official sources only; no logos anywhere (names only).
- Source files carry `SPDX-License-Identifier: GPL-3.0-or-later`; the license is GPL-3.0-or-later.
- **Text style:** plain, friendly **American** English ("color", "license", "favor"), in the
  program, docs and commits. No em dashes, and no spaced en dashes used as dashes: use a colon, a
  comma, brackets or a new sentence. (Copied code may still have " - " in old comments; fix them
  when editing nearby.)
- Names: the command, package, settings folders and image are `ostracker`; the display name is
  "OS Tracker".

## Working with the maintainer

- **Ask before committing or pushing.** Make the change, test it, report, then ask.
- Commit messages: a short summary line, a blank line, then bullet points of what changed and why.
  No AI attribution or Co-Authored-By lines.
- Commits use the maintainer's GitHub noreply address. In a fresh clone, set it before the first
  commit and don't use any other email:
  `git config user.name decimus476 && git config user.email "181378099+decimus476@users.noreply.github.com"`
- The maintainer creates the GitHub repository (`decimus476/ostracker`) and pushes.
- Explain things plainly; the maintainer isn't a Python specialist. Test before reporting, say what
  was and wasn't tested, and give exact commands to run.
- The maintainer works inside a container and wants no access to the LAN or the host: never try to
  get around the container's limits.
