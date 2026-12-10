# How the approved entries publish their images (survey of December 10, 2026)

Looked at for each entry: where the files are, how versions are found, the checksum, the
signature, and the newest release (for the 1-year rule). Used to plan the fetchers; once an
entry is in `definitions/os.json`, the list is the reference and its row here can go.

Fetcher kinds:
- **mirror**: version folders in a listing (exists).
- **mirror + file versions**: one folder (or a page) holding every version; the version comes
  from the file name. Also covers pages with download links (Manjaro, CachyOS, TrueNAS).
- **mirror + per-file checksums**: `<file>.sha256` / `.sha512` / `.CHECKSUM` beside each image,
  maybe with a signature over it (`.asc`, `.sig`, `.gpg`).
- **JSON**: a feed with names and SHA-256s.
- **redirect**: a "latest" link whose target names the version (NixOS).
- **sourceforge**, **github**: the hosts' file lists (both give checksums: SourceForge SHA-1 /
  MD5, GitHub SHA-256 digests).

"Clearsigned" = the checksum file carries its own signature inside. gpg reads these; sqv 1.1
doesn't, so OS Tracker splits them into text plus a detached signature first.

## Linux: Distributions

| Entry | Where | Versions | Checksum | Signature | Newest | Fetcher |
|---|---|---|---|---|---|---|
| Ubuntu | releases.ubuntu.com | folders `26.04/`, `26.04.1/` | SHA256SUMS | SHA256SUMS.gpg | 26.10, 26.04.1 | mirror |
| Kubuntu, Xubuntu, Lubuntu, Ubuntu MATE | cdimage.ubuntu.com/`<flavor>`/releases | folders, then `release/` | SHA256SUMS | SHA256SUMS.gpg | 26.10 (MATE has no 26.04) | mirror |
| openSUSE Leap | download.opensuse.org/distribution/leap | folders `16.0/` | `<file>.sha512` | `.sha512.asc` | 16.0 (16.1 folder exists) | mirror + per-file |
| openSUSE Tumbleweed | download.opensuse.org/tumbleweed/iso | `Snapshot20261208` in the name | `<file>.sha512` | `.sha512.asc` | 2026-12-08 | file versions + per-file |
| Linux Mint | a mirror Mint lists (mirrors.kernel.org/linuxmint) | folders `22.3/` | sha256sum.txt | sha256sum.txt.gpg | 22.3 | mirror |
| LMDE | same, `debian/` | `lmde-7` in the name | sha256sum.txt | sha256sum.txt.gpg | 7 | file versions |
| Manjaro | download page links (download.manjaro.org) | folders per edition and version | `<file>.sha256` | `<file>.sig` (the ISO) | 26.1.0 (Aug 2026) | page links + per-file |
| EndeavourOS | a mirror it lists | name (`Titan-Nova-2026.08.15`) | `<file>.sha512sum` | `<file>.sig` | 2026-08-15 | file versions + per-file |
| CachyOS | download page links (iso.cachyos.org) | folder `261123/` | `<file>.sha256` | `<file>.sig` | 2026-11-23 | page links + per-file |
| Pop!_OS | api.pop-os.org JSON | `build` | in the JSON | none | 24.04 build 20 | JSON |
| Zorin OS (Core) | mirrors (ibiblio) | folder `18/`, name `18.2` | on a help page only | none | 18.2 | page checksums (accepted, noted as its weak point) |
| elementary OS | download page, links with a time token | name | **none found** | none | 8.1 (Feb 2026) | import only (link to its page), 0.5.0 |
| MX Linux | SourceForge `/Final/<edition>/` | name `MX-25.3` | `<file>.sha256` | `.sha256.asc` | 25.3 | sourceforge + per-file |
| NixOS | channels.nixos.org `latest-...` | redirect target | `<file>.sha256` | none | 25.11 | redirect |
| Alpine Linux | latest-releases.yaml | in the YAML | sha256 in the YAML | `<file>.asc` | 3.25.0 (2026-12-03) | JSON (YAML) |
| Gentoo | distfiles.gentoo.org autobuilds | `latest-iso.txt` (clearsigned) | `.iso.DIGESTS` | clearsigned | 2026-12-06 | pointer file |
| Void Linux | repo-default.voidlinux.org/live | folder `20250401/` | sha256sum.txt | sha256sum.sig (signify) | **2025-04-01** | left out: fails the 1-year rule |
| Rocky Linux | download.rockylinux.org | folders `10.3/` | CHECKSUM | CHECKSUM.asc | 10.3 | mirror |
| AlmaLinux | repo.almalinux.org | folders | CHECKSUM | clearsigned | 10.3 | mirror (clearsigned) |
| CentOS Stream | mirror.stream.centos.org | `20261207.0` in the name | `<file>.SHA256SUM` | none | 2026-12-07 | file versions + per-file |
| Kali Linux | cdimage.kali.org | folders `kali-2026.3/`, `kali-weekly/` | SHA256SUMS | SHA256SUMS.gpg | 2026.3 | mirror |
| Tails | tails.net latest.json | in the JSON | sha256 in the JSON | `<file>.sig` | 7.19 | JSON |
| Qubes OS | the kernel.org mirror its download page links | `R4.3.2` in the name | `<file>.DIGESTS` | `<file>.asc` (the ISO; key per release) | 4.3.2 | file versions + per-file |

