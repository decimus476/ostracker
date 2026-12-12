# OS Tracker roadmap

The plan agreed on December 10, 2026. Tick items off as they land, and keep this file up to date
when a decision changes. Every session working on OS Tracker should read it (CLAUDE.md links here).

## Direction

- **For the maintainer first, the public second.** Decisions favor the maintainer's own collection
  and machines; things only strangers would need come last.
- **An archival tool only.** OS Tracker downloads operating system images (installers, live images,
  board images) from their official sources, checks them, and keeps an archive going forward: the
  current images of every supported release line, plus as many old versions as you choose.
- **Out of scope:** writing USB sticks, creating VMs, flashing phones, license keys or activation,
  modified or "lite" images, unofficial rebuilds. OS Tracker collects files; it doesn't install
  anything.
- **Official sources only.** A project's own download address, or its official mirrors where it
  has no address of its own. Nothing assembled by third parties (for example UUP dump for Windows).
- **No logos.** Many projects have trademark rules for their logos, so the app shows names only.
  OS Tracker's own logo is for the README and the Unraid template.
- **Its own code.** OS Tracker started from a copy of Emu Tracker 1.9.1's general-purpose code
  (see `docs/copied-from-emutracker.md`) and never changes Emu Tracker itself.

## Tabs and sections

Five tabs: **Linux**, **BSD**, **Windows**, **macOS**, **Mobile**. The Linux and BSD tabs have
three sections each:

- **Distributions:** the operating systems themselves.
- **Tools:** bootable rescue and utility images (SystemRescue, GParted Live, memtest86+...).
- **Appliances:** systems built for one job: firewalls, NAS, virtualization hosts, media centers.
  An appliance goes in the tab of the system it's built on.

## List rules

- **Add** an entry when the project has official installable images, a release (or snapshot) in
  the last **1 year**, and is an operating system (or fits Tools / Appliances). Not someone's
  unofficial respin.
- **Its own name means its own entry.** Kubuntu, Xubuntu and Lubuntu are separate entries. Variants
  sold under one name stay inside one entry as editions: Linux Mint Cinnamon / MATE / Xfce, Manjaro
  KDE / GNOME, and everything Fedora publishes (Workstation, Server, KDE, spins, Atomic desktops).
- **QUIET** badge: no release or snapshot in 1 year.
- **EOL** badge: from endoflife.date, or from the entry's own `eol` date per release line (the
  list's date wins when both exist). EOL doesn't apply to rolling channels.
- **Retire** an entry when its source is gone, archived or taken down. Its files stay; it's no
  longer checked.
- **Review** quiet and EOL entries once a quarter.
- **Signing keys** are stored in the repository (`definitions/keys/<entry>.asc`), with the
  fingerprint written in the entry. Keys are never fetched from a keyserver at run time; a changed
  key shows up in the List health check and is reviewed by hand.
- **The list updates itself:** the app and the command line fetch `definitions/os.json` from GitHub
  once a day and check it entry by entry, so new entries and fixed links need no new version.

## Weekly List health check

A scheduled GitHub Actions workflow checks every entry without downloading (like `explain`), and
reports in one GitHub issue, "List health", rewritten each week (open while something is wrong,
closed when everything passes). As in Emu Tracker:

- **Broken:** the source fails, the newest release has no images, a signing key changed, or a main
  image isn't recognized.
- **For review:** QUIET, EOL, sources failing 3 weeks in a row.

## What gets downloaded

- **Channels.** An entry offers one or more of:
  - **stable:** numbered releases (Debian 13, Fedora 43, FreeBSD 15.0)
  - **testing:** betas and release candidates (Fedora 44 Beta, FreeBSD 15.1-RC1), in `testing/`
  - **rolling:** builds that never become a numbered release (Arch's monthly ISO, Tumbleweed
    snapshots, Fedora Rawhide, Debian's weekly testing builds, FreeBSD -CURRENT snapshots,
    postmarketOS edge, LineageOS and GrapheneOS device builds), in `rolling/`
  Following an entry gets its stable channel if it has one, otherwise rolling. Other channels are
  added per entry.
