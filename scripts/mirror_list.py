#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Fill entries' "mirrors" in definitions/os.json from each project's own mirror list.

    python3 scripts/mirror_list.py [id ...]        (no ids: every entry in SOURCES)

For each entry: its project's official mirror list (a page, a feed, MirrorManager's metalink,
Mirrorbits' or MirrorCache's list for one file) gives candidate addresses. A mirror is kept only
if it serves, over https, a current image of the entry (the first file a plan finds under the
official prefix) at the same size as the official address. Each kept mirror gets a country and
coordinates: from the list where it gives them, else from GeoIP on the server's address. Run it
again now and then: mirrors come and go (a mirror that fails at download time is skipped for
the fastest one that works).
"""
import concurrent.futures
import json
import re
import socket
import subprocess
import sys
import urllib.parse
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from ostracker import tracker as T  # noqa: E402

UA = {"User-Agent": "ostracker/1.0"}
GEOIP = "https://ipinfo.io/{ip}/json"


def _get(url, timeout=40):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _https(url):
    return "https://" + url.split("://", 1)[1] if url.startswith("http://") else url


def _links(url, after=""):
    page = _get(url)
    if after:
        page = page[page.find(after):]
    return [_https(u.replace("&amp;", "&")) for u in re.findall(r'(?:href|value)="(https?://[^"]+)"', page)]


def _bases(links, strip=()):
    """Candidate bases from links: each as a folder, and with any of `strip` taken off its end."""
    out = []
    for link in links:
        link = link.split("?", 1)[0].split("#", 1)[0]
        link = link if link.endswith("/") else link + "/"
        out.append(link)
        for s in strip:
            if re.search(s + "$", link):
                out.append(re.sub(s + "$", "", link))
    return out


# Each finder: (official prefix, test file link) -> [(base, country or "", [lat, lon] or None)]
def from_links(page, after="", strip=()):
    def find(official, url):
        return [(b, "", None) for b in _bases(_links(page, after), strip)]
    return find


def from_metalink(metalink, path_re):
    def find(official, url):
        text = _get(metalink)
        out = []
        for country, link in re.findall(r'<url protocol="https"[^>]*location="(\w\w)"[^>]*>([^<]+)</url>', text):
            base = re.sub(path_re + "$", "", link)
            if base != link:
                out.append((base, country.upper(), None))
        return out
    return find


def from_mirrorbits(listing_base=None):
    """Mirrorbits' list for one file (?mirrorlist): each mirror's base is shown as a link's text."""
    def find(official, url):
        link = (listing_base + url[len(official):]) if listing_base else url
        page = _get(link + "?mirrorlist")
        return [(_https(b), "", None) for _, b in re.findall(r'<a href="(https?://[^"]+)">(https?://[^<]+/)</a>', page)]
    return find


def from_mirrorcache(official, url):
    """openSUSE's MirrorCache: ?mirrorlist&json lists each mirror's link for the file, with its place."""
    data = json.loads(_get(url + "?mirrorlist=1&json=1"))
    rel = url[len(official):]
    out = []
    for group in ("l1", "l2", "l3"):
        for m in data.get(group) or []:
            link = _https(m.get("url", ""))
            if link.endswith(rel):
                at = [round(float(m["lat"]), 2), round(float(m["lng"]), 2)] if m.get("lat") else None
                out.append((link[:-len(rel)], m.get("location", "").upper(), at))
    return out


def arch_mirrors(official, url):
    data = json.loads(_get("https://archlinux.org/mirrors/status/json/"))
    return [(m["url"], m.get("country_code") or "", None) for m in data["urls"]
            if m.get("protocol") == "https" and m.get("active") and m.get("isos") and (m.get("completion_pct") or 0) >= 0.99]


def alpine_mirrors(official, url):
    data = json.loads(_get("https://mirrors.alpinelinux.org/mirrors.json"))
    return [(u, "", None) for m in data for u in m.get("urls", []) if u.startswith("https://")]


def gentoo_mirrors(official, url):
    text = _get("https://api.gentoo.org/mirrors/distfiles.xml")
    out = []
    for country, body in re.findall(r'<mirrorgroup[^>]*country="(\w\w)"[^>]*>(.*?)</mirrorgroup>', text, re.S):
        out += [(u if u.endswith("/") else u + "/", country.upper(), None)
                for u in re.findall(r'<uri protocol="https"[^>]*>([^<]+)</uri>', body)]
    return out


