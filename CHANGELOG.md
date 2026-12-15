# Changelog

What's new in each version of OS Tracker. Each release on GitHub carries its section.

New changes go under "Unreleased"; `packaging/release.sh` turns that heading into the version
and date.

## 0.6.2 (2026-12-15)

- Fixed: an update could fail with "Directory not empty" while removing an old version over the
  keep count (on a network or Unraid share, a file someone had open in it leaves a hidden file
  behind). The new download was then not recorded, so the next run fetched it again. Now that old
  version is left for the next run, the update says so in its notes, and the download counts.

## 0.6.1 (2026-12-15)

- Mirrors: pausing, cancelling or removing a download in the web app stops it at once, instead
  of starting it again on another server.
- Mirrors: if the mirror choice can't be saved (a full or read-only disk), the download uses the
  official server instead of stopping the whole update.
- CachyOS: a new Handheld Edition build alone now waits for the download frequency you set, and
  the newest version of either edition is the one recorded.
- `follow ID --drop-line N` on a system you don't follow yet follows every other supported
  release again without asking (it works without a terminal, as in `docker exec`).
- "Follow which?" accepts `All` in any letter case.

## 0.6.0 (2026-12-15)

- **Mirrors.** 26 systems whose projects have official mirrors now list them: Debian, Ubuntu,
  Linux Mint, LMDE, Fedora, Fedora Silverblue, Arch, Kali, openSUSE Leap and Tumbleweed, Rocky,
  AlmaLinux, CentOS Stream, EndeavourOS, Qubes, NetBSD, OpenBSD, Gentoo, Alpine, MX Linux,
  SystemRescue, GParted, Clonezilla, LibreELEC, XCP-ng and OPNsense, with the project's own
  server or redirect as one of the choices. One setting chooses where images come from:
  `official` (the default: each project's own address, as before), `region` (the fastest
  mirror in a region you choose: `ostracker mirror mode region NA`), `geoip` or `timezone` (the
  fastest mirror near you) or `manual` (your pick per system: `ostracker mirror debian
  ftp.fau.de`; the official server without one). `ostracker mirror debian` lists its mirrors
  by continent, fastest first (`--test` measures them now). Checksum files and signatures still
  come from the official server only. If a download fails or doesn't match, that one file
  comes from the fastest other server your choice allows. **Slow servers:** with a minimum
  speed set (`ostracker mirror slow 2`, in MB/s), a download that crawls below it for 30
  seconds moves to the fastest other server and carries on where it stopped; if none is fast
  enough after 3 tries, it finishes from the fastest one found. A speed setting never stops a
  download. Every switch is logged. Docker: the image now includes time zone data, so `TZ`
  works for the time zone mode.
- `ostracker follow` no longer chooses releases for you: for a system with end-of-life dates
  (Ubuntu, Debian, Fedora...) it lists the supported releases and asks which to follow (in a
  script, name them with `--line`).
- **SteamOS** (the Steam Deck recovery image) is in the list as the only exception to the
  checksum rule: Valve publishes no checksum, so it's marked NOT VERIFIED, following it asks
  first (`--yes` skips the question), and its SHA-256 is recorded at download for `verify`.
- Fixed: when a download stopped (paused, cancelled or failed), the new release's checksum
  files still replaced the old ones beside the images you kept, and the old ones went to the
  archive. Now checksum files are only saved with an image they cover.
- Docker: `TZ` in compose.yaml and the README (the time zone mode uses it; Unraid sets it).
- New in the list: **Fedora Silverblue** (its own entry, also still an edition of Fedora),
  **Bazzite** (its live ISOs, each checked against its signature) and the **CachyOS Handheld
  Edition** (an edition of CachyOS).
- `ostracker follow` asks which releases to follow, with Newest as one of the answers (`newest`).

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
