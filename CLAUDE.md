# CLAUDE.md: notes for working on OS Tracker

OS Tracker downloads operating system images (Linux, BSD; later macOS, Windows, open source mobile
systems) from their official sources, checks their checksums and signatures, and keeps an archive
of old versions. It collects files; it doesn't install, write USB sticks, create VMs or flash
phones. See `README.md` for the user-facing description.

**Plan:** `docs/roadmap.md` holds every agreed decision (scope, list rules, channels, folders,
checks, Windows / macOS / Mobile, Docker, the app's design) and the work per version. Read it before
starting work, tick items off there as they land, and update it when a decision changes.

**Status:** 0.1.0 (Linux and BSD on the command line) is being built. The command line, the
fetchers, checksum and signature checks and the update itself work; the list holds 42 entries,
each checked against its real server. `docs/list-survey.md` says how the rest of the approved list
publishes its images; the roadmap's 0.1 section says what's left.

## Relation to Emu Tracker

OS Tracker started from a copy of Emu Tracker 1.9.1's general-purpose code (`decimus476/emutracker`,
on this machine at `/work/github/emutracker`). **Never change Emu Tracker from here.** Read it for ideas and
for code to copy; `docs/copied-from-emutracker.md` records each copied file and what changed. When
you copy more, add it there; when a copied file gets a fix Emu Tracker would want, say so to the
maintainer (a fix there is a separate job in that repository).

## Layout