def endeavouros_mirrors(official, url):
    text = _get("https://raw.githubusercontent.com/endeavouros-team/PKGBUILDS/master/endeavouros-mirrorlist/endeavouros-mirrorlist")
    return [(m, "", None) for m in re.findall(r"^#?\s*Server\s*=\s*(https://\S+?/)repo/", text, re.M)]


def sourceforge_mirrors(official, url):
    """SourceForge's mirrors serve a file only through a signed link from downloads.sourceforge.net,
    so each is reached with ?use_mirror=<name> (a {path} template); its place is in the list."""
    path = url[len(official):]
    project, filename = path.split("/", 1)
    page = _get(f"https://sourceforge.net/settings/mirror_choices?projectname={project}&filename={filename}")
    out = []
    for name, where in re.findall(r'<li id="([a-z0-9-]+)">.*?</label>\s*(?:\(([^)]*)\))?', page, re.S):
        if name == "autoselect":
            continue
        last = (where or "").rsplit(",", 1)[-1].strip()
        country = "US" if re.fullmatch(r"[A-Z]{2}", last) else COUNTRY_CODES.get(last.lower(), "")
        out.append((f"{official}{{path}}?use_mirror={name}", country, None))
    return out


def _country_codes():
    """{lowercase country name: code} from the system's iso3166.tab, with common other names."""
    out = {"usa": "US", "united states": "US", "uk": "GB", "united kingdom": "GB", "russia": "RU",
           "korea": "KR", "south korea": "KR", "czech republic": "CZ", "czechia": "CZ", "taiwan": "TW",
           "iran": "IR", "vietnam": "VN", "moldova": "MD", "turkey": "TR", "hong kong": "HK"}
    try:
        for line in Path("/usr/share/zoneinfo/iso3166.tab").read_text(encoding="utf-8").splitlines():
            if not line.startswith("#") and "\t" in line:
                code, name = line.split("\t", 1)
                out.setdefault(name.strip().lower(), code)
    except OSError:
        pass
    return out


COUNTRY_CODES = _country_codes()


def debian_mirrors(official, url):
    page = _get("https://www.debian.org/CD/http-ftp/")
    page = page[page.find('name="mirrors"'):]
    out = []
    for name, link in re.findall(r"<li>([A-Z][A-Za-z .]+?): [^:<]+: <a [^>]*href=\"(https?://[^\"]+debian-cd/)\"", page):
        out.append((_https(link), COUNTRY_CODES.get(name.strip().lower(), ""), None))
    return out or [(b, "", None) for b in _bases(_links("https://www.debian.org/CD/http-ftp/", 'name="mirrors"'))
                   if "debian-cd" in b]


def ubuntu_mirrors(official, url):
    return [(b, "", None) for b in _bases(_links("https://launchpad.net/ubuntu/+cdmirrors"))
            if "launchpad.net" not in b]


def mint_mirrors(official, url):
    page = _get("https://linuxmint.com/mirrors.php")
    page = page[page.find("Download mirrors"):]
    rows = re.findall(r'alt="([^"]+)"[^<]*</td>\s*<td><a href="(https?://[^"]+)"', page)
    return [(b, COUNTRY_CODES.get(name.lower(), ""), None) for name, link in rows for b in _bases([_https(link)])]


SF = ("https://downloads.sourceforge.net/project/", sourceforge_mirrors, True)
FEDORA = ("https://download.fedoraproject.org/pub/fedora/linux/",
          from_metalink("https://mirrors.fedoraproject.org/metalink?repo=fedora-45&arch=x86_64&country=global&protocol=https",
                        r"releases/\d+/Everything/x86_64/os/repodata/repomd\.xml"), True)
OPENSUSE = ("https://download.opensuse.org/", from_mirrorcache, True)
MINT = ("https://mirrors.kernel.org/linuxmint/", mint_mirrors, False)