## Linux: Tools

| Entry | Where | Checksum | Signature | Newest | Fetcher |
|---|---|---|---|---|---|
| SystemRescue | SourceForge `/sysresccd-x86/<version>/` | `.sha256`, `.sha512` | `.asc` | 13.03 (Nov 2026) | sourceforge |
| GParted Live | SourceForge `/gparted-live-stable/<version>/` | SourceForge's SHA-1 / MD5 | checksums page on gparted.org (signed) | 1.8.1-6 (Aug 2026) | sourceforge |
| Clonezilla Live | SourceForge `/clonezilla_live_stable/<version>/` | SourceForge's SHA-1 / MD5 | CHECKSUMS.TXT (signed) on clonezilla.org | 3.3.5-7 (Dec 2026) | sourceforge |
| Rescuezilla | GitHub releases | GitHub digest | none | 2.6.2 (May 2026) | github |
| memtest86+ | GitHub releases (also memtest.org) | GitHub digest | none | 9.10 (Dec 2026) | github |

## Linux: Appliances

| Entry | Where | Checksum | Signature | Newest | Fetcher |
|---|---|---|---|---|---|
| Proxmox VE | enterprise.proxmox.com/iso | `<file>.sha256` | `<file>.asc` (the ISO) | 9.3-1 | file versions + per-file |
| TrueNAS CE | download page links (download.sys.truenas.net) | `<file>.sha256` | `<file>.gpg` | 25.10.8 | page links + per-file |
| XCP-ng | updates.xcp-ng.org/isos | SHA256SUMS | SHA256SUMS.asc | 8.3.0-20260806 | file versions |
| LibreELEC | releases.libreelec.tv/releases.json | sha256 in the JSON | none | (per board) | JSON |
| OSMC | download page (ftp.fau.de) | **MD5 only** | none | 2026-09-20 | accepted, shown as "MD5 only" |

## BSD

| Entry | Where | Versions | Checksum | Signature | Newest | Fetcher |
|---|---|---|---|---|---|---|
| OpenBSD | cdn.openbsd.org | folders `7.8/` (also `7.9/`, `8.0/`: check which are released) | SHA256 | SHA256.sig (signify) | | mirror + signify |
| NetBSD | cdn.netbsd.org | folders `NetBSD-11.1/` | MD5 / SHA512 in `images/` | none | 11.1, 10.x | mirror |
| DragonFly BSD | mirror-master.dragonflybsd.org | name `6.4.2` | md5.txt | none | **2025-05-09** | left out: fails the 1-year rule |
| GhostBSD | download.ghostbsd.org | name `26.3.R15.1p6` | `<file>.sha256` | none | 26.3 | file versions + per-file |
| OPNsense | pkg.opnsense.org/releases | folders `26.1/` | `-checksums-amd64.sha256` | `.sig` (openssl), key `OPNsense-26.1.pub` | 26.1.6 | mirror + openssl |
