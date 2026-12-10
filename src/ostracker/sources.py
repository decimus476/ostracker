# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Fetchers: one per way projects publish their images (FETCHERS). Each finds the releases of
one channel of one entry and returns a Release per release line.

    fetch(entry_id, entry, channel, want) -> [Release]

`want` (a Want) says which CPU types to look for and which release lines are still supported,
so a fetcher only reads the listings it needs. Files are kept only when they match one of the
entry's editions (sorting.edition_of).

Sources:
    mirror     folders on a download server: a folder per version, files and a checksum file in
               folders below it (Debian, FreeBSD...)
    archlinux  Arch's release feed (JSON): one ISO a month, signed by a release engineer
    fedora     Fedora's releases.json: every image of every current release, with its SHA-256
"""
import re
import urllib.error
import urllib.parse
from dataclasses import dataclass, field


@dataclass
class Want:
    cpus: list = field(default_factory=lambda: ["x86-64"])      # OS Tracker's CPU names
    line_ok: object = None        # function (line, version) -> bool: is this line supported?

    def supported(self, line, version):
        return True if self.line_ok is None else self.line_ok(line, version)


class SourceError(RuntimeError):
    """A source answered, but not with what the list says it should (moved, renamed...)."""


def version_key(version):
    """A sort key for version labels: 13.10.0 after 13.9.0, 2026.12.01 after 2026.11.01."""
    return [int(n) for n in re.findall(r"\d+", version)]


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
# mirror: version folders on a download server
#   "versions":   [{"index": "https://.../", "match": "^(\\d+\\.\\d+\\.\\d+)/$"}, ...]
#   "line":       pattern for the line in a version ("^(\\d+)"); default: the whole version
#   "folders":    ["{index}{version}/{cpu}/iso-cd/", ...]   where the files are
#   "files":      optional pattern every file must match ("-{cpu}-")
#   "checksums":  the checksum file's name in each folder ("SHA256SUMS")
#   "signature":  its signature's name ("SHA256SUMS.sign"), if the project signs it
# --------------------------------------------------------------------------
def fetch_mirror(eid, entry, channel, spec, want):
    versions = {}                               # version -> index it was found in
    for v in spec["versions"]:
        for name in listing(v["index"]):
            m = re.match(v["match"], name)
            if m:
                versions[m.group(1)] = v["index"]
    lines = {}
    for version in versions:
        m = re.match(spec.get("line", "(.*)"), version)
        if m:
            lines.setdefault(m.group(1), []).append(version)
    out = []
    for line, vs in sorted(lines.items(), key=lambda kv: version_key(kv[0]), reverse=True):
        vs.sort(key=version_key, reverse=True)
        if not want.supported(line, vs[0]):
            continue
        for version in vs[:2]:                  # the newest may be a folder still being filled
            assets = _mirror_assets(entry, spec, versions[version], version, want)
            if assets:
                out.append(_model.Release(version, version, assets, line=line, channel=channel))
                break
    return out


def _mirror_assets(entry, spec, index, version, want):
    assets = []
    for cpu in want.cpus:
        src = _src_cpu(entry, cpu)
        if not src:
            continue
        vals = {"index": index, "version": version, "cpu": src}
        for template in spec["folders"]:
            folder = _fill(template, **vals)
            names = listing(folder)
            if not names:
                continue
            sums = _fill(spec["checksums"], **vals)
            sig = _fill(spec["signature"], **vals) if spec.get("signature") else ""
            files_re = _fill(spec["files"], regex=True, **vals) if spec.get("files") else ""
            tag = folder.rstrip("/").rsplit("/", 1)[-1]
            for name in names:
                if name.endswith("/") or (files_re and not re.search(files_re, name)):
                    continue
                ed = _sorting.edition_of(entry, name)
                if ed is None:
                    continue
                assets.append(_model.Asset(name, folder + name, edition=ed["id"], cpu=cpu, kind=ed["kind"],
                                           checksums=folder + sums if sums in names else "",
                                           signature=folder + sig if sig and sig in names else "",
                                           folder=tag))
    return assets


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
def fetch_fedora(eid, entry, channel, spec, want):
    data = _net.get_json(spec["feed"])
    if not isinstance(data, list):
        raise SourceError("releases.json isn't a list")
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
    out = []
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
            assets.append(_model.Asset(name, link, size=int(d.get("size") or 0), digest="sha256:" + d["sha256"],
                                       sig=d["sha256"], edition=ed["id"], cpu=cpus[d["arch"]], kind=ed["kind"]))
        if assets:
            label = version.replace(" ", "-")
            key = label + ":" + ",".join(sorted(a.sig for a in assets))
            out.append(_model.Release(label, key, assets, line=line, channel=channel))
    return out


FETCHERS = {"mirror": fetch_mirror, "archlinux": fetch_archlinux, "fedora": fetch_fedora}

# What each source's spec must and may hold: {source: (required, optional)}
SPEC_KEYS = {
    "mirror": ({"versions", "folders", "checksums"}, {"line", "files", "signature"}),
    "archlinux": ({"feed", "mirror"}, set()),
    "fedora": ({"feed"}, set()),
}


def check_spec(where, spec):
    """Check a channel's source spec (the list check calls this); raises ListError."""
    required, optional = SPEC_KEYS[spec["source"]]
    keys = set(spec) - {"source", "why"}
    if not required <= keys or keys - required - optional:
        raise _lists.ListError(f"{where}: {spec['source']} needs {sorted(required)}"
                               + (f" and may have {sorted(optional)}" if optional else ""))
    for key in ("feed", "mirror"):
        if key in spec:
            _lists._https(f"{where}: {key}", spec[key])
    if spec["source"] == "mirror":
        if not isinstance(spec["versions"], list) or not spec["versions"]:
            raise _lists.ListError(f"{where}: versions is a list of {{index, match}}")
        for v in spec["versions"]:
            if not isinstance(v, dict) or set(v) != {"index", "match"}:
                raise _lists.ListError(f"{where}: versions is a list of {{index, match}}")
            _lists._https(f"{where}: versions index", v["index"])
            _lists._check_regex(f"{where}: versions match", v["match"])
            if re.compile(v["match"]).groups < 1:
                raise _lists.ListError(f"{where}: versions match needs a (group) for the version")
        if "line" in spec:
            _lists._check_regex(f"{where}: line", spec["line"])
        for t in spec["folders"]:
            if not isinstance(t, str) or not t.startswith(("{index}", "https://")):
                raise _lists.ListError(f"{where}: folders start with {{index}} or https://")
        sample = {"index": "https://x/", "version": "1.0", "cpu": "amd64"}
        try:
            for t in spec["folders"] + [spec["checksums"], spec.get("signature", "")]:
                _fill(t, **sample)
            if "files" in spec:
                _check_files_regex(where, _fill(spec["files"], regex=True, **sample))
        except (KeyError, IndexError, ValueError) as e:
            raise _lists.ListError(f"{where}: a template uses an unknown {{name}} ({e})") from None


def _check_files_regex(where, pattern):
    _lists._check_regex(f"{where}: files", pattern)


from . import keys as _keys, lists as _lists, model as _model, net as _net, sorting as _sorting  # noqa: E402,F401  (used inside functions; imported last)