# entry id -> (official prefix, finder, whether the official address is the project's redirect or CDN)
SOURCES = {
    "debian": ("https://cdimage.debian.org/debian-cd/", debian_mirrors, False),
    "ubuntu": ("https://releases.ubuntu.com/", ubuntu_mirrors, False),
    "linuxmint": MINT,
    "lmde": MINT,
    "fedora": FEDORA,
    "fedora-silverblue": FEDORA,
    "archlinux": ("https://geo.mirror.pkgbuild.com/", arch_mirrors, True),
    "kali": ("https://cdimage.kali.org/", from_mirrorbits(), True),
    "opensuse-leap": OPENSUSE,
    "opensuse-tumbleweed": OPENSUSE,
    "rocky": ("https://download.rockylinux.org/pub/rocky/",
              from_metalink("https://mirrors.rockylinux.org/metalink?repo=BaseOS-10&arch=x86_64&country=global&protocol=https",
                            r"\d+\.\d+/BaseOS/x86_64/os/repodata/repomd\.xml"), True),
    "almalinux": ("https://repo.almalinux.org/almalinux/", from_links("https://mirrors.almalinux.org/"), True),
    "centos-stream": ("https://mirror.stream.centos.org/",
                      from_metalink("https://mirrors.centos.org/metalink?repo=centos-baseos-10-stream&arch=x86_64&country=global&protocol=https",
                                    r"10-stream/BaseOS/x86_64/os/repodata/repomd\.xml"), True),
    "endeavouros": ("https://mirror.alpix.eu/endeavouros/", endeavouros_mirrors, False),
    "qubes": ("https://mirrors.edge.kernel.org/qubes/", from_links("https://www.qubes-os.org/downloads/", strip=(r"iso/",)), True),
    # FreeBSD: none. download.freebsd.org is the project's own mirror network (it sends you to a
    # server near you) and the handbook lists no https mirrors besides it.
    "netbsd": ("https://cdn.netbsd.org/pub/NetBSD/", from_links("https://www.netbsd.org/mirrors/"), True),
    "openbsd": ("https://cdn.openbsd.org/pub/OpenBSD/", from_links("https://www.openbsd.org/ftp.html"), True),
    "gentoo": ("https://distfiles.gentoo.org/", gentoo_mirrors, True),
    "alpine": ("https://dl-cdn.alpinelinux.org/alpine/", alpine_mirrors, True),
    "mxlinux": SF, "systemrescue": SF, "gparted": SF, "clonezilla": SF,
    "libreelec": ("https://releases.libreelec.tv/", from_mirrorbits(), True),
    "xcp-ng": ("https://updates.xcp-ng.org/", from_mirrorbits("https://mirrors.xcp-ng.org/"), False),
    "opnsense": ("https://pkg.opnsense.org/", from_links("https://opnsense.org/download/", strip=(r"releases/mirror/",)), False),
}


def _test_file(eid, entry, official):
    """(official link, size) of a current image under the official prefix (three tries)."""
    for attempt in range(3):
        try:
            return _test_file_once(eid, entry, official)
        except Exception:
            if attempt == 2:
                raise


def _test_file_once(eid, entry, official):
    settings = dict(T.load_settings(), follow={eid: {"channels": [T.first_channel(entry)],
                                                     "editions": [T.main_edition(entry)], "lines": None}})
    p = T.plan(eid, entry, settings, "/nonexistent")
    for release, _ in p.releases:
        for a in release.assets:
            if a.url.startswith(official):
                try:
                    _, size = T.resolve(a.url)
                except urllib.error.HTTPError:
                    # the project's redirect sent us to a mirror that hasn't got it yet
                    # (openSUSE): no size to compare; a bad copy still fails its checksum later
                    print(f"  (couldn't get {a.name}'s size: mirrors are kept without comparing it)")
                    size = 0
                return a.url, size
    raise RuntimeError(f"no current file under {official} ({p.errors})")


_PLACES = {}            # host -> (country, at), filled from the list below


GENERIC_TLDS = {"io", "co", "me", "tv", "cc", "ai", "ws", "fm", "ly", "to", "gg", "sh", "ac", "la", "nu", "su", "eu"}


def _country_cities():
    """{country code: [lat, lon]} of each country's first zone in the system's zone.tab (its
    main city), for mirrors placed only by country."""
    out = {}
    for tab in T.ZONE_TABS[:1] + T.ZONE_TABS[2:3]:
        try:
            lines = Path(tab).read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            parts = line.split("\t")
            if line.startswith("#") or len(parts) < 3 or parts[0] in out:
                continue
            m = re.fullmatch(r"([+-]\d{4,6})([+-]\d{5,7})", parts[1])
            if m:
                out[parts[0]] = [round(T._zone_degrees(m.group(1), 2), 2), round(T._zone_degrees(m.group(2), 3), 2)]
    return out


CITIES = _country_cities()