| Path | What it is |
|---|---|
| `ostracker.py` | Launch file: puts `src/` on the path and starts `ostracker.cli.main`. |
| `packaging/docker/` | The Docker image (command line only): `Dockerfile` (python slim + sqv, gpg, signify-openbsd, openssl), `entrypoint.sh` (drops to `PUID`:`PGID` with setpriv, sets the main folder to `/data`, no command = `update --no-progress`, which stops with exit 2 and a hint while nothing is followed; any other arguments are an ostracker command), `compose.yaml`, `README.md`. `.github/workflows/docker.yml` builds and smoke-tests it on every push to main and publishes `ghcr.io/decimus476/ostracker` (amd64 + arm64) for a `v*` tag. The Unraid template lives in the `unraid-templates` repository (`templates/ostracker.xml`). `tests/test_docker.py` runs the entrypoint as a plain user. |
| `flake.nix`, `packaging/nix/package.nix` | Nix: `nix build` (runs the tests, installs to `share/ostracker`, `bin/ostracker` with sqv, gpg, signify and openssl on its PATH), `nix run . -- --help`, `nix develop` (Python and the signature checkers, for running from source). The version comes from `__version__`. |
| `src/ostracker/__init__.py` | `__version__`, the one place the version is set (`packaging/release.sh` changes it; `packaging/version.sh` prints it). |
| `CHANGELOG.md`, `packaging/release.sh`, `packaging/changelog.py`, `.github/workflows/release.yml` | Releases: `packaging/release.sh X.Y.Z` sets `__version__`, stamps the list (`format_list.py --stamp`), turns "## Unreleased" in `CHANGELOG.md` into the version and date (stops if it's empty), runs the tests, commits "Version X.Y.Z" and tags vX.Y.Z, then prints the push command. The pushed tag makes the workflow publish a GitHub release with that section as its notes (don't use GitHub's "Create a new release" button). Patch = fixes; minor = features, list-format or folder changes; major = breaks existing setups. |
| `src/ostracker/tracker.py` | **The index** of the backend: every name the modules define, reachable as `T.<name>` and always live (reading `T.x` reads the owning module's `x`; setting it, or `mock.patch.object(T, "x")`, sets it there). Owners are found automatically when it loads; two modules defining the same name is an error. Standard library modules are not reachable through it: patch them on the module that uses them (`sys.modules["ostracker.download"].time`). Its docstring lists the modules. |
| `src/ostracker/<module>.py` | The backend, one area each: `common` (`write_safely`, shared values), `logs`, `model` (`Asset`, `Release`), `net`, `programs` (`child_env`, `find_program`), `appdata` (settings and cache folders, `settings.json` values), `tokens`, `lock`, `files` (archiving, checksum lists, keep count), `download` (`download_part`, progress bars), `manifest` (per entry folder, keyed by release line), `delete`, and OS Tracker's own: `lists` (loading and checking the list), `keys` (reading key files, fingerprints), `sorting` (which edition a file is), `sources` (fetchers: `mirror`, `archlinux`, `fedora`, `popos`, `alpine`, `tails`, `libreelec`, `sourceforge`, `github`, `gentoo`, `redirect`, `dated`, `fixed`), `eol` (end-of-life dates), `checks` (checksum files, signatures), `settings` (`settings.json`), `folders`, `mirrors` (where images are downloaded from: location, nearest, timing, the kept choice), `process` (`plan` and `run`: one entry's update), `collection` (`verify_folder`, `trim_folder`, `entry_folders`), `cli`. They refer to each other as `_module.name`, imported at the end of each file (no half-loaded modules in import cycles). A new module goes in `tracker.MODULES`. |
| `tests/` | `unittest`, offline, in temporary folders. `_isolate.py` is imported first by every test module (throwaway settings folders); keep that in new test files. `test_update.py`: a whole update against a local stand-in mirror, then verify, trim and delete (also through `T.main`). `test_lists.py`: the list, key files, checksum files, release lines. `test_signatures.py`: sqv and gpg with throwaway keys (detached and clearsigned, the gpg fallback). `test_sources.py`: the mirror fetcher's ways of finding versions and files, the JSON fetchers, `sourceforge`, `github`, `gentoo`, `redirect`, `dated` and Rawhide. `test_mirrors.py`: mirrors.py (list check, location, nearest, the kept choice; downloading from a mirror and the fallback are in `test_update.py`). `test_health.py`: `scripts/list_health.py` (broken, for review, the weeks count). `test_releases.py`: `packaging/changelog.py`, `version.sh`, and that `CHANGELOG.md` has notes for this version or under Unreleased. `test_files.py`, `test_download.py`, `test_data_location.py`: copied parts. |
| `definitions/` | The list (`os.json`: edit it by hand, then `python3 scripts/format_list.py`, which puts it in the standard layout; a test checks it) and signing keys (`keys/<file>.asc`, named by the entry's `keys.file`). A key file must hold exactly the fingerprints the entry pins (checked when the list loads). |
| `scripts/list_health.py` | The weekly List health check (`.github/workflows/list-health.yml`, into the "List health" issue): every entry as if every channel, edition and CPU type were followed, checksum files and signatures fetched and checked, no images. Run it locally with `python3 scripts/list_health.py [--only id ...]` (a minute for the whole list). |
| `scripts/mirror_list.py` | Fills entries' `mirrors` from each project's own mirror list (`SOURCES`: one finder per kind of list): keeps mirrors serving the current image over https at the official size; country and place from the list, else GeoIP on the server's address. Run `python3 scripts/mirror_list.py [id ...]` now and then (a few minutes; it saves after each entry). |
| `scripts/clean_key.py` | Makes a key file from a downloaded key (armored or binary): only the pinned keys, their names, subkeys and own signatures. Use it for every key added: key servers add third-party signatures gpg 2.2 can't read. |
| `docs/` | `roadmap.md`, `copied-from-emutracker.md`. |

## Running and testing

- Tests: `python3 -m unittest discover -s tests` (a few seconds, offline). Run them before
  reporting a change, and add a test with a fix where one fits. The signature tests need `gpg`
  (and use `sqv` when installed); without them they are skipped.
- Online check, not part of the normal run: `OSTRACKER_ONLINE=1 python3 -m unittest discover -s tests`
  checks Debian's real SHA256SUMS signature with the key file in the list.
- Python 3.10 is the oldest supported version. Run the tests on it too:
  `PYTHONDONTWRITEBYTECODE=1 uv run --no-project --python 3.10 python -m unittest discover -s tests`
  (or with podman: `podman run --rm -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/src:ro,Z" -w /src docker.io/library/python:3.10-slim python -m unittest discover -s tests`).
- On Nix: `nix develop -c python3 -m unittest discover -s tests` (every signature checker
  installed, so nothing is skipped); `nix build` builds the package and runs the tests in it.
- Try a command against the real servers: `explain` downloads nothing.
  `XDG_CONFIG_HOME=/tmp/x/cfg XDG_CACHE_HOME=/tmp/x/cache python3 ostracker.py explain debian --all`
- A development run must use throwaway folders, so the real settings aren't touched:
  `XDG_CONFIG_HOME=/tmp/x/cfg XDG_CACHE_HOME=/tmp/x/cache python3 ...`

## Conventions

- **The backend is standard library only.** Other programs (`sqv`, `gpg`, `signify`) are optional
  and started with `env=_programs.child_env()`.
- Save files in the download folders with `write_safely` (temporary file, then swapped in), never a
  plain `write_text`.
- Work that changes the download folders runs inside `with T.COLLECTION_LOCK.hold(root):`, so the
  app, the command line and Docker never work on them at once. Read-only work doesn't take it.
- Every keep count comes from `settings.keep_count(settings, eid, line, ended)` (update, retiring
  a line, trim, the "no keep count set" notes). `prune_archive(arch, keep=None)` keeps everything.
  `keep_default` is 0 only for a fresh install (no settings.json yet); a file without it (from
  before 0.3.0, or damaged) reads as None = keep all, so an upgrade never deletes anything.
- Official sources only; no operating system's logo anywhere (names only). OS Tracker's own logo
  is in `assets/`: `logo.png` for the README, `icon.png` (no "tracker", for small sizes) for the
  Unraid template, both made from `logo-source.jpeg`.
- Source files carry `SPDX-License-Identifier: GPL-3.0-or-later`; the license is GPL-3.0-or-later.
- **Text style:** plain, friendly **American** English ("color", "license", "favor"), in the
  program, docs and commits. No em dashes, and no spaced en dashes used as dashes: use a colon, a
  comma, brackets or a new sentence. (Copied code may still have " - " in old comments; fix them
  when editing nearby.)
- Names: the command, package, settings folders and image are `ostracker`; the display name is
  "OS Tracker".

## Design notes worth knowing

- **An update** (`process.plan`, then `process.run`): the fetchers return `Release`s (one per
  release line and channel, newest first) with `Asset`s that already carry their edition, CPU
  type, checksum file and signature. `run` checks the signature of the checksum file **before**
  downloading anything, then downloads into `<line>/.ostracker-tmp`, compares the checksum,
  checks a per-file signature if there is one, and moves the file into place. No published
  checksum = no download. Afterwards only the checksum files (and their signatures) covering an
  image delivered in that run are saved beside the images, so a stopped download leaves the
  old ones in place.
- **Folders:** `<main folder>/<kind>/<entry>/<line>/`, older versions in
  `<line>/_archive/<version>/` with that version's checksum files and its own `checksums.sha256`.
  Checksum files are saved beside the images; two folders' files with the same name get the
  folder as a prefix (`sidecar_names`: `iso-cd_SHA256SUMS`). They are archived with the version
  they belong to, before a new one replaces them.
  A kind may have a folder of its own (`settings.json` `folders`, `folders.kind_folder`), set
  with `ostracker folder --kind <kind> <path>` (`--default`: back inside the main folder). If
  the old place holds entry folders it stops unless given `--move` (`collection.move_kind`, inside
  the lock, nothing moved if a name is taken) or `--leave`. The lock and log stay in the main folder.
- **Release lines:** `eol.line_filter` keeps lines that are still supported (the list's own
  `eol` dates win over endoflife.date); for lines nothing is known about, only the newest. A line
  that reaches end of life is moved to its `_archive` (`process._retire_line`).
- **Keep counts** are per `entry/line` (`settings.json` `keep`; `null` = every old version), else
  `keep_default` (None = keep all, with a reminder in the run's summary). A line that has ended
  (no manifest record left: retired at end of life, or no longer followed) keeps its archive
  while `keep_ended` is on (the default). **Rolling** lines download at most at the entry's
  `frequency` (default monthly).
- **Looking after the collection:** `verify` checks every file against the SHA-256 recorded at
  download time (manifest.json for current files, each `_archive/<version>/checksums.sha256` for
  old ones); it only reads. `trim` applies keep counts to every line's `_archive` (inside the lock).
  `delete` deletes only what `stored_files` lists; deleting a line's last current file also
  removes its checksum files and its manifest record, so the next update starts that line afresh.
  All three work on every entry folder on disk (`entry_folders`), followed or not.
- **The mirror fetcher** (`sources.fetch_mirror`) covers most entries: versions from folder names,
  from file names in one folder (`"from": "files"`; with `"in"`, in each matching folder of the
  index: FreeBSD's RCs, several to a version folder) or from a download page's links
  (`"from": "links"`). Several (groups) in `match` are joined with `-` (FreeBSD snapshots:
  `15.2-STABLE-20261203`). `version_key` ranks alpha < beta < rc (15.2-RC1 after 15.2-BETA3).
  A checksum file per folder or per image (`"{file}.sha256"`; `{base}` is the
  image's name without its edition's match: FreeBSD's `CHECKSUM.SHA256-{base}`; or a list to try
  in order); a signature over the checksum file, over the image (`"signs": "file"`) or inside
  a clearsigned checksum file (`"signs": "inline"`). Without a `line` pattern a channel is one line
  named after it, so a new version archives the one before. Per line it takes the newest version,
  filling editions it lacks from the version before (an Asset's own `version` then says so), and
  the newest build of each edition and CPU type. In a folder shared by every CPU type, a file's
  CPU comes from its name.
- **JSON fetchers** read a project's own feed: `popos` (api.pop-os.org, one request per version and
  build name; a build name may list older spellings, `"generic|intel"`), `alpine` (each branch's
  `latest-releases.yaml`, read by `_simple_yaml_list`), `tails` (latest.json) and `libreelec`
  (releases.json; a version numbered x.9y is a test build and goes to the `testing` channel).
- **`redirect`** (NixOS) follows a "latest" link per line, edition and CPU type with a HEAD request
  (`net.resolve`), so the image itself isn't fetched; the target must keep the link's https.
  Without `lines` it asks endoflife.date which lines there are. On a channel other than stable
  (NixOS unstable, `rolling`) its lines aren't checked against end-of-life dates and the release
  line is the channel's name. **`gentoo`** reads each CPU
  type's `latest-iso.txt`; CPU types are built in different weeks, so each Asset has its own version.
- **`sourceforge`** reads a project's file feed (RSS: each file's path, size and MD5); versions come
  from the paths (`match`), then as for mirror (`_releases`, shared). The project's own checksum
  file wins over SourceForge's MD5; it may be a whole link to the project's site (GParted's and
  Clonezilla's CHECKSUMS.TXT, which only cover the current release).
- **`github`** reads a repository's releases: stable = the newest that isn't a pre-release, testing =
  a newer pre-release. GitHub's SHA-256 per file is the check (older uploads have none: then the
  release's own `checksums` file).
- **Checksum files** (`checks.parse_checksums`): a file listed with several hashes keeps the
  strongest; `### SHA256SUMS:` style sections say which hash follows, and unknown ones (B2SUMS,
  as long as SHA-512) are skipped. An image named with its folder (`v9.10/<file>`, memtest86+) is
  found by `process._in_a_folder`.
- **Mirrors** (`mirrors.py`, list key `mirrors`: `official`, `redirect`, `list` of {url, country,
  at}): only images come from a mirror (`process._download_from`: the official link with the
  official prefix swapped for the mirror's). Checksum files and signatures always come from the
  official server. `mirror_mode` (settings): `official` (the default) never uses a mirror
  unless a download fails or crawls; `geoip` / `timezone` / `region` choose automatically
  (`choose_mirror`: candidates timed, fastest kept a week in the cache's `mirrors.json`, per
  entry and place or region); `manual` uses `mirror[eid]` (a name or `official`; none =
  official). A failed download, or one below `mirror_min_speed` for `SLOW_WINDOW` seconds
  (`download.SlowDownload`, the .part kept; `any_server` resumes it elsewhere when the checksum
  is known), tries `failover_bases` (the mode's region, nearest first, and the official server,
  timed, fastest first); after `SLOW_SWITCHES` slow servers it finishes from the fastest seen
  with no minimum. The setting is never changed.
  `measure_speeds` times every mirror for the pickers (`mirror_speeds.json`); `mirror_groups`
  groups by continent (`continent_of`: a table in mirrors.py), yours first. `find_location(...,
  online=False)` never makes a request (pages use it). Names in it are prefixed
  (`_mirror_cache_file`) because tracker's index forbids two modules defining one name.
- **Unverified** (`"unverified": {page, download, why}`, SteamOS only): its mirror spec may have
  no `checksums`; `process` downloads without a digest, notes `UNVERIFIED`, records the SHA-256
  with signature "not verified"; `follow` asks first (`--yes`). Never add it to another entry
  without the maintainer deciding so.
- **`fixed`** (Bazzite): files at addresses that never change, rebuilt in place; the version is
  the `build_date` in `{file}.json` (`"date"`), else the checksum file's Last-Modified. Only
  followed editions are asked. Bazzite's `.sig` is a cosign signature (ECDSA P-256 over the
  image's SHA-256), checked by the openssl path like OPNsense's.
- **A mirror `versions` item with `"editions"`** (CachyOS Handheld): its versions are found apart,
  and those editions' newest files are added to the line of the rest (`fetch_mirror` groups).
- **`dated`** (Debian's weekly testing builds) reads folders whose files keep one name from build
  to build; the version is the checksum file's Last-Modified date (HEAD), as YYYYMMDD.
- **Archiving goes by file:** a file a new update no longer delivers for its edition and CPU type
  goes to `_archive/<its own version>/`, so a rebuild under an unchanged version number still
  archives the build before. A file whose new build has the same name (Debian's weekly builds) is
  moved to `_archive/<its old version>/` before the new one replaces it. A signature over an image keeps its published name (`.asc`, `.sig`).
- **`--verbose`** (explain, update) prints each web request; otherwise they are only logged.
- **Adding an entry:** find who signs the checksum file (`gpg --list-packets` on the signature),
  get that key from the project's own server or keyring package, check the fingerprint against
  its documentation where it has some, clean it with `scripts/clean_key.py`, and say where it came
  from in the entry's `why`. Then check the entry against the real server (as `explain --all`, and
  by fetching its checksum files and signatures).
- **Signatures** (`checks.verify_signature`): sqv first, then gpg in a throwaway home folder that
  also checks the signing key is pinned. Only the entry's own key file is used, never keys from
  elsewhere. Without either program: "not checked: ..." (noted, not failed). sqv's calling form is
  read from its `--help` (Debian 12's sqv 1.1 takes `SIG FILE`, newer ones `--signature-file SIG FILE`).
  sqv refuses some signatures for their format (openSUSE's version 3 signatures, XCP-ng's SHA-1
  key binding): those go to gpg, and the result says "ok (by gpg: ...)"; without gpg, "not
  checked". Clearsigned files are read whole by the checker where it can (`_verify_clearsigned`: sqv `--cleartext`, sqv 1.2+, else gpg); only an older sqv without gpg gets the text split out (`split_clearsigned`), because sqv versions disagree on its last line break (1.1 wants none, 1.5 wants one). Checksums are read only from the signed text, never from lines around it.
  **signify** (OpenBSD): the entry's `keys` is `{"signify": [key files]}`, one per release
  (`openbsd-80-base.pub`, from openbsd.org/80.html); the signature's "verify with" line names the
  key, which must be pinned. Checked with `signify-openbsd` (Debian's name), else a `signify`
  whose usage shows it's OpenBSD's (elsewhere that name can be an unrelated program).
  **openssl** (OPNsense): `keys` is `{"openssl": [PEM public keys]}`, one per release series; the
  base64 `.sig` is decoded and checked with `openssl dgst -sha256 -verify`, trying each pinned
  key. OPNsense's `.pub.sig` files are self-signed (no chain), so a new key is checked against
  the sources its install docs name (the mirror README, its GitHub changelog) before it's added.
- **Fedora** (`fetch_fedora`): releases.json gives the releases; for **followed** editions
  (`Want.editions`) the image's folder on dl.fedoraproject.org is listed: its clearsigned
  `*-CHECKSUM` is the check (signed by that release's key), and its file wins when the feed names
  one that isn't there. That server shows browsers a bot check, so it gets the plain user agent
  (`net.PLAIN_UA_HOSTS`). Downloads still go through download.fedoraproject.org's mirrors.
  **Rawhide** (the `rolling` channel, `"rawhide"` in the spec): the newest release's folders for
  followed editions, under `development/rawhide/`; the newest compose's image there, checked
  against the folder's `*-CHECKSUM` (not signed: nightly composes aren't). The compose ID
  (`20261210.n.0`) is the version.
- **Newest** (`"newest"` in a system's `lines`, `process.NEWEST`): `plan` fetches every supported
  line, then `pick_newest` takes the newest stable release `missing_for` finds nothing missing in:
  every followed edition on every followed CPU type the release on disk had (`current_newest`).
  The rest of the stable releases are dropped unless ticked; numbered lines on other channels
  follow the ticked ones plus Newest's. Nothing is stored; a release it moves past keeps its files.
  It never goes back past the newest stable line on disk: if that line lacks something it stays
  on it, and if the mirror doesn't list it (mid-sync) it picks nothing that run.
- **Board editions** (`"kind": "board"`) are followed whatever CPU types are chosen (`process.plan`:
  the fetcher is asked for all of the entry's CPU types, and a board file is kept whatever its CPU).
- **Weak checks:** a file whose only check is MD5 or SHA-1 and no signature (OSMC) gets the note
  "MD5 only" (`process.WEAK`) in update's output and explain's; its SHA-256 is still recorded at
  download, so verify checks it properly later. Checksum templates can use `{stem}`, the file name
  up to its first dot (OSMC's `<name>.md5` beside `<name>.img.gz`).
- **Same file name for two CPU types** (OpenBSD's `cd80.iso` in `amd64/` and `arm64/`):
  `sources.cpu_in_name` saves it as `cd80-amd64.iso`, keeping the published name in
  `Asset.published` for checksum lookups. Decided by the entry's CPU types, not the followed
  ones, so following another CPU type later renames nothing on disk.

## Working with the maintainer

- **Ask before committing or pushing.** Make the change, test it, report, then ask.
- Commit messages: a short summary line, a blank line, then bullet points of what changed and why.
  No AI attribution or Co-Authored-By lines.
- Commits use the maintainer's GitHub noreply address. In a fresh clone, set it before the first
  commit and don't use any other email:
  `git config user.name decimus476 && git config user.email "181378099+decimus476@users.noreply.github.com"`
- The repository is `decimus476/ostracker`. Pushes go over SSH (`origin` is
  `git@github-emutracker:decimus476/ostracker.git`, the same key as Emu Tracker's), and only after
  asking.
- Explain things plainly; the maintainer isn't a Python specialist. Test before reporting, say what
  was and wasn't tested, and give exact commands to run.
- The maintainer works inside a container and wants no access to the LAN or the host: never try to
  get around the container's limits.
