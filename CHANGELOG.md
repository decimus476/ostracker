# Changelog

What's new in each version of OS Tracker. Each release on GitHub carries its section.

New changes go under "Unreleased"; `packaging/release.sh` turns that heading into the version
and date.

## 0.5.1 (2026-12-12)

- Newest never goes back to an older release. Before, it could download a whole older release
  when the one you have was briefly missing from its mirror (while the mirror was updating), or
  when you added an edition only an older release has. Now it stays on the release you have, and
  `explain` says what that release is missing.

## 0.5.0 (2026-12-11)

- Newest: `ostracker follow ubuntu --line newest` follows a system's newest release and moves on
  to the next one by itself (asked for in issue #1). It switches only once the new release has
  every edition you follow, on every CPU type the release you have offered them for; until then
  `explain` says what the new release is still missing. Releases it moves past keep their files
  (remove them with `trim` or `delete`), and releases you ticked are followed as before.
  `--drop-line newest` turns it off. A settings file that uses Newest needs this version or newer:
  older ones ignore it.

## 0.4.0 (2026-12-11)

- A keep count for a whole system: `ostracker keep ubuntu 2` keeps 2 old versions of each of
  Ubuntu's release lines, new ones included, unless a line has a count of its own.
- `ostracker follow` chooses releases as the web app does: a system with end-of-life dates
  (Ubuntu, Debian, Fedora...) follows the releases it has now, and a new release isn't
  downloaded until you add it. `--line` now adds a release to those followed (it used to
  replace them), `--drop-line` stops following one, and `--line all` follows every supported
  release, new ones too (as following without `--line` did before). Systems without
  end-of-life dates still follow their newest release.

## 0.3.0 (2026-12-10)

- A default keep count: how many old versions a release line keeps when it has no count of
  its own (`ostracker keep default N|all`). A new setup keeps none, so only the newest version
  of each line stays; a setup from before this version keeps every old version, as before,
  until you change it.
- A release line that reaches its end of life keeps its last release, whatever the keep count
  (`ostracker keep ended yes|no`).
- `ostracker keep` on its own shows the keep settings; `ostracker keep debian/13 default` makes
  a line follow the default again (`all` now always means every old version).

## 0.2.0 (2026-12-10)

- A Docker image for servers and NAS boxes: `ghcr.io/decimus476/ostracker`, for x86-64 and
  ARM64, with every signature checker included. Without a command it downloads what's new and
  stops, for scheduled runs; any command can be given instead (`follow`, `list`, `verify`...).
  Files are written as `PUID` / `PGID`. Setup for Unraid, Docker Compose and cron is in
  `packaging/docker/README.md`.

## 0.1.0 (2026-12-10)

The first version: OS Tracker on the command line, for Linux and BSD.

- 42 systems: Linux distributions, BSDs, rescue and utility images, and appliances (see the
  README for the list).
- Follow the systems you want, with their editions, channels (stable, testing, rolling) and
  release lines; every supported line is kept current until its end of life.
- Every image is checked against the project's checksum file, and that file's signature
  against the project's key, stored in the list (sqv or gpg; signify for OpenBSD, openssl for
  OPNsense).
- Old versions are kept in `_archive` folders, as many as you choose per release line.
- Rolling builds are downloaded every build, weekly, monthly or quarterly.
- `verify`, `trim` and `delete` look after what you've downloaded; each system's folder has a
  `checksums.sha256` for `sha256sum -c`.
- Runs from source with Python 3.10 or newer, or with Nix (`nix run github:decimus476/ostracker`).
