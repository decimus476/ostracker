<p align="center">
  <img src="assets/logo.png" width="160" alt="OS Tracker logo: the letters OS with a download arrow, above the word tracker">
</p>

# OS Tracker

  DISCLAIMER: This tool was created with the assistance of AI. Specifically Claude Code.

> **OS Tracker is an archival tool, and only that.** It keeps a verified archive of operating
> system images (the current releases and the versions before them). It doesn't install,
> flash or set up anything.

OS Tracker downloads installation and live images of operating systems from their **official
download servers** as new versions come out, checks every file against the project's published
checksums and signatures, and keeps an archive of older versions. It covers Linux and BSD now;
macOS, Windows and open source mobile systems are planned.

It was made for people who keep a collection of OS images: a USB stick drawer, a home lab, a
Ventoy drive, a mirror of the releases you depend on. One command keeps every image you follow
current, and the last few versions stay around in case a new release breaks something.

> Every operating system here is third-party software under its own license; this project is
> not affiliated with any of them. OS Tracker only downloads from the places each project
> publishes its images.

**Status:** the command line for Linux and BSD (0.1) and a Docker image for servers and NAS
boxes (0.2) are out. A web app for the Docker image comes next; a desktop app may follow later.
See [docs/roadmap.md](docs/roadmap.md) for the plan.

---