- **Release lines.** Every supported line of the stable channel is followed (Debian 12 and 13).
  When a line reaches end of life, its current files move to its archive. Lines can be chosen per
  entry. **Newest** (decided December 11, 2026, issue #1): follows only the newest supported
  release, and moves to a new one once it has every followed edition on every followed CPU type
  the release on disk had. Nothing is stored for it but the word in the lines list; a release it
  moves past keeps its files (trim or delete remove them), and ticked releases are followed as
  before.
- **Old versions: a keep count per release line.** Set separately for each line (Debian 13 keeps
  3, Debian 12 keeps 1), else a default for every line. Decided on December 10, 2026 (for the
  web app's Follow page): a new setup's default is 0, so only the newest version of each line
  stays; a setup from before 0.3.0 keeps everything until its owner chooses (an upgrade never
  deletes anything), with "no keep count set" in each run's summary. A line that reaches its
  end of life keeps its last release (`keep_ended`, on by default).
- **Rolling download frequency, per entry:** every new build, weekly, monthly (the default) or
  quarterly. Checks still run every time; a new build is only downloaded once that much time has
  passed since the last one.
- **Editions.** Following an entry gets its main edition (Ubuntu Desktop, Fedora Workstation).
  Others are ticked per entry.
- **CPU types:** x86-64 (chosen by default), ARM64 and RISC-V. Anything else (i386, ppc64le, s390x,
  armhf, sparc64...) is "Other", downloaded only when hoarding. **Board images** (Raspberry Pi,
  Vero...) are the exception: they're chosen by the device they're for, so a ticked board edition
  is downloaded whatever CPU types are chosen, 32-bit ARM ones too (OSMC, LibreELEC's Pi 2 image).
  Decided December 10, 2026.
- **Kinds of image:** installers, live images, netinst, full DVD images and ARM board images
  (Raspberry Pi `.img.xz`). Not in 0.x: cloud and VM images, WSL images, container root filesystems
  (maybe later, see Ideas), source and debug ISOs (never).
- **A fresh install follows nothing.**
- **Download addresses:** the project's official address where it has one, else its official
  mirrors.

## Checks

- **The published checksum is required.** A file that doesn't match is deleted and marked failed.
- **Signatures** are checked against the key pinned in the list, with `sqv` (preferred, small and
  made for this) or `gpg`, whichever is installed. A bad signature counts as failed. Without either
  program the file is kept and noted "signature not checked". The Docker image (and later the
  bundled builds) include `sqv`.
- **Signatures that aren't GPG** work the same way with their own programs: signify (OpenBSD, Void)
  with `signify` / `signify-openbsd`, OpenSSL signatures (OPNsense) with `openssl`. Not installed:
  "signature not checked".
- **Saved alongside each image:** the checksum file, its signature, and the project's `.torrent`
  where one is published.
- **Imports** (`ostracker import <file>`): a file you downloaded yourself is checked against the
  list's published checksum and filed in its place, with the normal archiving. Without a published
  checksum it's filed as "not verified", with its own SHA-256 recorded so later `verify` runs catch
  damage.

## Folders

```
<chosen folder>/
  linux/ bsd/ windows/ macos/ mobile/
    <entry>/
      <release line>/                e.g. debian/13/
        images + SHA256SUMS + .sig/.asc + .torrent
        _archive/<old version>/      e.g. debian/13/_archive/13.1/
      testing/...
      rolling/
        _archive/<date>/
```

Each kind can have a folder of its own (a setting), as in Emu Tracker.

## Windows, macOS and Mobile

- **Windows (import only).** Windows 11 x64, Windows 11 ARM64, and Windows 10 22H2 (frozen, EOL), in
  the languages you choose (default English, United States). Microsoft's download pages give
  24-hour links through a browser session and actively block scripted downloads (IP bans in
  February 2026), so OS Tracker doesn't download Windows. It checks Microsoft's pages for the
  current version and the published SHA-256 checksums, says when a new version is out, and opens the
  official page; you download in your browser and run `ostracker import`.
- **pfSense CE** works the same way if Netgate has a download page for it; otherwise it stays off
  the list. (Its normal route is the Netgate Installer through Netgate's store.)
- **elementary OS** too (decided December 10, 2026): it offers downloads only through its
  pay-what-you-want page, with links that expire, and publishes no checksum. Its entry is a link
  to that page; `ostracker import` files what you download.
- **macOS.** Every full installer (`InstallAssistant.pkg`) Apple's software update catalog still
  lists, plus Apple Silicon restore images (IPSW) for the Macs in your device list.
- **Mobile.** GrapheneOS, LineageOS, /e/OS, CalyxOS, postmarketOS and Ubuntu Touch. Not Google's own
  Pixel factory images (not open source, behind a terms page). Full install images plus what's
  needed to install them (LineageOS's recovery image); no OTAs or incremental updates.
- **The device list.** One list in `settings.json` of devices you own, by code name with a nickname
  (`{"code": "husky", "name": "My Pixel 8 Pro"}`, `{"code": "Mac14,9", "name": "Work MacBook"}`).
  Per-device systems download only for these. `ostracker devices add husky` looks the code up and
  shows which systems support it.

## Program

- **One settings file**, `settings.json` in the settings folder (`~/.config/ostracker/` on Linux),
  shared by the command line and the web app: what you follow, folders, CPU types, channels,
  keep counts, frequencies, languages, devices.
- **Subcommands:** `follow`, `unfollow`, `list`, `update`, `explain`, `verify`, `trim`, `delete`,
  `keep`, `import`, `devices`.
- **Backend:** Python standard library only; Python 3.10 is the oldest supported version.
- **Your own entries** (added from a link, as in Emu Tracker): later, see Ideas.

## Docker

- One image, **command line only**: `ghcr.io/decimus476/ostracker`, built at each release for
  x86-64 and ARM64, with `sqv`.
- Run on a schedule (Unraid's User Scripts plugin, cron or a systemd timer): it runs
  `ostracker update`, downloads what's new and exits.
- Files are written as `PUID` / `PGID` (Unraid's 99:100 in its template).
- Two folders: the collection (`/data`) and the settings (`/config`, holding `settings.json`).
- The GitHub token can come from `OSTRACKER_GITHUB_TOKEN`.
- An Unraid template goes in the maintainer's `unraid-templates` repository once the image exists.
- Windows and pfSense (import only) can only be reported as "new version available" there.

## Web app (its own project)

Decided December 10, 2026: a web app first, instead of a desktop app (which may come later; see
Ideas).

- **Its own repository:** `decimus476/ostracker-web`, like `emutracker-web`: its own version
  numbers (from 0.1.0), releases and image, `ghcr.io/decimus476/ostracker-web` (x86-64 and
  ARM64). OS Tracker itself stays standard library only and command line only.
- **Built on OS Tracker's image:** `FROM ghcr.io/decimus476/ostracker:<version>`, pinned; the
  backend (fetchers, `process.plan` / `run`, checks, `verify`, `trim`, `delete`, the list) is
  used as it is. The command line stays inside it.
- **The same stack as emutracker-web** (FastAPI, Jinja, pinned), for a home server or NAS:
  browser only, no VNC. Sign-in with a user name and password, `PUID` / `PGID`, `/data` and
  `/config` as in the command-line image, so both can share one collection.
- **Unraid:** its template goes in `unraid-templates`, beside the others.
- Its own roadmap and CLAUDE.md hold the details once the repository exists; this section keeps
  the decisions.

## App design (the web app; a desktop app would use it too)

Mock-ups: https://claude.ai/artifact/P5gviotgX92PCKt4PfE9hz (board D is the chosen design),
made for a desktop window. The web app's screens, built on it, were approved on December 10,
2026: https://claude.ai/artifact/K48h1bFrwkbfLVRiyMYSnU (ostracker-web's roadmap describes them).

- **Layout ("Catalogue"):** the pages on top (Catalogue, Follow, Files, Downloads, Settings); on
  Catalogue the entry list on the left, in sections (Distributions / Tools / Appliances) with
  each entry's version or "NEW" on the right; the chosen entry's detail on the right (its release
  lines as a table: line, latest, released, on disk, archive, keep, status; then the files of the
  chosen line with their checks); the download queue along the bottom. Files is a page of its
  own: everything in the collection, grouped by system.
- **Two themes.** They change colors and fonts only; the layout and wording stay the same:
  - **Catalogue dark** (the default): dark gray, IBM Plex Sans with IBM Plex Mono for versions,
    file names and checksums, a soft blue accent, thin ruled tables, small outlined status tags.
  - **Terminal:** dark, JetBrains Mono throughout, green accent, and all text lowercase except
    file names, checksum file names (`SHA256SUMS`) and key fingerprints, which keep their real case.
  - The light Catalogue theme was dropped when the web screens were approved.
- Not wanted: Emu Tracker's look, or glassy, gradient-heavy "AI-made" interfaces.

## Releases

- **Two channels**, as in Emu Tracker: list changes reach every copy within a day with no release;
  code changes need a release.
- **Version numbers:** patch = fixes; minor = features, list-format or folder changes; major =
  changes that break existing setups.
- **One command:** `packaging/release.sh X.Y.Z` (copied from Emu Tracker for 0.1.0). The
  maintainer pushes.
- Python 3.10 stays the oldest supported version.

## Work

### 0.1.0: Linux and BSD on the command line (released December 10, 2026)

- [x] Repository, this roadmap, CLAUDE.md, the copied Emu Tracker code (`docs/copied-from-emutracker.md`)
- [x] The first list approved (below; more entries will be added later)
- [x] `definitions/os.json`: format, validation, signing keys in `definitions/keys/`,
      `scripts/format_list.py` (42 entries in, the approved list complete for 0.1, elementary OS
      coming with import in 0.7.0)
- [x] Folders: the layout above, folders of their own per kind (`settings.json` `folders`,
      `ostracker folder --kind <kind> <path>`, moving what's there with `--move`)
- [x] Archiving into `_archive/<version>/` folders, with that version's checksum files
- [x] Fetchers: a general "mirror folder plus version pattern" fetcher, JSON feeds (Fedora, Arch,
      Alpine...), and the ones specific distros need (done: `mirror` with versions from folders,
      file names or page links and per-file checksums, `archlinux`, `fedora`, and the JSON feeds of Pop!_OS, Alpine, Tails and LibreELEC, `redirect` (NixOS, also unstable), `gentoo`, `sourceforge` and `github`,
      `dated` (Debian's weekly testing builds), Fedora Rawhide, FreeBSD's RCs and snapshots.
      The survey's last two, Void and DragonFly, stay left out: still no release in a year when
      checked again on December 10, 2026)
- [x] Sorting files: edition, CPU type, kind of image
- [x] Checks: SHA256SUMS-style files; `sqv` / `gpg`, `signify` and `openssl` signatures
      (checksum files, sqv and gpg, clearsigned files, gpg for formats sqv refuses, `signify` for
      OpenBSD, `openssl` for OPNsense, Fedora's signed CHECKSUM files; tested with real signatures)
- [x] Channels, release lines, keep counts, rolling frequency, EOL from endoflife.date
- [x] `settings.json` and the subcommands (folder, cpu, list, follow, unfollow, keep,
      frequency, explain, update)
- [x] `verify`, `trim`, `delete` on the new layout
- [x] List health script and weekly workflow (`scripts/list_health.py`, `.github/workflows/list-health.yml`)
- [x] Runs from source (`python3 ostracker.py`) and with the Nix flake (`nix build` runs the tests)
- [x] README
- [x] Releases: `CHANGELOG.md`, `packaging/release.sh` (copied from Emu Tracker), a workflow that
      publishes the GitHub release from a pushed tag
- [x] A real end-to-end run (update, verify, a second update, trim) on a few small images
      (December 10, 2026: OpenBSD cd, Alpine virt, Memtest86+, x86-64 and ARM64; it found two
      bugs, fixed: OpenBSD's signed SHA256.sig, and a same-name image's own signature archived)
- [x] `packaging/release.sh 0.1.0`

### 0.2.0: Docker (released December 10, 2026)

- [x] Image, `PUID` / `PGID`, `sqv` included, `OSTRACKER_GITHUB_TOKEN` (`packaging/docker/`,
      `.github/workflows/docker.yml`; also gpg, signify and openssl)
- [x] README: Unraid, `compose.yaml`, `docker run` (`packaging/docker/README.md`)
- [x] Template in `unraid-templates` (`templates/ostracker.xml`; for the Apps tab it still has to
      be submitted to Community Applications)

### 0.3.0: keep settings

- [x] For the web app's Follow page: a default keep count (`keep_default`, 0 for a new setup)
      and `keep_ended` (a line past its end of life keeps its last release), in settings.json
      and `ostracker keep default|ended`

### 0.4.0: choosing releases and keep counts per system

- [x] For the web app's Follow page (December 11, 2026): a keep count per system
      (`keep["ubuntu"]`, `ostracker keep ubuntu 2`; its new release lines get it too), and
      `ostracker follow` choosing releases as the page does: a system with end-of-life dates
      follows the releases it has when you start, `--line` adds one, `--drop-line` removes
      one, `--line all` is every supported release, new ones too

### 0.5.0: Newest

- [x] Newest (December 11, 2026, issue #1): `follow --line newest`, `explain` saying which release
      it follows and what a newer one is missing, `list` showing it; the web app's Follow page
      gets its tick box in ostracker-web 0.2.0

### 0.6.0: Newest, the loose ends (from the final review of 0.5.0)

- [ ] `explain` says "Newest: nothing ready yet" when the stable source failed (the error is
      above it, but the line misleads): say the check failed instead
- [ ] Newest on a system whose stable channel isn't followed (FreeBSD on rolling only) follows
      nothing and says nothing: `follow --line newest` should warn, or Newest follow the
      numbered lines of the channels followed
- [ ] With endoflife.date unreachable and no cached copy (a fresh install), only the newest line
      is fetched, so Newest can't see the release on disk if it isn't the newest (the same as
      following every release today)
- [ ] ostracker-web: a check runs a second plan for Newest rows (`releases._available`), twice the
      requests; a Newest check already sees every supported release
- [ ] ostracker-web: "Show releases" on a Newest row saved from the command line lists only
      Newest's pick and what's on disk until the next background check (`preview` records no
      `available`; passed-over releases aren't listed either)
- [ ] ostracker-web: the note beside Newest is blank when only a testing or rolling channel
      failed and nothing is ready; it should say "nothing ready yet"

### Web app (its own project; the work is tracked in ostracker-web's roadmap)

- [x] The `ostracker-web` repository, its roadmap and CLAUDE.md (starting from emutracker-web's
      frame: sign-in, settings, the Docker image, the release workflow)
- [ ] The design above, in the browser and on phones: the five tabs, the entry list, release
      lines and files, following, the download queue, Settings
- [ ] Image, README, Unraid template in `unraid-templates`

### 0.6.0: macOS

- [ ] Apple's catalog (full installers), restore images (IPSW), the device list

### 0.7.0: Windows and import

- [ ] Version and checksum tracking from Microsoft's pages, languages, `import`
- [ ] pfSense CE, if it has a download page; elementary OS (a link to its download page)

### 0.8.0: Mobile

- [ ] GrapheneOS, LineageOS, /e/OS, CalyxOS, postmarketOS, Ubuntu Touch, for listed devices

### 1.0.0

- [ ] After everything above has run on the maintainer's server for a while

## First list (approved December 10, 2026)

Each entry still has to be checked against the list rules when its fetcher is written: official
images, a release in the last year, a signing key or at least a published checksum. "Check" marks
what isn't known yet. Approved as the starting set for testing; more entries come later (list changes
need no new version). Possible additions mentioned: Ubuntu Budgie, Ubuntu Studio, Proxmox Backup
Server, openSUSE Aeon.

**To be added** (asked for; each checked against the list rules first):

- [ ] Fedora Silverblue (December 11, 2026): an entry of its own (its own name), from Fedora's
      own download site like Fedora, with its checksums and Fedora's signing key.
- [ ] CachyOS Handheld Edition (December 11, 2026): a second edition of the CachyOS entry,
      from its own folder on CachyOS's mirror (the entry's note already says "later").
- [ ] Bazzite (December 11, 2026): an entry of its own; check where its official images are
      published and whether they have checksums or a signature.
- [ ] SteamOS (December 11, 2026): an entry of its own; Valve publishes a recovery image for
      the Steam Deck, so check how it's versioned and whether it has a checksum.

### Linux: Distributions

| Entry | Channels | Checks | Notes |
|---|---|---|---|
| Debian | stable (13, 12), rolling (weekly testing builds) | SHA256SUMS + GPG | cdimage.debian.org |
| Ubuntu | stable (LTS and interim lines) | SHA256SUMS + GPG | releases.ubuntu.com |
| Kubuntu | stable | SHA256SUMS + GPG | cdimage.ubuntu.com |
| Xubuntu | stable | SHA256SUMS + GPG | cdimage.ubuntu.com |
| Lubuntu | stable | SHA256SUMS + GPG | cdimage.ubuntu.com |
| Ubuntu MATE | stable | SHA256SUMS + GPG | cdimage.ubuntu.com |
| Fedora | stable, testing (Beta), rolling (Rawhide) | CHECKSUM (signed) | Workstation, Server, KDE, spins, Atomic as editions; releases.json |
| Arch Linux | rolling (monthly) | sha256sums + GPG per ISO | releng JSON |
| openSUSE Leap | stable | sha256 + GPG | |
| openSUSE Tumbleweed | rolling | sha256 + GPG | |
| Linux Mint | stable | sha256sum.txt + GPG | Cinnamon, MATE, Xfce as editions |
| LMDE | stable | sha256sum.txt + GPG | |
| Manjaro | stable | sha256 + GPG | KDE, GNOME, Xfce as editions |
| EndeavourOS | stable | sha512 + GPG | |
| CachyOS | rolling (monthly ISOs) | sha256 + GPG | check |
| Pop!_OS | stable | sha256 | check: signature |
| Zorin OS | stable | sha256 | Core (the default), Lite and Education; not Pro (paid); checksums: the mirrors' SHA256SUMS.txt (matches the help page; unsigned) |
| elementary OS | stable | none published | import only, like Windows: a link to its download page (0.7.0) |
| MX Linux | stable | sha256 + GPG | SourceForge |
| NixOS | stable, rolling (unstable) | sha256 | no signature |
| Alpine Linux | stable | sha256 + GPG | latest-releases.yaml |
| Gentoo | rolling (weekly install images) | DIGESTS + GPG | |
| Rocky Linux | stable (10, 9) | CHECKSUM (signed) | |
| AlmaLinux | stable (10, 9) | CHECKSUM (signed) | |
| CentOS Stream | rolling (10, 9) | CHECKSUM | check: signature |
| Kali Linux | stable (quarterly), rolling (weekly) | SHA256SUMS + GPG | |
| Tails | stable | GPG | |
| Qubes OS | stable | sha256 + GPG | |

### Linux: Tools

| Entry | Checks | Notes |
|---|---|---|
| SystemRescue | sha256 + GPG | |
| GParted Live | checksums (signed) | SourceForge |
| Clonezilla Live | checksums (signed) | SourceForge |
| Rescuezilla | sha256 | GitHub releases |
| memtest86+ | check | memtest.org |

### Linux: Appliances

| Entry | Checks | Notes |
|---|---|---|
| Proxmox VE | sha256 | also Proxmox Backup Server? |
| TrueNAS Community Edition | sha256 | Linux based |
| XCP-ng | sha256 | |
| LibreELEC | sha256 | images per board (Generic x86, Raspberry Pi...) as editions |
| OSMC | MD5 only (shown as such) | images per device as editions |

### BSD: Distributions

| Entry | Channels | Checks | Notes |
|---|---|---|---|
| FreeBSD | stable (15.x, 14.x), testing (RCs), rolling (-CURRENT snapshots) | CHECKSUM.SHA256 | the signed checksums are in release announcements: check |
| OpenBSD | stable | SHA256 + signify | |
| NetBSD | stable (10.x, 9.x) | SHA512 | check: signature |
| GhostBSD | stable | sha256 | check |

### BSD: Appliances

| Entry | Checks | Notes |
|---|---|---|
| OPNsense | sha256 + OpenSSL signature | |
| pfSense CE | import only | only if a download page exists (0.7.0) |

### Left out on purpose

- **Slackware:** no release since 15.0 (2022), so it fails the 1-year rule.
- **Void Linux** (newest live images April 2025) and **DragonFly BSD** (6.4.2, May 2025): fail the
  1-year rule (December 2026; checked again December 10, 2026, still nothing newer). Looked at
  again at the quarterly review.
- **Ventoy and other USB writers:** they're tools for making USB sticks, not bootable images.
- **Hiren's BootCD PE and similar:** built by third parties from Windows.

## Ideas (not planned yet)

- Cloud and VM images, WSL images, container root filesystems, as extras when hoarding.
- Your own entries, added from a link.
- A mirror setting per entry.
- **Tools and Appliances as tabs of their own, with folders of their own** (asked for on
  December 11, 2026, while redesigning the web app's Catalogue and Follow pages): tabs Linux, BSD,
  Tools, Appliances, and `tools/` and `appliances/` beside `linux/` and `bsd/`. This replaces
  "an appliance goes in the tab of the system it's built on" (Tabs and sections). It changes the
  folder layout, so it's a minor version, and existing collections need their tool and appliance
  folders moved once (as Emu Tracker's `upgrade_layout`), for the command line and the web app.
- **Release tick boxes start unticked** (asked for on December 11, 2026, for the web app's
  Follow page; see its roadmap): following a system wouldn't pick its releases for you. The
  command line would match: `ostracker follow ubuntu` without `--line` would list the releases
  and ask for one, instead of following every current one.
- **A desktop app, possibly later** (moved out of 0.3.0 on December 10, 2026, for the web app):
  the design above, starting from Emu Tracker's `app/` at the time, and its packaging (deb, rpm,
  Arch, AppImage, Nix, Windows, macOS).
