# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Fetchers: one per way projects publish their images (FETCHERS). Each finds the releases of
one channel of one entry and returns a Release per release line.

    fetch(entry_id, entry, channel, want) -> [Release]

`want` (a Want) says which CPU types to look for and which release lines are still supported,
so a fetcher only reads the listings it needs. Files are kept only when they match one of the
entry's editions (sorting.edition_of).

Sources:
    mirror     a download server's listings or a download page: versions from folder names
               (Debian, FreeBSD...), file names (Tumbleweed, LMDE...) or page links (Manjaro...);
               a checksum file per folder or per image
    archlinux  Arch's release feed (JSON): one ISO a month, signed by a release engineer
    fedora     Fedora's releases.json: every image of every current release, with its SHA-256
    popos      System76's build API (Pop!_OS)
    alpine     Alpine's latest-releases.yaml, per branch
    tails      Tails' latest.json
    libreelec  LibreELEC's releases.json (an image per device)
    dated      folders whose files keep one name from build to build (Debian's weekly builds):
               the checksum file's date is the version
    sourceforge  a SourceForge project's file feed (RSS: every file, its size and MD5); the
               project's own checksum files where it has them
    github     a GitHub repository's releases, with GitHub's SHA-256 for each file
    gentoo     Gentoo's latest-iso.txt per CPU type (its weekly builds), a clearsigned .sha256 per image
    redirect   a "latest" link per line, edition and CPU type, whose target names the version (NixOS)
    fixed      files at addresses that never change (Bazzite): the build date is the version
"""
import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
import urllib.error
import urllib.parse
from dataclasses import dataclass, field


@dataclass
class Want:
    cpus: list = field(default_factory=lambda: ["x86-64"])      # OS Tracker's CPU names
    line_ok: object = None        # function (line, version) -> bool: is this line supported?
    editions: object = None       # the editions followed (a set), for fetchers that ask more per
                                  # edition (Fedora's folder listings); None = all

    def supported(self, line, version):
        return True if self.line_ok is None else self.line_ok(line, version)


class SourceError(RuntimeError):
    """A source answered, but not with what the list says it should (moved, renamed...)."""


_PRE = {"alpha": -3, "beta": -2, "rc": -1}


def version_key(version):
    """A sort key for version labels: 13.10.0 after 13.9.0, 2026.12.01 after 2026.11.01, and
    15.2-RC1 after 15.2-BETA3 (alpha, beta and rc count as -3, -2 and -1)."""
    return [_PRE[t] if t in _PRE else int(t)
            for t in re.findall(r"\d+|(?<![a-z])(?:alpha|beta|rc)(?=\d|[^a-z]|$)", version.lower())]


def _fill(template, regex=False, **values):
    """A template with {version}, {cpu}, {index}... filled in (escaped for a pattern if regex)."""
    if regex:
        values = {k: re.escape(v) for k, v in values.items()}
    return template.format(**values)


def listing(url):
    """The names linked from a server's folder listing (files and folders/), in order, or [] if
    the folder doesn't exist. Links elsewhere (parent, sorting, other sites) are left out."""
    try:
        text = _net.get_text(url)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return []
        raise
    names = []
    for href in re.findall(r'href="([^"]+)"', text):
        href = urllib.parse.unquote(href.split("?", 1)[0])
        while href.startswith("./"):              # some servers write ./name (openSUSE)
            href = href[2:]
        if not href or href.startswith(("/", "#", "..", ".")) or ":" in href.split("/", 1)[0]:
            continue
        if href.count("/") > 1 or (href.count("/") == 1 and not href.endswith("/")):
            continue
        if href not in names:
            names.append(href)
    return names


def _src_cpu(entry, cpu):
    """The source's name for one of OS Tracker's CPU types ("x86-64" -> "amd64"), or None."""
    return entry.get("cpu", {}).get(cpu)


# --------------------------------------------------------------------------
# mirror: a download server's folders, or a download page
#   "versions":   where versions are found, a list of
#                 {"index": "https://.../", "match": "^(\\d+\\.\\d+)/$", "from": "folders"}
#                 "from" is "folders" (the default: version folders in a listing), "files"
#                 (files in a listing, the version in their names: every version in one folder)
#                 or "links" (links on a web page, matched against the whole address). The
#                 (group) in "match" is the version (several groups are joined with -: FreeBSD's
#                 snapshots, 15.2-STABLE + 20261203 = 15.2-STABLE-20261203); "match" may use {cpu}.
#                 "in" (with "files"): a pattern for folders of the index to look in instead
#                 (FreeBSD's "^(\\d+\\.\\d+)/$": each version folder holds several RCs)
#   "line":       pattern for the release line in a version ("^(\\d+)\\."); without one, every
#                 version is in one line named after the channel ("stable", "rolling"), so a new
#                 version moves the one before it to the archive
#   "folders":    for "folders": where the files are, ["{index}{version}/{cpu}/iso-cd/", ...]
#   "files":      optional pattern every file must match ("-{cpu}-")
#   "checksums":  the checksum file: one per folder ("SHA256SUMS") or one per file
#                 ("{file}.sha256", or "{base}": the file's name without its edition's match,
#                 FreeBSD's CHECKSUM.SHA256-{base}); or a list to try in order (["{file}.sha512", "{file}.sha256"],
#                 with "signature" a list in the same order)
#   "signature":  its signature ("SHA256SUMS.sign", "{file}.sha256.asc"), if signed
#   "signs":      what the signature covers: "checksums" (the default) or "file" (the image);
#                 "inline" (and no "signature"): the checksum file is clearsigned
# --------------------------------------------------------------------------
def cpu_in_name(entry, release):
    """Files are saved as <line>/<name>, so in an entry with more than one CPU type a file whose
    name doesn't say which it's for (OpenBSD's cd80.iso, in amd64/ and arm64/) is saved with its
    CPU type added: cd80-amd64.iso. Decided by the entry, not by the CPU types followed, so
    following another one later doesn't rename what's on disk. Its published name is kept."""
    if len(entry.get("cpu", {})) < 2:
        return
    for a in release.assets:
        src = _src_cpu(entry, a.cpu)
        if not src or a.published or re.search(r"(?<![a-z0-9])" + re.escape(src) + r"(?![a-z0-9])", a.name, re.I):
            continue
        stem, dot, ext = a.name.partition(".")
        a.published, a.name = a.name, f"{stem}-{src}{dot}{ext}"


def _match(spec_v, entry, want):
    """[(compiled pattern, cpu or None)] for a versions item: one per CPU type when it uses {cpu}."""
    if "{cpu}" not in spec_v["match"]:
        return [(re.compile(spec_v["match"]), None)]
    return [(re.compile(_fill(spec_v["match"], regex=True, cpu=_src_cpu(entry, c))), c)
            for c in want.cpus if _src_cpu(entry, c)]


def page_links(url):
    """Every link on a web page that uses the page's own scheme (https: the list allows no other),
    as a whole address, in order."""
    text = _net.get_text(url)
    scheme = url.split(":", 1)[0] + "://"
    out = []
    for href in re.findall(r'href="([^"]+)"', text):
        link = urllib.parse.urljoin(url, href.replace("&amp;", "&"))
        if link.startswith(scheme) and link not in out:
            out.append(link)
    return out


def _cpu_of(entry, name, cpu, want):
    """The CPU type a file is for: the one its pattern named, else the one whose source name is in
    the file name, else the entry's only CPU type. None if it isn't one that's wanted."""
    if cpu:
        return cpu
    named = [c for c in want.cpus if _src_cpu(entry, c)
             and re.search(r"(?<![a-z0-9])" + re.escape(_src_cpu(entry, c)) + r"(?![a-z0-9])", name, re.I)]
    if named:
        return named[0]
    only = list(entry.get("cpu", {}))
    return only[0] if len(only) == 1 and only[0] in want.cpus else None


def fetch_mirror(eid, entry, channel, spec, want):
    """Versions items with "editions" of their own (CachyOS Handheld: its own folder, its own
    release dates) are found apart: each edition's newest files come from its own folders, and
    are added to the release line of the rest."""
    groups = {}
    for v in spec["versions"]:
        groups.setdefault(tuple(v.get("editions") or ()), []).append(v)
    claimed = {ed for g in groups for ed in g}
    merged = {}
    for group, items in sorted(groups.items(), key=lambda kv: bool(kv[0])):    # the rest first
        for r in _mirror_releases(entry, channel, spec, want, items):
            r.assets = [a for a in r.assets if (a.edition in group if group else a.edition not in claimed)]
            if not r.assets:
                continue
            base = merged.get((r.line, r.channel))
            if base is None:
                merged[(r.line, r.channel)] = r
                continue
            for a in base.assets:                 # each file keeps its own group's version
                a.version = a.version or base.version
            for a in r.assets:
                a.version = a.version or r.version
            base.assets += r.assets
            base.key += "+" + r.key
            if version_key(r.version) > version_key(base.version):   # the line's newest build
                base.version = r.version
    return list(merged.values())


def _mirror_releases(entry, channel, spec, want, items):
    found = {}                     # version -> (index, None) for folders, (index, [(url, cpu)]) for files
    for v in items:
        how = v.get("from", "folders")
        if how == "files" and v.get("in"):
            indexes = [v["index"] + n for n in listing(v["index"]) if re.match(v["in"], n)]
        else:
            indexes = [v["index"]]
        for index in indexes:
            names = page_links(index) if how == "links" else listing(index)
            for pattern, cpu in _match(v, entry, want):
                for name in names:
                    m = pattern.search(name) if how == "links" else pattern.match(name)
                    if not m:
                        continue
                    version = "-".join(g for g in m.groups() if g)
                    if how == "folders":
                        found[version] = (index, None)
                    else:
                        url = name if how == "links" else index + name
                        found.setdefault(version, (index, []))[1].append((url, cpu))

    def assets_of(version):
        index, files = found[version]
        if files is None:
            return _folder_assets(entry, spec, index, version, want)
        return _file_assets(entry, spec, version, files, want)
    return _releases(found, assets_of, spec, channel, want)


def _releases(versions, assets_of, spec, channel, want):
    """A Release per release line from the versions found: the newest version with files, an
    edition it doesn't have (a folder still being filled, or a respin of one image: Ubuntu
    24.04.5.1) coming from the version before. assets_of(version) -> [Asset]."""
    lines = {}
    for version in versions:
        if "line" in spec:
            m = re.match(spec["line"], version)
            if not m:
                continue
            line = m.group(1)
        else:
            line = channel
        lines.setdefault(line, []).append(version)
    out = []
    for line, vs in sorted(lines.items(), key=lambda kv: version_key(kv[0]), reverse=True):
        vs.sort(key=version_key, reverse=True)
        if not want.supported(line, vs[0]):
            continue
        release = None
        for version in vs[:2]:
            assets = assets_of(version)
            if not assets:
                continue
            if release is None:
                release = _model.Release(version, version, assets, line=line, channel=channel)
                continue
            have = {(a.edition, a.cpu) for a in release.assets}
            for a in assets:
                if (a.edition, a.cpu) not in have:
                    a.version = version
                    release.assets.append(a)
        if release:
            out.append(release)
    return out


def _asset(entry, spec, url, cpu, vals, names):
    """The Asset for one file, or None if it's no edition. `names`: the folder's listing, to check
    that its checksum file and signature exist (None: a page, so not known until they're fetched)."""
    folder, name = url.rsplit("/", 1)
    folder += "/"
    ed = _sorting.edition_of(entry, name)
    if ed is None:
        return None
    vals = dict(vals, file=name, stem=name.split(".", 1)[0],    # stem: OSMC's <name>.md5 for <name>.img.gz
                base=re.sub(ed["match"], "", name, count=1))

    def there(n):              # a whole link (the project's own site): not in the listing
        return bool(n) and (names is None or n in names or "://" in n)
    # "checksums" (and "signature" with it) may name several files to try, in order
    sums_list = _listed(spec.get("checksums", ""))
    sig_list = _listed(spec.get("signature", ""))
    i = next((i for i, t in enumerate(sums_list) if there(_fill(t, **vals))), 0)
    sums = _fill(sums_list[i], **vals)
    sig = _fill(sig_list[min(i, len(sig_list) - 1)], **vals) if spec.get("signature") else ""
    return _model.Asset(name, url, edition=ed["id"], cpu=cpu, kind=ed["kind"],
                        checksums=urllib.parse.urljoin(folder, sums) if there(sums) else "",
                        signature=urllib.parse.urljoin(folder, sig) if there(sig) else "",
                        signs=spec.get("signs", "checksums") if sig or spec.get("signs") == "inline" else "checksums",
                        folder=folder.rstrip("/").rsplit("/", 1)[-1])


def _listed(value):
    return value if isinstance(value, list) else [value]


def _folder_assets(entry, spec, index, version, want):
    assets = []
    for cpu in want.cpus:
        src = _src_cpu(entry, cpu)
        if not src:
            continue
        vals = {"index": index, "version": version, "cpu": src}
        files_re = _fill(spec["files"], regex=True, **vals) if spec.get("files") else ""
        for template in spec["folders"]:
            folder = _fill(template, **vals)
            names = listing(folder)
            for name in names:
                if name.endswith("/") or (files_re and not re.search(files_re, name)):
                    continue
                # A folder shared by every CPU type ({cpu} in neither the folder nor the files
                # pattern): the file's own name says which it's for
                shared = "{cpu}" not in template and "{cpu}" not in spec.get("files", "")
                if shared and _cpu_of(entry, name, None, want) != cpu:
                    continue
                a = _asset(entry, spec, folder + name, cpu, vals, names)
                if a:
                    assets.append(a)
    return _newest_each(assets)


def _newest_each(assets):
    """One file per edition and CPU type: when a folder holds several builds of one (Rocky's
    boot image rebuilt a week later), the newest by the numbers in its name. Each URL once."""
    best = {}
    for a in assets:
        k = (a.edition, a.cpu)
        if k not in best or version_key(a.name) > version_key(best[k].name):
            best[k] = a
    return [a for a in assets if best[(a.edition, a.cpu)] is a]


def _file_assets(entry, spec, version, files, want):
    assets = []
    listings = {}
    for url, cpu in files:
        cpu = _cpu_of(entry, url.rsplit("/", 1)[-1], cpu, want)
        if cpu is None:
            continue
        folder = url.rsplit("/", 1)[0] + "/"
        vals = {"index": folder, "version": version, "cpu": _src_cpu(entry, cpu) or ""}
        if spec.get("files") and not re.search(_fill(spec["files"], regex=True, **vals), url.rsplit("/", 1)[-1]):
            continue
        if folder not in listings:          # to check the checksum files exist (a page: can't)
            listings[folder] = None if spec["versions"][0].get("from") == "links" else listing(folder)
        a = _asset(entry, spec, url, cpu, vals, listings[folder])
        if a and all(a.url != b.url for b in assets):
            assets.append(a)
    return _newest_each(assets)


# --------------------------------------------------------------------------
# archlinux: https://archlinux.org/releng/releases/json/
#   "feed": the JSON, "mirror": where /iso/<version>/... is downloaded from
# --------------------------------------------------------------------------
def fetch_archlinux(eid, entry, channel, spec, want):
    if not _src_cpu(entry, "x86-64") or "x86-64" not in want.cpus:
        return []
    data = _net.get_json(spec["feed"])
    rel = next((r for r in data.get("releases", []) if str(r.get("available")) == "True"
                and r.get("iso_url") and r.get("sha256_sum")), None)
    if rel is None:
        raise SourceError("the feed lists no available release")
    pinned = [_keys.normal(fp) for fp in (entry.get("keys") or {}).get("fingerprints", [])]
    signer = _keys.normal(rel.get("pgp_fingerprint") or "")
    if pinned and signer not in pinned:
        raise SourceError(f"release {rel['version']} is signed by key {signer}, which the list doesn't pin: "
                          f"check the new release engineer's key before adding it")
    name = rel["iso_url"].rsplit("/", 1)[-1]
    ed = _sorting.edition_of(entry, name)
    if ed is None:
        raise SourceError(f"{name} matches none of the editions")
    url = spec["mirror"].rstrip("/") + rel["iso_url"]
    asset = _model.Asset(name, url, digest="sha256:" + rel["sha256_sum"], sig=rel["sha256_sum"],
                         edition=ed["id"], cpu="x86-64", kind=ed["kind"],
                         signature=url + ".sig", signs="file")
    return [_model.Release(rel["version"], rel["version"] + ":" + rel["sha256_sum"], [asset],
                           date=rel.get("release_date") or "", line="rolling", channel=channel,
                           url=f"https://archlinux.org/releng/releases/{rel['version']}/")]


# --------------------------------------------------------------------------
# fedora: https://fedoraproject.org/releases.json
#   [{"version": "45" | "45 Beta", "arch": "x86_64", "link": ..., "sha256": ..., "size": ...}]
#   stable: the numbered releases (one line each); testing: a Beta newer than every release
# --------------------------------------------------------------------------
FEDORA_MASTER = "https://dl.fedoraproject.org/pub/"     # folder listings (the download links' host redirects)


def _fedora_folder(link, cache):
    """The listing of an image's folder on Fedora's master server (once per folder per run)."""
    folder = link.rsplit("/", 1)[0] + "/"
    path = folder.split("/pub/", 1)[1] if "/pub/" in folder else None
    if path is None:
        return folder, None, []
    if folder not in cache:
        cache[folder] = listing(FEDORA_MASTER + path)
    return folder, FEDORA_MASTER + path, cache[folder]


def _fedora_rawhide(entry, channel, spec, want, data):
    """Rawhide (the rolling channel): the same folders as the newest release's, under
    "rawhide" (.../development/rawhide/Workstation/x86_64/iso/), each with its compose's images
    and a CHECKSUM, read from Fedora's own server (nightly composes aren't signed). The compose ID
    (20261210.n.0) is the version."""
    stable = [d for d in data if re.fullmatch(r"\d+", str(d.get("version")))]
    if not stable:
        raise SourceError("releases.json has no release to take Rawhide's folders from")
    newest = max(int(d["version"]) for d in stable)
    cpus = {_src_cpu(entry, c): c for c in want.cpus if _src_cpu(entry, c)}
    wanted = {}                                   # Rawhide folder path -> [(edition, cpu)]
    for d in stable:
        if int(d["version"]) != newest or d.get("arch") not in cpus:
            continue
        ed = _sorting.edition_of(entry, d.get("link", "").rsplit("/", 1)[-1])
        if ed is None or (want.editions is not None and ed["id"] not in want.editions):
            continue
        m = re.search(r"/releases/\d+/(.+/)[^/]+$", d["link"])
        if m:
            wanted.setdefault(m.group(1), []).append((ed, cpus[d["arch"]]))
    assets, folders = [], {}
    for path, eds in sorted(wanted.items()):
        folder = spec["rawhide"] + path
        _, master, names = _fedora_folder(folder + "x", folders)
        sums = [n for n in names if n.endswith("-CHECKSUM")]
        for ed, cpu in eds:
            there = sorted((n for n in names if _sorting.edition_of(entry, n) is ed and not n.endswith("CHECKSUM")),
                           key=version_key)
            if not there or len(sums) != 1:
                continue
            m = re.search(r"Rawhide-(\d{8}\.\w+\.\d+)", there[-1])
            a = _model.Asset(there[-1], folder + there[-1], edition=ed["id"], cpu=cpu, kind=ed["kind"],
                             checksums=master + sums[0], sig=there[-1],
                             version=m.group(1) if m else "")
            assets.append(a)
    if not assets:
        return []
    version = max((a.version for a in assets), key=version_key)
    return [_model.Release(version, ",".join(sorted(a.name for a in assets)), assets, line=channel, channel=channel)]


def fetch_fedora(eid, entry, channel, spec, want):
    data = _net.get_json(spec["feed"])
    if not isinstance(data, list):
        raise SourceError("releases.json isn't a list")
    if channel == "rolling":
        return _fedora_rawhide(entry, channel, spec, want, data)
    stable = sorted({d["version"] for d in data if re.fullmatch(r"\d+", str(d.get("version")))},
                    key=int, reverse=True)
    if channel == "testing":
        newest = int(stable[0]) if stable else 0
        candidates = sorted({d["version"] for d in data if re.fullmatch(r"\d+ \w+", str(d.get("version")))
                             and int(d["version"].split()[0]) > newest}, key=version_key, reverse=True)
        versions = [(v, "testing") for v in candidates[:1]]
    else:
        versions = [(v, v) for v in stable]
    cpus = {_src_cpu(entry, c): c for c in want.cpus if _src_cpu(entry, c)}
    out, folders = [], {}
    for version, line in versions:
        if line != "testing" and not want.supported(line, version):
            continue
        assets = []
        for d in data:
            if d.get("version") != version or d.get("arch") not in cpus:
                continue
            link = d.get("link", "")
            name = link.rsplit("/", 1)[-1]
            ed = _sorting.edition_of(entry, name)
            if ed is None or not link.startswith("https://") or not re.fullmatch(r"[0-9a-f]{64}", d.get("sha256", "")):
                continue
            a = _model.Asset(name, link, size=int(d.get("size") or 0), digest="sha256:" + d["sha256"],
                             sig=d["sha256"], edition=ed["id"], cpu=cpus[d["arch"]], kind=ed["kind"])
            if want.editions is None or ed["id"] in want.editions:
                # A followed edition: the folder's own listing decides. Its clearsigned CHECKSUM
                # is the check (not the feed's hash), and when the feed names a file the folder
                # doesn't have (stale 45 Beta records pointed into the beta folder at 45's files), the
                # folder's file of the same edition is taken instead.
                folder, master, names = _fedora_folder(link, folders)
                sums = [n for n in names if n.endswith("-CHECKSUM")]
                if names and name not in names:
                    there = sorted((n for n in names if _sorting.edition_of(entry, n) is ed and not n.endswith("CHECKSUM")),
                                   key=version_key)
                    if not there:
                        continue
                    a = _model.Asset(there[-1], folder + there[-1], edition=ed["id"], cpu=a.cpu, kind=ed["kind"],
                                     sig=there[-1])
                if len(sums) == 1:
                    a.checksums, a.signs, a.digest = master + sums[0], "inline", ""
            assets.append(a)
        if assets:
            label = version.replace(" ", "-")
            key = label + ":" + ",".join(sorted(a.sig for a in assets))
            out.append(_model.Release(label, key, assets, line=line, channel=channel))
    return out


# --------------------------------------------------------------------------
# popos: System76's build API, one build per graphics edition, version and CPU type
#   "feed":     "https://api.pop-os.org/builds/{version}/{build}?arch={cpu}"
#   "versions": ["26.04", "24.04"]   the releases to ask for (a missing one answers 404)
#   "builds":   ["generic|intel", "nvidia"]   (a|b: a, or b where a isn't found)
# --------------------------------------------------------------------------
def fetch_popos(eid, entry, channel, spec, want):
    out = []
    for version in sorted(spec["versions"], key=version_key, reverse=True):
        if not want.supported(version, version):
            continue
        assets = []
        for builds in spec["builds"]:
            for cpu in want.cpus:
                src = _src_cpu(entry, cpu)
                if not src:
                    continue
                d = None
                for build in builds.split("|"):         # names to try in order ("generic|intel")
                    try:
                        d = _net.get_json(_fill(spec["feed"], version=version, build=build, cpu=src))
                        break
                    except urllib.error.HTTPError as e:
                        if e.code != 404:
                            raise
                if d is None:
                    continue
                url, sha = d.get("url", ""), d.get("sha_sum", "")
                name = url.rsplit("/", 1)[-1]
                ed = _sorting.edition_of(entry, name)
                if ed is None or not url.startswith("https://") or not re.fullmatch(r"[0-9a-f]{64}", sha):
                    continue
                assets.append(_model.Asset(name, url, size=int(d.get("size") or 0), digest="sha256:" + sha, sig=sha,
                                           edition=ed["id"], cpu=cpu, kind=ed["kind"],
                                           version=f"{version}-build{d.get('build', '')}"))
        if assets:
            key = version + ":" + ",".join(sorted(a.sig for a in assets))
            out.append(_model.Release(version, key, assets, line=version, channel=channel))
    return out


# --------------------------------------------------------------------------
# alpine: each branch's latest-releases.yaml (every image with its SHA-256), signed per image
#   "index": "https://dl-cdn.alpinelinux.org/alpine/"   (branches v3.25/, v3.24/... in it)
# --------------------------------------------------------------------------
def _simple_yaml_list(text):
    """The items of a YAML list of flat mappings (what latest-releases.yaml is), as dicts."""
    items = []
    for line in text.splitlines():
        if line.startswith("-"):
            items.append({})
            line = " " + line[1:]
        m = re.match(r"^\s+([\w-]+):\s*(.*?)\s*$", line)
        if m and items:
            items[-1][m.group(1)] = m.group(2).strip("'\"")
    return items


def fetch_alpine(eid, entry, channel, spec, want):
    branches = [m.group(1) for name in listing(spec["index"]) if (m := re.match(r"^v(\d+\.\d+)/$", name))]
    out = []
    for branch in sorted(branches, key=version_key, reverse=True):
        if not want.supported(branch, branch):
            continue
        assets, versions = [], []
        for cpu in want.cpus:
            src = _src_cpu(entry, cpu)
            if not src:
                continue
            folder = f"{spec['index']}v{branch}/releases/{src}/"
            try:
                items = _simple_yaml_list(_net.get_text(folder + "latest-releases.yaml"))
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    continue
                raise
            for it in items:
                name, sha = it.get("file", ""), it.get("sha256", "")
                ed = _sorting.edition_of(entry, name)
                if ed is None or "/" in name or not re.fullmatch(r"[0-9a-f]{64}", sha):
                    continue
                versions.append(it.get("version", ""))
                assets.append(_model.Asset(name, folder + name, size=int(it.get("size") or 0), digest="sha256:" + sha,
                                           sig=sha, edition=ed["id"], cpu=cpu, kind=ed["kind"],
                                           signature=folder + name + ".asc", signs="file"))
        if assets:
            version = max(versions, key=version_key)
            out.append(_model.Release(version, version + ":" + ",".join(sorted(a.sig for a in assets)), assets,
                                      line=branch, channel=channel))
    return out


# --------------------------------------------------------------------------
# tails: https://tails.net/install/v2/Tails/amd64/stable/latest.json, signed per image
# --------------------------------------------------------------------------
def fetch_tails(eid, entry, channel, spec, want):
    if "x86-64" not in want.cpus:
        return []
    data = _net.get_json(spec["feed"])
    inst = (data.get("installations") or [None])[0]
    if not inst:
        raise SourceError("latest.json lists no installation")
    assets = []
    for path in inst.get("installation-paths", []):
        for f in path.get("target-files", []):
            url, sha = f.get("url", ""), f.get("sha256", "")
            name = url.rsplit("/", 1)[-1]
            ed = _sorting.edition_of(entry, name)
            if ed is None or not url.startswith("https://") or not re.fullmatch(r"[0-9a-f]{64}", sha):
                continue
            assets.append(_model.Asset(name, url, size=int(f.get("size") or 0), digest="sha256:" + sha, sig=sha,
                                       edition=ed["id"], cpu="x86-64", kind=ed["kind"],
                                       signature=url + ".sig", signs="file"))
    if not assets:
        return []
    version = str(inst.get("version", ""))
    return [_model.Release(version, version + ":" + ",".join(sorted(a.sig for a in assets)), assets,
                           line=channel, channel=channel)]


# --------------------------------------------------------------------------
# libreelec: https://releases.libreelec.tv/releases.json, an image per device
#   Sections "LibreELEC-13.0"...; images numbered x.9y are test builds of the next version
#   (testing), the others stable. The newest section with images for the channel is used.
# --------------------------------------------------------------------------
def fetch_libreelec(eid, entry, channel, spec, want):
    data = _net.get_json(spec["feed"])
    by_src = {_src_cpu(entry, c): c for c in want.cpus if _src_cpu(entry, c)}
    best = None
    for section in data.values():
        base = "https://" + re.sub(r"^https?://", "", section.get("url", "")).rstrip("/") + "/"
        assets, versions = [], []
        for device, d in (section.get("project") or {}).items():
            rel = d.get("releases") or {}
            if not rel:
                continue
            img = rel[max(rel, key=lambda k: int(k) if k.isdigit() else -1)].get("image") or {}
            name, sha = img.get("name", ""), img.get("sha256", "")
            m = re.search(r"-(\d+\.\d+\.\d+)\.img\.gz$", name)
            cpu = by_src.get(device.rsplit(".", 1)[-1])
            ed = _sorting.edition_of(entry, name)
            if not m or cpu is None or ed is None or not re.fullmatch(r"[0-9a-f]{64}", sha):
                continue
            if (int(m.group(1).split(".")[1]) >= 90) != (channel == "testing"):
                continue
            versions.append(m.group(1))
            sub = img.get("subpath", "").strip("/")
            assets.append(_model.Asset(name, base + (sub + "/" if sub else "") + name, size=int(img.get("size") or 0),
                                       digest="sha256:" + sha, sig=sha, edition=ed["id"], cpu=cpu, kind=ed["kind"]))
        if assets:
            version = max(versions, key=version_key)
            if best is None or version_key(version) > version_key(best.version):
                best = _model.Release(version, version + ":" + ",".join(sorted(a.sig for a in assets)), assets,
                                      line=channel, channel=channel)
    return [best] if best else []


# --------------------------------------------------------------------------
# redirect: a "latest" link per release line, edition and CPU type that redirects to the image
#   "latest":   "https://channels.nixos.org/nixos-{line}/latest-nixos-{edition}-{cpu}-linux.iso"
#   "version":  a pattern whose first group, in the target link, is the version
#   "checksums": "{file}.sha256", beside the target (a 404 there: the image isn't kept)
#   "lines":    optional; without it, the release lines endoflife.date knows (the entry's "eol")
# --------------------------------------------------------------------------
def _redirect_lines(entry, spec):
    if spec.get("lines"):
        return list(spec["lines"])
    own = entry.get("eol")
    if isinstance(own, dict):
        names = list(own)
    else:
        names = [str(r.get("name")) for r in (_eol.product_releases(own) or []) if r.get("name")] if own else []
    if not names:
        raise SourceError("no release lines: endoflife.date can't be reached and the list gives none")
    return sorted(names, key=version_key, reverse=True)[:4]


def fetch_redirect(eid, entry, channel, spec, want):
    out = []
    for line in _redirect_lines(entry, spec):
        # A channel other than stable (NixOS unstable, as rolling) is one line named after it
        if channel == "stable" and not want.supported(line, line):
            continue
        assets, version = [], None
        for ed in entry["editions"]:
            for cpu in want.cpus:
                src = _src_cpu(entry, cpu)
                if not src:
                    continue
                latest = _fill(spec["latest"], line=line, edition=ed["id"], cpu=src)
                try:
                    url, size = _net.resolve(latest)
                except urllib.error.HTTPError as e:
                    if e.code == 404:
                        continue
                    raise
                name = url.rsplit("/", 1)[-1]
                m = re.search(spec["version"], url)
                if url.split(":", 1)[0] != latest.split(":", 1)[0] or not m or _sorting.edition_of(entry, name) is not ed:
                    raise SourceError(f"{line} {ed['id']} {cpu}: unexpected link {url}")
                sums_url = urllib.parse.urljoin(url, _fill(spec["checksums"], file=name))
                try:
                    text = _net.get_text(sums_url)
                except urllib.error.HTTPError as e:
                    if e.code == 404:                # linked but not published (NixOS's gnome)
                        continue
                    raise
                sha = re.match(r"\s*([0-9a-f]{64})\s+\*?(\S+)", text)
                if not sha or sha.group(2) != name:
                    raise SourceError(f"{sums_url}: not a SHA-256 for {name}")
                version = version or m.group(1)
                assets.append(_model.Asset(name, url, size=size, digest="sha256:" + sha.group(1), sig=sha.group(1),
                                           edition=ed["id"], cpu=cpu, kind=ed["kind"], version=m.group(1)))
        if assets:
            key = version + ":" + ",".join(sorted(a.sig for a in assets))
            out.append(_model.Release(version, key, assets, line=line if channel == "stable" else channel,
                                      channel=channel))
    return out


# --------------------------------------------------------------------------
# dated: folders whose files keep one name from build to build (Debian's weekly testing builds:
#   debian-testing-amd64-netinst.iso). The version is the date the checksum file was last
#   changed (its Last-Modified), as YYYYMMDD; the newest of the folders' dates is the release's.
#   "folders":   ["https://cdimage.debian.org/cdimage/weekly-builds/{cpu}/iso-cd/", ...]
#   "checksums", "signature", "signs", "files": as for mirror
# --------------------------------------------------------------------------
def fetch_dated(eid, entry, channel, spec, want):
    assets = []
    for cpu in want.cpus:
        src = _src_cpu(entry, cpu)
        if not src:
            continue
        for template in spec["folders"]:
            folder = _fill(template, cpu=src)
            names = listing(folder)
            vals = {"index": folder, "version": "", "cpu": src}
            sums_name = next((t for t in _listed(spec["checksums"]) if t in names), None)
            if not sums_name:
                continue
            _, headers = _net.head(folder + sums_name)
            stamp = headers.get("Last-Modified")
            if not stamp:
                raise SourceError(f"{folder}{sums_name} gives no date")
            version = parsedate_to_datetime(stamp).strftime("%Y%m%d")
            files_re = _fill(spec["files"], regex=True, **vals) if spec.get("files") else ""
            for name in names:
                if name.endswith("/") or (files_re and not re.search(files_re, name)):
                    continue
                if _cpu_of(entry, name, None, want) != cpu:
                    continue
                a = _asset(entry, spec, folder + name, cpu, vals, names)
                if a:
                    a.version, a.sig = version, version
                    assets.append(a)
    if not assets:
        return []
    version = max(a.version for a in assets)
    key = ",".join(sorted(f"{a.name}@{a.version}" for a in assets))
    return [_model.Release(version, key, assets, line=channel, channel=channel)]


# --------------------------------------------------------------------------
# sourceforge: a project's file feed, https://sourceforge.net/projects/<project>/rss?path=<path>
#   "project":   "systemrescuecd"
#   "path":      the folder holding every version ("/sysresccd-x86/")
#   "match":     pattern for a file's path below it; its (group) is the version ("^([\\d.]+)/")
#   "checksums", "signature", "signs", "line", "files": as for mirror. "checksums" may be a whole
#                link to the project's own site (GParted's CHECKSUMS.TXT). Without one, the MD5
#                SourceForge gives is the check.
# --------------------------------------------------------------------------
SF_FEED = "https://sourceforge.net/projects/{project}/rss?path={path}&limit=100"
SF_FILES = "https://downloads.sourceforge.net/project/{project}"
_MEDIA = "{http://video.search.yahoo.com/mrss/}"


def sourceforge_files(project, path):
    """[(path, size, md5)] in a SourceForge project's folder (and below it), newest first."""
    xml = _net.get_text(_fill(SF_FEED, project=project, path=urllib.parse.quote(path)))
    out = []
    for item in ET.fromstring(xml).iter("item"):
        title = (item.findtext("title") or "").strip()
        content = item.find(_MEDIA + "content")
        size, md5 = 0, ""
        if content is not None:
            size = int(content.get("filesize") or 0) if (content.get("filesize") or "").isdigit() else 0
            h = content.find(_MEDIA + "hash")
            if h is not None and (h.get("algo") or "").lower() == "md5" and re.fullmatch(r"[0-9a-f]{32}", (h.text or "").strip()):
                md5 = h.text.strip()
        out.append((title, size, md5))
    return out


def fetch_sourceforge(eid, entry, channel, spec, want):
    base = spec["path"].rstrip("/") + "/"
    pattern = re.compile(spec["match"])
    found, meta, names = {}, {}, {}
    for path, size, md5 in sourceforge_files(spec["project"], spec["path"]):
        if not path.startswith(base):
            continue
        folder, name = path.rsplit("/", 1)
        url = SF_FILES.format(project=spec["project"]) + urllib.parse.quote(path)
        names.setdefault(folder, set()).add(name)
        meta[url] = (size, md5, folder)
        m = pattern.match(path[len(base):])
        if m:
            found.setdefault(m.group(1), []).append(url)

    def assets_of(version):
        assets = []
        for url in found[version]:
            folder, name = url.rsplit("/", 1)
            cpu = _cpu_of(entry, name, None, want)
            if cpu is None:
                continue
            vals = {"index": folder + "/", "version": version, "cpu": _src_cpu(entry, cpu) or ""}
            if spec.get("files") and not re.search(_fill(spec["files"], regex=True, **vals), name):
                continue
            size, md5, sf_folder = meta[url]
            a = _asset(entry, spec, url, cpu, vals, names[sf_folder])
            if a:
                a.size = size
                if not a.checksums:
                    a.digest = "md5:" + md5 if md5 else ""
                a.sig = md5 or a.sig
                assets.append(a)
        return _newest_each(assets)
    return _releases(found, assets_of, spec, channel, want)


# --------------------------------------------------------------------------
# github: a repository's releases (newest first). stable = the newest that isn't a pre-release;
#   testing = the newest pre-release, when it's newer than that. GitHub gives each file's SHA-256
#   (files uploaded before mid-2025 have none: then "checksums", a file in the release, is read).
#   "repo":      "rescuezilla/rescuezilla"
#   "checksums": optional, the name of a checksum file in the release ("SHA256SUM")
# --------------------------------------------------------------------------
GITHUB_RELEASES = "https://api.github.com/repos/{repo}/releases?per_page=30"


def fetch_github(eid, entry, channel, spec, want):
    releases = [r for r in _net.get_json(_fill(GITHUB_RELEASES, repo=spec["repo"])) if not r.get("draft")]
    stable = next((r for r in releases if not r.get("prerelease")), None)
    if channel == "testing":
        newest = releases[0] if releases else None
        rel = newest if newest is not None and newest.get("prerelease") else None
    else:
        rel = stable
    if rel is None:
        return []
    version = rel["tag_name"][1:] if re.match(r"v\d", rel["tag_name"]) else rel["tag_name"]
    files = {a["name"]: a for a in rel.get("assets", [])}
    sums = files.get(spec.get("checksums", ""))
    assets = []
    for name, f in files.items():
        ed = _sorting.edition_of(entry, name)
        cpu = _cpu_of(entry, name, None, want) if ed else None
        url = f.get("browser_download_url", "")
        if cpu is None or not url.startswith("https://"):
            continue
        digest = f.get("digest") or ""
        assets.append(_model.Asset(name, url, size=int(f.get("size") or 0), sig=digest or f.get("updated_at", ""),
                                   digest=digest if re.fullmatch(r"sha256:[0-9a-f]{64}", digest) else "",
                                   edition=ed["id"], cpu=cpu, kind=ed["kind"],
                                   checksums="" if digest or not sums else sums["browser_download_url"]))
    if not assets:
        return []
    return [_model.Release(version, version + ":" + ",".join(sorted(a.sig for a in assets)), _newest_each(assets),
                           line=channel, channel=channel)]


# --------------------------------------------------------------------------
# gentoo: each CPU type's latest-iso.txt names its newest images ("<build>/<file> <size>"); each
#   image has a clearsigned <file>.sha256 beside it. CPU types are built in different weeks, so
#   an Asset's own version says which build it's from; the Release's version is the newest.
#   "pointer": "https://distfiles.gentoo.org/releases/{cpu}/autobuilds/latest-iso.txt"
# --------------------------------------------------------------------------
def fetch_gentoo(eid, entry, channel, spec, want):
    assets = []
    for cpu in want.cpus:
        src = _src_cpu(entry, cpu)
        if not src:
            continue
        url = _fill(spec["pointer"], cpu=src)
        for m in re.finditer(r"^([0-9A-Za-z]+)/([^\s/]+) (\d+)$", _net.get_text(url), re.M):
            build, name, size = m.groups()
            ed = _sorting.edition_of(entry, name)
            if ed is None:
                continue
            file_url = urllib.parse.urljoin(url, f"{build}/{name}")
            assets.append(_model.Asset(name, file_url, size=int(size), edition=ed["id"], cpu=cpu, kind=ed["kind"],
                                       checksums=file_url + ".sha256", signs="inline", folder=build, version=build))
    if not assets:
        return []
    version = max((a.version for a in assets), key=version_key)
    return [_model.Release(version, ",".join(sorted(a.name for a in assets)), assets, line=channel, channel=channel)]


# --------------------------------------------------------------------------
# fixed: files whose address never changes, each rebuilt in place (Bazzite)
#   "files":     ["https://download.bazzite.gg/bazzite-stable-live-{cpu}.iso", ...]
#   "checksums": "{file}-CHECKSUM"; "signature", "signs": as for mirror
#   "date":      "{file}.json": a JSON file whose build_date is the build's date; without it,
#                the checksum file's Last-Modified date. Either way YYYYMMDD is the version.
# Only the followed editions are looked at (a request or two each).
# --------------------------------------------------------------------------
def fetch_fixed(eid, entry, channel, spec, want):
    assets = []
    for cpu in want.cpus:
        src = _src_cpu(entry, cpu)
        if not src:
            continue
        for template in spec["files"]:
            url = _fill(template, cpu=src)
            ed = _sorting.edition_of(entry, url.rsplit("/", 1)[1])
            if ed is None or (want.editions is not None and ed["id"] not in want.editions):
                continue
            a = _asset(entry, spec, url, cpu, {"index": "", "version": "", "cpu": src}, None)
            if spec.get("date"):
                data = _net.get_json(urllib.parse.urljoin(url, _fill(spec["date"], file=a.name)))
                m = re.match(r"(\d{4})-(\d\d)-(\d\d)", str(data.get("build_date", "")) if isinstance(data, dict) else "")
                if not m:
                    raise SourceError(f"{a.name}: its {spec['date']} gives no build_date")
                version = "".join(m.groups())
            else:
                _, headers = _net.head(a.checksums)
                if not headers.get("Last-Modified"):
                    raise SourceError(f"{a.checksums} gives no date")
                version = parsedate_to_datetime(headers["Last-Modified"]).strftime("%Y%m%d")
            a.version, a.sig = version, version
            assets.append(a)
    if not assets:
        return []
    version = max(a.version for a in assets)
    key = ",".join(sorted(f"{a.name}@{a.version}" for a in assets))
    return [_model.Release(version, key, assets, line=channel, channel=channel)]


FETCHERS = {"mirror": fetch_mirror, "archlinux": fetch_archlinux, "fedora": fetch_fedora,
            "popos": fetch_popos, "alpine": fetch_alpine, "tails": fetch_tails, "libreelec": fetch_libreelec,
            "dated": fetch_dated, "sourceforge": fetch_sourceforge, "github": fetch_github, "gentoo": fetch_gentoo, "redirect": fetch_redirect,
            "fixed": fetch_fixed}

# What each source's spec must and may hold: {source: (required, optional)}
SPEC_KEYS = {
    "mirror": ({"versions"}, {"checksums", "line", "folders", "files", "signature", "signs"}),
    "archlinux": ({"feed", "mirror"}, set()),
    "fedora": ({"feed"}, {"rawhide"}),
    "popos": ({"feed", "versions", "builds"}, set()),
    "alpine": ({"index"}, set()),
    "tails": ({"feed"}, set()),
    "libreelec": ({"feed"}, set()),
    "sourceforge": ({"project", "path", "match"}, {"checksums", "signature", "signs", "line", "files"}),
    "github": ({"repo"}, {"checksums"}),
    "dated": ({"folders", "checksums"}, {"signature", "signs", "files"}),
    "gentoo": ({"pointer"}, set()),
    "redirect": ({"latest", "version", "checksums"}, {"lines"}),
    "fixed": ({"files", "checksums"}, {"signature", "signs", "date"}),
}


def check_spec(where, spec):
    """Check a channel's source spec (the list check calls this); raises ListError."""
    required, optional = SPEC_KEYS[spec["source"]]
    keys = set(spec) - {"source", "why"}
    if not required <= keys or keys - required - optional:
        raise _lists.ListError(f"{where}: {spec['source']} needs {sorted(required)}"
                               + (f" and may have {sorted(optional)}" if optional else ""))
    for key in ("feed", "mirror", "index", "latest", "pointer"):
        if key in spec:
            _lists._https(f"{where}: {key}", spec[key])
    if spec["source"] == "mirror":
        if not isinstance(spec["versions"], list) or not spec["versions"]:
            raise _lists.ListError(f"{where}: versions is a list of {{index, match}}")
        for v in spec["versions"]:
            if not isinstance(v, dict) or not {"index", "match"} <= set(v) <= {"index", "match", "from", "in", "editions"} \
                    or v.get("from", "folders") not in ("folders", "files", "links"):
                raise _lists.ListError(f"{where}: versions is a list of {{index, match}} "
                                       "(and maybe from: folders, files or links)")
            if "editions" in v and (not isinstance(v["editions"], list) or not v["editions"]
                                    or not all(isinstance(x, str) for x in v["editions"])):
                raise _lists.ListError(f"{where}: versions editions is a list of edition ids")
            if "in" in v:
                if v.get("from") != "files":
                    raise _lists.ListError(f"{where}: versions in goes with from: files")
                _lists._check_regex(f"{where}: versions in", v["in"])
            _lists._https(f"{where}: versions index", v["index"])
            pattern = v["match"].replace("{cpu}", "cpu")
            _lists._check_regex(f"{where}: versions match", pattern)
            if re.compile(pattern).groups < 1:
                raise _lists.ListError(f"{where}: versions match needs a (group) for the version")
        hows = {v.get("from", "folders") for v in spec["versions"]}
        if len(hows) > 1:
            raise _lists.ListError(f"{where}: versions all come from the same kind of place")
        if ("folders" in hows) != ("folders" in spec):
            raise _lists.ListError(f"{where}: folders goes with versions from folders (and only with them)")
        for t in spec.get("folders", []):
            if not isinstance(t, str) or not t.startswith(("{index}", "https://")):
                raise _lists.ListError(f"{where}: folders start with {{index}} or https://")
    if spec["source"] == "github" and not re.fullmatch(r"[\w.-]+/[\w.-]+", spec["repo"]):
        raise _lists.ListError(f"{where}: repo is owner/name")
    if spec["source"] == "sourceforge":
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", spec["project"]) or not spec["path"].startswith("/"):
            raise _lists.ListError(f"{where}: project is a SourceForge project name, path starts with /")
        _lists._check_regex(f"{where}: match", spec["match"])
        if re.compile(spec["match"]).groups < 1:
            raise _lists.ListError(f"{where}: match needs a (group) for the version")
    if spec["source"] == "fixed":
        if not isinstance(spec["files"], list) or not spec["files"] or \
                not all(isinstance(f, str) and f.startswith("https://") for f in spec["files"]):
            raise _lists.ListError(f"{where}: files is a list of https:// links")
    if spec["source"] == "dated":
        for t in spec["folders"]:
            _lists._https(f"{where}: folders", t)
    if spec["source"] in ("mirror", "sourceforge", "dated"):
        if "line" in spec:
            _lists._check_regex(f"{where}: line", spec["line"])
        if spec.get("signs", "checksums") not in ("checksums", "file", "inline"):
            raise _lists.ListError(f"{where}: signs is checksums, file or inline")
        if spec.get("signs") == "inline" and spec.get("signature"):
            raise _lists.ListError(f"{where}: a signature file, or signs: inline (a clearsigned checksum file), "
                                   "not both")
        for t in _listed(spec.get("checksums", "")) + _listed(spec.get("signature", "")):
            if "://" in t:
                _lists._https(f"{where}: checksums or signature", t)
        sample = {"index": "https://x/", "version": "1.0", "cpu": "amd64", "file": "x.iso", "stem": "x", "base": "x"}
        try:
            for t in spec.get("folders", []) + _listed(spec.get("checksums", "")) + _listed(spec.get("signature", "")):
                _fill(t, **sample)
            if "files" in spec:
                _check_files_regex(where, _fill(spec["files"], regex=True, **sample))
        except (KeyError, IndexError, ValueError) as e:
            raise _lists.ListError(f"{where}: a template uses an unknown {{name}} ({e})") from None


def _check_files_regex(where, pattern):
    _lists._check_regex(f"{where}: files", pattern)


from . import eol as _eol, keys as _keys, lists as _lists, model as _model, net as _net, sorting as _sorting  # noqa: E402,F401  (used inside functions; imported last)