## Contents

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Installing](#installing)
- [Using the command line](#using-the-command-line)
- [Where files are kept](#where-files-are-kept)
- [GitHub token](#github-token)
- [Supported systems](#supported-systems)
- [The list rules](#the-list-rules)
- [License](#license)

---

## What it does

- **Tracks 42 systems**: Linux distributions, BSDs, rescue and utility images (SystemRescue,
  GParted Live, Memtest86+...) and appliances (Proxmox VE, TrueNAS, OPNsense, LibreELEC...). The
  full list is [below](#supported-systems).
- **Follow what you use.** Pick the systems you want, and for each one its editions (Debian's
  net installer, Fedora KDE, Linux Mint Xfce...), its channels and its release lines.
- **Stable, testing and rolling channels**, where a project has them: Fedora's Beta and Rawhide,
  FreeBSD's release candidates and snapshots, Debian's weekly testing builds, NixOS unstable,
  Arch's monthly image.
- **The releases you choose.** Debian 13 and Debian 12, FreeBSD 15 and 14: each one is kept up
  to date until it reaches end of life (dates from [endoflife.date](https://endoflife.date) or
  from the list). Following a system starts with the releases it supports now; a new one is
  added when you ask (or always, with `--line all`). **Newest** (`--line newest`) follows only
  the newest release and moves on by itself once a new one has every edition you follow; the
  release it leaves keeps its files.
- **CPU types:** x86-64, ARM64 and RISC-V 64, for the systems that publish them. Board images
  (Raspberry Pi, Vero) are downloaded when you follow that board's edition.
- **Checks everything.** Each image is checked against the project's own checksum file, and
  that file's signature is checked against the project's signing key, which is stored in this
  repository with its fingerprint (never fetched from a key server while running). An image that
  fails its check is not kept.
- **Keeps old versions, if you like.** When a new version comes out, the one before moves to an
  `_archive` folder, and each release line keeps as many old versions as you choose. A new
  setup keeps none (only the newest version of each line); a line that reaches its end of life
  keeps its last release.
- **Rolling builds, at your pace.** A rolling system (Arch, Tumbleweed, Debian testing,
  snapshots) makes new images all the time; OS Tracker downloads a new one every build, weekly,
  monthly (the default) or quarterly.
- **Downloads safely.** Interrupted downloads resume. Files are written under a temporary name
  and only take their real name once checked. Two copies of OS Tracker never work on the same
  folder at once.
- **Verify later.** `ostracker verify` re-checks every file on disk. Each system's folder also
  gets a `checksums.sha256`, so a copy of your collection can be checked anywhere with
  `sha256sum -c checksums.sha256`, without OS Tracker.

---

## How it works

**Sources.** Each system has an entry in [definitions/os.json](definitions/os.json) that says
where its images are published: a download server's folders, the project's own release feed
(Fedora, Arch, Alpine, Pop!_OS, Tails...), SourceForge or GitHub. OS Tracker asks that source
for the newest version of each release line, and sorts the files into the entry's editions and
CPU types by their names. Nothing comes from unofficial mirrors.

**Mirrors.** Many projects publish their images on official mirrors around the world (Debian,
Ubuntu, Fedora, Arch, openSUSE, NetBSD, OpenBSD, SourceForge...). The list holds each one's official
mirrors with their country and location, plus the project's own server or redirect. How the
mirror is chosen is one setting for every system:

- **Official** (the default): each project's own address, as always.
- **Region**: the fastest mirror in a region you choose (Europe, North America...).
- **GeoIP** and **Time zone**: the fastest mirror near you, found from your internet address,
  or from your time zone without sending anything anywhere.
- **Manual**: you pick a mirror per system (`ostracker mirror debian ftp.fau.de`, or Mirrors on
  the web app's Follow page). A system without a pick uses the official server.

The automatic choices time a few candidates and the official server, use the fastest, and
remember it for a week. Only images come from a mirror: checksum files and signatures always
come from the official server, so a mirror can't slip in a changed file. If a download fails,
or its copy doesn't match, that one file comes from the fastest other server your choice
allows (the official server only if it's the fastest). You can also set a **minimum download
speed** (`ostracker mirror slow 2` for 2 MB/s): a download that stays below it for 30 seconds
moves to the fastest other server and carries on where it stopped. If none is fast enough after
3 tries, it finishes from the fastest one it found: a slow server never stops a download.
Your choice stays, and every switch is written to the log.

**Checks.** The checksum file and its signature come from the project's own servers. The
signature is checked with `sqv` or `gpg` (or `signify` for OpenBSD, `openssl` for OPNsense),
using only the key stored in the list for that system. If none of those programs is installed,
the file is still checked against its checksum and the signature is noted as "not checked".
A few projects publish no signature, or only an MD5 checksum (OSMC): the list says so, and so
does OS Tracker. An image with no published checksum at all isn't downloaded, with one
exception: SteamOS, which Valve publishes without any checksum. It's marked **NOT VERIFIED**,
following it asks first, and its SHA-256 is recorded at download so `verify` can still catch
damage later.

**Your download folder.** You choose one folder. Inside it, each kind of system has a folder,
then each system, then each release line:

```
<your download folder>/
  linux/
    debian/
      manifest.json            what OS Tracker saved here: version and checksum of each file
      checksums.sha256         the current files, for sha256sum -c
      13/
        debian-13.8.0-amd64-netinst.iso
        SHA256SUMS
        SHA256SUMS.sign
        _archive/
          13.7.0/              the version before, with its own checksum files
      12/ ...
      rolling/                 Debian's weekly testing builds, if you follow them
    fedora/ ...
  bsd/
    freebsd/ ...
  ostracker.log                what each run downloaded, archived or deleted
  .ostracker.lock              stops two copies of OS Tracker updating at once
```

Each kind (`linux`, `bsd`) can have a folder of its own instead, for example on another drive:
`ostracker folder --kind bsd /mnt/big/bsd`.

**Updates.** A new version is downloaded and checked first. Only then does the old one move to
`_archive/`. If a download fails, the version you have stays as it is. When a release line
reaches end of life, its files move to its archive.

**The list is checked weekly.** A GitHub workflow looks at every entry each Monday (without
downloading images): whether its source still answers, whether its signatures still check out,
and whether it has gone quiet. Problems go into the "List health" issue.

---

## Installing

OS Tracker needs **Python 3.10 or newer** and nothing else from Python. To check signatures,
install **`sqv`** (or `gpg`); for OpenBSD also **`signify`** (`signify-openbsd` on Debian and
Ubuntu); for OPNsense **`openssl`** (usually already there).

### From source

```
git clone https://github.com/decimus476/ostracker.git
cd ostracker
python3 ostracker.py --help
```

On Debian or Ubuntu, the signature programs are `sudo apt install sqv signify-openbsd`.
On Fedora, `sudo dnf install sequoia-sqv`.

### NixOS / Nix

The repository is a flake. The package includes `sqv`, `gpg`, `signify` and `openssl`.

```
nix run github:decimus476/ostracker -- --help
```

or add it to your system (a flake-based NixOS configuration):

```nix
# flake.nix
inputs.ostracker.url = "github:decimus476/ostracker";

# configuration.nix (with inputs passed in)
environment.systemPackages = [ inputs.ostracker.packages.${pkgs.system}.default ];
```

There's also an overlay (`overlays.default`) that adds `pkgs.ostracker`, and `nix develop` gives
a shell for working on the code.

### Docker (servers, NAS boxes, Unraid)

The image `ghcr.io/decimus476/ostracker` (x86-64 and ARM64, every signature checker included)
runs the command line on a schedule: it downloads what's new and stops.

```
docker run --rm -v /path/to/collection:/data -v /path/to/config:/config \
    -e PUID=1000 -e PGID=1000 ghcr.io/decimus476/ostracker follow debian
docker run --rm -v /path/to/collection:/data -v /path/to/config:/config \
    -e PUID=1000 -e PGID=1000 ghcr.io/decimus476/ostracker
```

The first line chooses what to follow, the second is the scheduled run. Unraid (a template),
Docker Compose and cron are covered in [packaging/docker/README.md](packaging/docker/README.md).

---

## Using the command line

A first session:

```
ostracker folder ~/OS-images                      # where images go
ostracker list                                    # every system, and what you follow
ostracker explain debian --all                    # Debian's channels, editions and current files
ostracker follow debian --edition netinst --edition live-kde
ostracker explain debian                          # what an update would download
ostracker update                                  # download it
```

`explain` shows what an update would do, without downloading anything:

```
Debian (debian)
  13 (stable): 13.8.0, supported until 2030-06-30
    [download] debian-13.8.0-amd64-netinst.iso  (netinst, x86-64, size unknown; checksum file, signature)
    [download] debian-live-13.8.0-amd64-kde.iso  (live-kde, x86-64, size unknown; checksum file, signature)
  12 (stable): 12.15.0, supported until 2028-06-30
    [download] debian-12.15.0-amd64-netinst.iso  (netinst, x86-64, size unknown; checksum file, signature)
    [download] debian-live-12.15.0-amd64-kde.iso  (live-kde, x86-64, size unknown; checksum file, signature)
```

From source, write `python3 ostracker.py` where these examples say `ostracker`.

| Command | What it does |
|---|---|
| `folder [PATH]` | Show or set the main download folder. `--kind bsd PATH` gives a kind a folder of its own (`--move` moves what's there, `--default` puts it back). |
| `cpu [TYPE ...]` | Show or set the CPU types to download: `x86-64` (the default), `arm64`, `riscv64`. |
| `list` | Every system in the list, by kind and section, marking the ones you follow. |
| `follow ID` | Follow a system, or change how: `--edition` (repeat for more), `--channel stable`/`testing`/`rolling` (repeat), `--line 13` (follow that release too; repeat), `--drop-line 12` (stop following it), `--line newest` (the newest release, moving on by itself once a new one has every edition you follow; the one it leaves keeps its files). A system with end-of-life dates (Ubuntu, Debian, Fedora...) asks which of its supported releases to follow, Newest included (in a script, name them with `--line`); new releases aren't followed until you add them with `--line`, or `--line all` for every supported release, new ones too. A NOT VERIFIED system (SteamOS) asks first; `--yes` skips that. Others follow their newest release. Without options: its main edition, on its first channel. |
| `unfollow ID` | Stop following a system. Its files stay. |
| `explain [ID ...] [--all]` | What an update would download, and why. `--all`: every channel and edition the system has, followed or not. |
| `update [ID ...]` | Download what's new for the systems you follow (or only those named). `--dry-run` only says what it would do. |
| `keep [ID/LINE N]` | How many old versions a release line keeps (`ostracker keep debian/13 3`; `all` keeps every one; `default` goes back to the default). Without arguments: the keep settings. |
| `keep ID N` | How many old versions each release line of a system keeps, unless the line has a count of its own (`ostracker keep ubuntu 2`; new releases get it too; `default` removes it). |
| `keep default N` | How many old versions a line without a count of its own keeps: `0` (keep none, a new setup's choice), a number, or `all`. A setup from before 0.3.0 keeps `all` until you change it. |
| `keep ended yes\|no` | Whether a release line past its end of life keeps its last files (`yes`, the default) or follows the keep count like any other line (with `0`, its files are deleted). |
| `mirror mode MODE` | How mirrors are chosen, for every system: `official` (the default), `region CONTINENT` (`EU`, `NA`, `SA`, `AS`, `OC` or `AF`), `geoip`, `timezone` or `manual`. Without a mode: the one in use. |
| `mirror slow MB/s\|off` | Switch servers when a download stays below this speed for 30 seconds (`ostracker mirror slow 2`). Without a value: the setting and your recent download speed. Choose well below your connection's speed. |
| `mirror [ID]` | Without an ID: the systems with mirrors and what each uses now. With one: its mirrors by continent (yours first), fastest first, with their countries. `--test` measures every one of them now. |
| `mirror ID HOST\|official` | Your pick for a system (`ostracker mirror debian ftp.fau.de`), used in manual mode. |
| `frequency ID WHEN` | How often a new rolling build is downloaded: `every`, `weekly`, `monthly` (the default) or `quarterly`. |
| `verify [ID ...]` | Re-check every downloaded file against the checksum recorded when it was downloaded. |
| `trim [ID ...]` | Apply the keep counts to the old versions now (`--dry-run` to see first). |
| `delete ID [PATH ...]` | List a system's files, or delete some (`PATH` as the listing shows it) or all of them (`--all`), old versions too. |

`update`, `verify`, `trim` and `delete` take `--dir DIR` to work on another folder for one run.

To keep your collection current, run `ostracker update` on a schedule, for example with a
systemd timer or cron:

```
0 4 * * *  ostracker update --no-progress
```

---

## Where files are kept

- **Settings:** `settings.json` in `~/.config/ostracker/` (or `$XDG_CONFIG_HOME/ostracker/`):
  your download folder, what you follow, CPU types, keep counts and frequencies. The commands
  above change it; you can also edit it by hand.
- **Cache:** `~/.cache/ostracker/`: end-of-life dates from endoflife.date (refreshed daily),
  where you are (`location.json`, a week), the mirror chosen per system (`mirrors.json`, a week)
  the mirrors' measured speeds (`mirror_speeds.json`) and your last downloads' speeds
  (`download_speeds.json`).
- **GeoIP:** only in `geoip` mode, OS Tracker asks ipinfo.io (or ipapi.co if that fails) where your
  public internet address is, about once a week, and uses only the rough place it answers
  with. Those services see your address, as any website does. If you'd rather not, use
  `ostracker mirror mode timezone` (your system's time zone, nothing sent), `region` or `manual`.
- **Your images:** only in the download folder you chose.

---

## GitHub token

Two systems publish their images as GitHub releases (Rescuezilla and Memtest86+). GitHub allows
60 requests an hour without a token, which is plenty for normal use. If you hit the limit, make a
token (github.com > Settings > Developer settings > Personal access tokens > Fine-grained tokens,
with read-only access to public repositories) and paste it into `github_token.txt` in the
settings folder, or set `OSTRACKER_GITHUB_TOKEN`.

---

## Supported systems

**Signed** means the checksum file (or image) carries a signature that OS Tracker checks against
the project's key. The others are checked against their published checksums only, because the
project publishes no signature to check.

### Linux: Distributions

| System | Channels | CPU types | Signed |
|---|---|---|---|
| AlmaLinux | stable | x86-64, ARM64 | yes |
| Alpine Linux | stable | x86-64, ARM64, RISC-V | yes |
| Arch Linux | rolling | x86-64 | yes |
| CachyOS | rolling | x86-64 | yes |
| CentOS Stream | rolling | x86-64, ARM64 | no |
| Bazzite | stable | x86-64 | yes |
| Debian | stable, rolling (weekly testing builds) | x86-64, ARM64, RISC-V | yes |
| EndeavourOS | stable | x86-64 | yes |
| Fedora | stable, testing (Beta), rolling (Rawhide) | x86-64, ARM64 | yes (Rawhide: no) |
| Fedora Silverblue | stable, testing (Beta), rolling (Rawhide) | x86-64, ARM64 | yes (Rawhide: no) |
| Gentoo | rolling | x86-64, ARM64 | yes |
| Kali Linux | stable, rolling (weekly) | x86-64, ARM64 | yes |
| Kubuntu | stable | x86-64 | yes |
| Linux Mint | stable | x86-64 | yes |
| LMDE (Linux Mint Debian Edition) | stable | x86-64 | yes |
| Lubuntu | stable | x86-64 | yes |
| Manjaro | stable | x86-64 | yes |
| MX Linux | stable | x86-64 | yes |
| NixOS | stable, rolling (unstable) | x86-64, ARM64 | no |
| openSUSE Leap | stable | x86-64, ARM64 | yes |
| openSUSE Tumbleweed | rolling | x86-64 | yes |
| Pop!_OS | stable | x86-64, ARM64 | no |
| Qubes OS | stable | x86-64 | yes |
| Rocky Linux | stable | x86-64, ARM64 | yes |
| SteamOS (Steam Deck recovery image) | stable | x86-64 | **NOT VERIFIED** (no checksum published) |
| Tails | stable | x86-64 | yes |
| Ubuntu | stable | x86-64 | yes |
| Ubuntu MATE | stable | x86-64 | yes |
| Xubuntu | stable | x86-64 | yes |
| Zorin OS | stable | x86-64 | no |

### Linux: Tools

| System | Channels | CPU types | Signed |
|---|---|---|---|
| Clonezilla Live | stable | x86-64 | yes |
| GParted Live | stable | x86-64 | yes |
| Memtest86+ | stable | x86-64 | no |
| Rescuezilla | stable | x86-64 | no |
| SystemRescue | stable | x86-64 | yes |

### Linux: Appliances

| System | Channels | CPU types | Signed |
|---|---|---|---|
| LibreELEC | stable, testing | x86-64, ARM64, boards | no |
| OSMC | stable | boards | no (MD5 only) |
| Proxmox VE | stable | x86-64 | yes |
| TrueNAS Community Edition | stable | x86-64 | yes |
| XCP-ng | stable | x86-64 | yes |

### BSD

| System | Section | Channels | CPU types | Signed |
|---|---|---|---|---|
| FreeBSD | Distributions | stable, testing (BETA/RC), rolling (snapshots) | x86-64, ARM64, RISC-V | no |
| GhostBSD | Distributions | stable | x86-64 | no |
| NetBSD | Distributions | stable | x86-64 | no |
| OpenBSD | Distributions | stable | x86-64, ARM64 | yes (signify) |
| OPNsense | Appliances | stable | x86-64 | yes (openssl) |

---

## The list rules

- **Added:** systems with official installable images, a release (or snapshot) in the last year,
  that are operating systems or fit Tools / Appliances. Not unofficial respins.
- **Its own name means its own entry:** Kubuntu and Xubuntu are separate entries; Linux Mint
  Cinnamon / MATE / Xfce are editions of one.
- **QUIET:** no release or snapshot in a year. Quiet and end-of-life entries are reviewed every
  quarter.
- **Retired:** when the source is gone, archived or taken down. Files you already have stay.
- **Signing keys** live in [definitions/keys/](definitions/keys/), with their fingerprints in
  the list. A changed key shows up in the weekly check and is reviewed by hand.

Missing a system? Open an issue with its official download page.

---

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