def _known_places():
    """{host: (country, at)} from the mirrors already in the list: placed once, kept."""
    data = json.loads((ROOT / "definitions" / "os.json").read_text(encoding="utf-8"))
    return {T.mirror_host(m["url"]): (m["country"], m["at"])
            for e in data["entries"].values() for m in T.entry_mirrors(e)}


_PLACES.update(_known_places())


def _geoip(host):
    """(country, [lat, lon]) by GeoIP (ipinfo.io, else ipapi.co), or None."""
    try:
        ip = socket.gethostbyname(host)
    except OSError:
        return None
    for url, read in ((GEOIP.format(ip=ip), lambda g: (g["country"], g["loc"].split(","))),
                      (f"https://ipapi.co/{ip}/json/", lambda g: (g["country_code"], (g["latitude"], g["longitude"])))):
        try:
            country, (lat, lon) = read(json.loads(_get(url, timeout=20)))
            return country.upper(), [round(float(lat), 2), round(float(lon), 2)]
        except Exception:
            continue
    return None


def _place(host, country=""):
    """(country, [lat, lon]) of a server, once per host: what the list already says, else GeoIP,
    else its country (from the project's list or the host's country domain) at that country's
    main city."""
    if host not in _PLACES:
        found = _geoip(host)
        if not found:
            tld = host.rsplit(".", 1)[-1].upper()
            country = country or (tld if len(tld) == 2 and tld.lower() not in GENERIC_TLDS and tld in CITIES else "")
            if tld == "UK":
                country = country or "GB"
            found = (country, CITIES[country]) if country in CITIES else None
        _PLACES[host] = found
    return _PLACES[host]


def _check(base, country, at, official, url, size):
    """The mirror's list item, or None if it doesn't serve the file over https at that size."""
    template = "{path}" in base
    if not base.startswith("https://") or (not template and T.mirror_host(base) == T.mirror_host(official)):
        return None
    link = base.replace("{path}", url[len(official):]) if template else base + url[len(official):]
    name = re.search(r"use_mirror=([a-z0-9-]+)", base).group(1) if template else ""
    for attempt in range(3):                 # a dropped connection gets two more tries
        try:
            req = urllib.request.Request(link, headers=UA, method="HEAD")
            with urllib.request.urlopen(req, timeout=30) as r:
                if r.status != 200 or (size and int(r.headers.get("Content-Length") or 0) != size):
                    return None
                if urllib.parse.urlsplit(r.geturl()).scheme != "https" or "text/html" in (r.headers.get("Content-Type") or ""):
                    return None
            break
        except urllib.error.HTTPError:
            return None                      # it answered: it doesn't have the file
        except Exception:
            if attempt == 2:
                return None
    if not at or not country:
        found = _place(f"{name}.dl.sourceforge.net" if template else T.mirror_host(base), country)
        if not found:
            return None
        country, at = country or found[0], at or found[1]
    if not T.continent_of(country):
        return None
    item = {"url": base, "country": country.upper(), "at": at}
    return dict(item, name=name) if template else item


def build(eid, entry):
    official, find, redirect = SOURCES[eid]
    url, size = _test_file(eid, entry, official)
    found = {}
    for base, country, at in find(official, url):
        found.setdefault(base, (country, at))
    print(f"{eid}: {len(found)} candidates; testing with {url.rsplit('/', 1)[-1]}", flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        items = [i for i in pool.map(lambda b: _check(b, *found[b], official, url, size), found) if i]
    seen, kept = set(), []
    for item in sorted(items, key=lambda i: (i["country"], i["url"])):
        host = T.mirror_id(item)
        if host not in seen:
            seen.add(host)
            kept.append(item)
    print(f"  {len(kept)} serve it over https", flush=True)
    return {"official": official, "redirect": redirect, "list": kept} if kept else None


def main(ids):
    path = ROOT / "definitions" / "os.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for eid in ids:
        try:
            mirrors = build(eid, data["entries"][eid])
        except Exception as e:
            print(f"{eid}: skipped: {e}", flush=True)
            continue
        old = len((data["entries"][eid].get("mirrors") or {}).get("list") or [])
        if mirrors and len(mirrors["list"]) < 0.6 * old:
            print(f"  kept the list from before ({old} mirrors): far fewer answered this time (a network problem?)")
            continue
        if mirrors:
            data["entries"][eid]["mirrors"] = mirrors
            path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")     # after each, in case of a stop
    subprocess.run([sys.executable, str(ROOT / "scripts" / "format_list.py")], check=True)


if __name__ == "__main__":
    main(sys.argv[1:] or list(SOURCES))
