# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Mirrors: which server an entry's images are downloaded from.

An entry whose project has official mirrors lists them (os.json):

    "mirrors": {"official": "https://cdimage.debian.org/debian-cd/",
                "redirect": false,
                "list": [{"url": "https://ftp.fau.de/debian-cd/", "country": "DE", "at": [49.57, 11.03]}, ...]}

A file whose link starts with "official" can come from a mirror instead: the same path under the
mirror's url. A mirror reached through the project's own address instead (SourceForge's
"?use_mirror=") gives its url as a template, "{path}" standing for that path, and a "name":
    {"name": "netix", "url": "https://downloads.sourceforge.net/project/{path}?use_mirror=netix", ...}
A mirror is known by its name, else its host name (settings, the command line, the pop-up). "redirect": true says the official address is the project's own redirect to a
mirror near you (Fedora's download.fedoraproject.org), which is then one of the choices.
**Only images come from a mirror.** Checksum files and signatures always come from the official
server, so a mirror can't change what's accepted.

How the mirror is chosen (settings.json "mirror_mode", the same for every system):
    "official"  (the default) the official server: no mirror, nothing timed, nothing sent anywhere
    "geoip"     automatic: where you are by GeoIP (GEOIP_SERVICES, kept LOCATION_KEEP_DAYS days;
                the time zone's place if none answers), then the MIRROR_CANDIDATES nearest
                mirrors and the official server are timed (HEAD requests) and the fastest that
                has the file is used, kept MIRROR_KEEP_DAYS days
    "timezone"  the same, with the place of your time zone (zone.tab): nothing is sent anywhere
    "region"    the fastest of a continent's mirrors (settings.json "mirror_region", else your
                time zone's continent): up to REGION_CANDIDATES of them are timed
    "manual"    your pick per system (settings.json "mirror": {"debian": "ftp.fau.de"}); a system
                without a pick uses the official server. Regions (continents) come from your
                time zone.

Failover: when a download from the chosen server fails (or doesn't match the official checksum),
that one file comes from the fastest server that works: the mirrors near you (your continent's,
nearest first) and the official server, timed then and tried fastest first. The official
server is used only when it's the fastest. With a minimum speed (settings.json
"mirror_min_speed", MB/s), a server that stays below it for a while is switched the same way;
after SLOW_SWITCHES servers too slow, the file finishes from the fastest one seen. Your choice
stays; each switch is logged. A download you stop yourself (the web app's Pause, Cancel,
Remove) stops at once.

Speeds for the pickers (the web app's Mirrors pop-up, `ostracker mirror <id>`): every mirror of a
system is asked for one current file (`measure_speeds`), kept in the cache's mirror_speeds.json.
"""
import concurrent.futures
import json
import math
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import urllib.parse

MODES = ("official", "geoip", "timezone", "region", "manual")
DEFAULT_MODE = "official"
REGION_CANDIDATES = 16           # a region's mirrors timed in region mode (the nearest, when you're placed)
SLOW_WINDOW = 30                 # seconds below the minimum speed before a download switches servers
SLOW_SWITCHES = 3                # other servers tried before finishing from the fastest one seen
MIRROR_CANDIDATES = 4            # nearest mirrors timed in the automatic modes, besides the official server
FAILOVER_CANDIDATES = 6          # nearest mirrors timed when a download fails
MIRROR_TRIES = 2                 # HEAD requests per server when choosing; the best time counts
MIRROR_TIMEOUT = 5               # seconds a server gets to answer
MIRROR_KEEP_DAYS = 7             # an automatic choice is timed again after this
LOCATION_KEEP_DAYS = 7           # GeoIP is asked again after this
SPEED_WORKERS = 16               # servers timed at once by measure_speeds
# GeoIP services, tried in order: (link, how to read the place from its answer)
GEOIP_SERVICES = (("https://ipinfo.io/json", "loc"), ("https://ipapi.co/json/", "latitude,longitude"))
ZONE_TABS = ("/usr/share/zoneinfo/zone.tab", "/usr/share/zoneinfo/zone1970.tab",
             "/etc/zoneinfo/zone.tab", "/etc/zoneinfo/zone1970.tab")      # the second pair: NixOS
OFFICIAL = "official"

CONTINENTS = {"EU": "Europe", "NA": "North America", "SA": "South America", "AS": "Asia",
              "OC": "Oceania", "AF": "Africa", "AN": "Antarctica"}
_COUNTRIES = {
    "EU": "AD AL AT AX BA BE BG BY CH CY CZ DE DK EE ES FI FO FR GB GG GI GR HR HU IE IM IS IT JE "
          "LI LT LU LV MC MD ME MK MT NL NO PL PT RO RS RU SE SI SJ SK SM UA VA XK",
    "NA": "AG AI AW BB BL BM BQ BS BZ CA CR CU CW DM DO GD GL GP GT HN HT JM KN KY LC MF MQ MS MX "
          "NI PA PM PR SV SX TC TT US VC VG VI",
    "SA": "AR BO BR CL CO EC FK GF GY PE PY SR UY VE",
    "AS": "AE AF AM AZ BD BH BN BT CN GE HK ID IL IN IQ IR JO JP KG KH KP KR KW KZ LA LB LK MM MN "
          "MO MV MY NP OM PH PK PS QA SA SG SY TH TJ TL TM TR TW UZ VN YE",
    "OC": "AS AU CK FJ FM GU KI MH MP NC NF NR NU NZ PF PG PN PW SB TK TO TV UM VU WF WS",
    "AF": "AO BF BI BJ BW CD CF CG CI CM CV DJ DZ EG EH ER ET GA GH GM GN GQ GW KE KM LR LS LY MA "
          "MG ML MR MU MW MZ NA NE NG RE RW SC SD SH SL SN SO SS ST SZ TD TG TN TZ UG YT ZA ZM ZW",
    "AN": "AQ BV GS HM TF",
}
_CONTINENT_OF = {c: k for k, codes in _COUNTRIES.items() for c in codes.split()}


def mirror_region(settings):
    """The continent code region mode uses: settings.json "mirror_region", else your time zone's."""
    region = str(settings.get("mirror_region") or "").upper()
    if region in CONTINENTS:
        return region
    place = timezone_place()
    return continent_of(place[3]) if place else ""


def min_speed(settings):
    """The minimum download speed in bytes a second (settings.json "mirror_min_speed", MB/s),
    or None when off."""
    value = settings.get("mirror_min_speed")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return float(value) * 1_000_000
    return None


def continent_of(country):
    """A country code's continent code (EU, NA...), "" if unknown."""
    return _CONTINENT_OF.get(str(country or "").upper(), "")


# --------------------------------------------------------------------------
# The list's mirrors
# --------------------------------------------------------------------------
def mirror_host(url):
    """A mirror's name, as settings.json and the command line use it: its host name."""
    return (urllib.parse.urlsplit(url).hostname or "").lower()


def mirror_id(item):
    """A mirror's name: its "name", else its host name."""
    return item.get("name") or mirror_host(item["url"])


def base_name(entry, base):
    """The name of the mirror whose url is `base` ("" = the official server's host)."""
    if not base:
        return official_host(entry)
    return next((mirror_id(m) for m in entry_mirrors(entry) if m["url"] == base), mirror_host(base))


def entry_mirrors(entry):
    """The entry's mirrors (list items), [] when it has none."""
    return list((entry.get("mirrors") or {}).get("list") or [])


def official_host(entry):
    return mirror_host((entry.get("mirrors") or {}).get("official", ""))


def official_label(entry):
    """How the official choice is shown: the project's server, or its redirect."""
    if (entry.get("mirrors") or {}).get("redirect"):
        return f"{official_host(entry)} (the project's redirect to a mirror near you)"
    return f"{official_host(entry)} (the project's own server)"


def mirror_base(entry, host):
    """A mirror's url from its host name; "" for official or an unknown name."""
    return next((m["url"] for m in entry_mirrors(entry) if mirror_id(m) == host), "")


def mirror_url(entry, base, url):
    """`url` (an official link) on the mirror whose url is `base`; None if it isn't under the
    official prefix (Debian's old releases in cdimage/archive/: only on the official server)."""
    official = (entry.get("mirrors") or {}).get("official", "")
    if not base or not official or not url.startswith(official):
        return None
    rest = url[len(official):]
    return base.replace("{path}", rest) if "{path}" in base else base + rest


def check_mirrors(eid, entry):
    """The list check for an entry's "mirrors"; raises ListError."""
    m = entry.get("mirrors")
    if m is None:
        return
    if not isinstance(m, dict) or not {"official", "list"} <= set(m) <= {"official", "list", "redirect"} \
            or not isinstance(m["list"], list) or not m["list"] or not isinstance(m.get("redirect", False), bool):
        raise _lists.ListError(f"{eid}: mirrors is {{official, list}} (and maybe redirect: true)")
    _lists._https(f"{eid}: mirrors official", m["official"])
    seen = {mirror_host(m["official"])}
    for item in m["list"]:
        if not isinstance(item, dict) or not {"url", "country", "at"} <= set(item) <= {"url", "country", "at", "name"}:
            raise _lists.ListError(f"{eid}: each mirror is {{url, country, at}} (and maybe name)")
        _lists._https(f"{eid}: mirror", item["url"])
        template = "{path}" in item["url"]
        if template and not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", str(item.get("name", ""))):
            raise _lists.ListError(f"{eid}: a mirror with {{path}} in its url needs a name ({item['url']})")
        if (not template and not item["url"].endswith("/")) or not m["official"].endswith("/"):
            raise _lists.ListError(f"{eid}: mirror links end with / ({item['url']})")
        if not continent_of(item["country"]):
            raise _lists.ListError(f"{eid}: a mirror's country is a known two-letter code ({item['url']})")
        at = item["at"]
        if not (isinstance(at, list) and len(at) == 2 and all(isinstance(x, (int, float)) for x in at)
                and -90 <= at[0] <= 90 and -180 <= at[1] <= 180):
            raise _lists.ListError(f"{eid}: a mirror's at is [latitude, longitude] ({item['url']})")
        host = mirror_id(item)
        if host in seen:
            raise _lists.ListError(f"{eid}: mirror {host} is listed twice (or is the official server)")
        seen.add(host)


# --------------------------------------------------------------------------
# Where you are
# --------------------------------------------------------------------------
def mirror_mode(settings):
    mode = settings.get("mirror_mode")
    return mode if mode in MODES else DEFAULT_MODE


def parse_place(text):
    """(lat, lon) from "52.52,13.40", or None."""
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", str(text or ""))
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def find_location(settings, fresh=False, online=True):
    """Where you are for the mode: (lat, lon, how, country) or None. GeoIP only in geoip mode
    (`online` False: its last answer however old, never a request: for pages that mustn't
    wait); otherwise, and when GeoIP has nothing, the time zone's place."""
    if mirror_mode(settings) == "geoip":
        found = _geoip_place(fresh) if online else _saved_geoip()
        if found:
            return found
    return timezone_place()


def your_continent(settings, online=False):
    """Your continent code: the chosen region in region mode, GeoIP's country in geoip mode,
    else your time zone's."""
    if mirror_mode(settings) == "region":
        return mirror_region(settings)
    place = find_location(settings, online=online)
    if place and not place[3]:                # a place saved without a country (by a development build)
        place = timezone_place()
    return continent_of(place[3]) if place else ""


def _mirror_cache_file(name):
    return _appdata.app_dirs()[1] / name


def _read_mirror_cache(name):
    try:
        data = json.loads(_mirror_cache_file(name).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_mirror_cache(name, data):
    path = _mirror_cache_file(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    _common.write_safely(path, json.dumps(data, indent=1) + "\n")


def _utc_now():
    return datetime.now(timezone.utc)


def _still_fresh(stamp, days):
    try:
        return _utc_now() - datetime.fromisoformat(stamp) < timedelta(days=days)
    except (TypeError, ValueError):
        return False


def _saved_geoip():
    saved = _read_mirror_cache("location.json")
    place = parse_place(saved.get("at"))
    return (place[0], place[1], saved.get("how", "GeoIP"), saved.get("country", "")) if place else None


def _geoip_place(fresh=False):
    saved = _read_mirror_cache("location.json")
    if not fresh and _still_fresh(saved.get("when"), LOCATION_KEEP_DAYS) and saved.get("country") and _saved_geoip():
        return _saved_geoip()
    for url, fields in GEOIP_SERVICES:
        try:
            with _net.http_open(url, retries=1, timeout=10, plain_ua=True) as r:
                data = json.loads(r.read())
            if "," in fields:
                place = parse_place(",".join(str(data.get(f)) for f in fields.split(",")))
            else:
                place = parse_place(data.get(fields))
        except Exception as e:
            _logs.LOG.info(f"GeoIP: {url}: {e}")
            continue
        if place:
            how = f"GeoIP ({mirror_host(url)})"
            country = str(data.get("country") or data.get("country_code") or "").upper()
            _write_mirror_cache("location.json", {"at": f"{place[0]},{place[1]}", "how": how, "country": country,
                                                  "when": _utc_now().isoformat()})
            return place[0], place[1], how, country
    return None


def system_zone():
    """The system's time zone name (Europe/Berlin), or ""."""
    tz = os.environ.get("TZ", "").lstrip(":")
    if "/" in tz and not tz.startswith("/"):
        return tz
    try:
        text = Path("/etc/timezone").read_text(encoding="utf-8").strip()
        if "/" in text:
            return text
    except OSError:
        pass
    try:
        target = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in target:
            return target.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return ""


def _zone_degrees(text, degrees):
    """zone.tab's +DDMM[SS] / +DDDMM[SS] as decimal degrees."""
    sign = -1 if text[0] == "-" else 1
    d = text[1:]
    deg, rest = int(d[:degrees]), d[degrees:]
    minutes, seconds = int(rest[:2]), int(rest[2:4] or 0)
    return sign * (deg + minutes / 60 + seconds / 3600)


def timezone_place(zone=None, tabs=None):
    """(lat, lon, how, country) of a time zone's main city, from the system's zone.tab; None if
    unknown."""
    zone = zone or system_zone()
    if not zone:
        return None
    for tab in tabs or ZONE_TABS:
        try:
            lines = Path(tab).read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            parts = line.split("\t")
            if line.startswith("#") or len(parts) < 3 or parts[2] != zone:
                continue
            m = re.fullmatch(r"([+-]\d{4,6})([+-]\d{5,7})", parts[1])
            if m:
                return (_zone_degrees(m.group(1), 2), _zone_degrees(m.group(2), 3), f"time zone ({zone})",
                        parts[0].split(",")[0])
    return None


def km_between(a, b):
    """Great-circle distance in km between two (lat, lon)."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(min(1, math.sqrt(h)))


def nearest_mirrors(entry, place, n=None):
    """The entry's mirrors nearest `place` first, as (km, item); the first n if given."""
    out = sorted(((km_between(place, item["at"]), item) for item in entry_mirrors(entry)), key=lambda x: x[0])
    return out[:n] if n else out


# --------------------------------------------------------------------------
# Timing
# --------------------------------------------------------------------------
def probe_mirror(url, tries=None):
    """Seconds a server takes to answer a HEAD request for `url` (the best of `tries`), or None
    if it doesn't have the file (or doesn't answer in time)."""
    best = None
    for _ in range(tries or MIRROR_TRIES):
        start = time.monotonic()
        try:
            with _net.http_open(url, retries=1, timeout=MIRROR_TIMEOUT, method="HEAD") as r:
                if r.status != 200 or "text/html" in (r.headers.get("Content-Type") or ""):
                    return None
        except Exception:
            return None
        took = time.monotonic() - start
        best = took if best is None else min(best, took)
    return best


def time_bases(entry, url, bases, tries=None):
    """{base: seconds or None} for each base ("" = the official server), all asked for `url`."""
    links = {b: (mirror_url(entry, b, url) if b else url) for b in bases}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(SPEED_WORKERS, max(1, len(links)))) as pool:
        times = list(pool.map(lambda b: probe_mirror(links[b], tries) if links[b] else None, links))
    return dict(zip(links, times))


def _fastest(timed):
    """Bases that answered, fastest first."""
    return [b for b, t in sorted((bt for bt in timed.items() if bt[1] is not None), key=lambda bt: bt[1])]


def measure_speeds(eid, entry, url):
    """Time every mirror of an entry and its official server for `url` (one request each), and
    keep the result (mirror_speeds.json). Returns {host or "official": seconds or None}."""
    bases = [""] + [m["url"] for m in entry_mirrors(entry)]
    timed = time_bases(entry, url, bases, tries=1)
    times = {(base_name(entry, b) if b else OFFICIAL): t for b, t in timed.items()}
    saved = _read_mirror_cache("mirror_speeds.json")
    saved[eid] = {"when": _utc_now().isoformat(), "file": url.rsplit("/", 1)[-1], "times": times}
    _write_mirror_cache("mirror_speeds.json", saved)
    return times


def probe_link(eid, entry, settings):
    """A current image of an entry that its mirrors carry, to time them with (its followed
    editions, else its main one). Looks it up at the source; RuntimeError if there's none."""
    follow = settings["follow"].get(eid) or {"channels": [_lists.first_channel(entry)],
                                             "editions": [_lists.main_edition(entry)], "lines": None}
    temp = dict(settings, follow={**settings["follow"], eid: follow})
    p = _process.plan(eid, entry, temp, settings.get("root") or ".")
    first = entry_mirrors(entry)[0]["url"]
    urls = [a.url for r, _ in p.releases for a in r.assets if mirror_url(entry, first, a.url)]
    if urls:
        return urls[0]
    if p.errors:
        raise RuntimeError(f"couldn't look up {entry.get('name', eid)}'s current files: {p.errors[0][1]}")
    raise RuntimeError("nothing current to time with: no file of it is on its mirrors")


def saved_speeds(eid):
    """{"when", "file", "times"} from the last measure_speeds, or {}."""
    return _read_mirror_cache("mirror_speeds.json").get(eid) or {}


def mirror_groups(entry, settings, times=None):
    """The entry's mirrors for a picker: [(continent name, [(host, country, seconds or None)])],
    your continent first, then the others by name; each fastest first (not timed or no answer
    last, then by name)."""
    mine = your_continent(settings)
    groups = {}
    for m in entry_mirrors(entry):
        host = mirror_id(m)
        groups.setdefault(continent_of(m["country"]), []).append((host, m["country"], (times or {}).get(host)))
    out = []
    for code in sorted(groups, key=lambda c: (c != mine, CONTINENTS.get(c, c))):
        rows = sorted(groups[code], key=lambda r: (r[2] is None, r[2] or 0, r[0]))
        out.append((CONTINENTS.get(code, code), rows))
    return out


# --------------------------------------------------------------------------
# Choosing
# --------------------------------------------------------------------------
def mirror_pick(settings, eid):
    """Your pick for an entry in manual mode: a host name, or "official" (also without one)."""
    return (settings.get("mirror") or {}).get(eid) or OFFICIAL


def _region_mirrors(entry, settings, place=None):
    """The entry's mirrors in your region (region mode's choice, else your continent), nearest
    first when you're placed; [] when the region isn't known or has none."""
    region = your_continent(settings)
    mirrors = [item for _, item in nearest_mirrors(entry, place[:2])] if place else entry_mirrors(entry)
    return [m for m in mirrors if continent_of(m["country"]) == region] if region else []


def choose_mirror(eid, entry, settings, urls, say=print):
    """The mirror base to download `urls` (official links) from, or "" for the official server."""
    mode = mirror_mode(settings)
    if not entry_mirrors(entry) or mode == "official":
        return ""
    if mode == "manual":
        pick = mirror_pick(settings, eid)
        if pick == OFFICIAL:
            return ""
        base = mirror_base(entry, pick)
        if not base:
            say(f"  ({entry.get('name', eid)}: mirror {pick} isn't in the list any more: using the official server)")
        return base
    probe = next((u for u in urls if mirror_url(entry, entry_mirrors(entry)[0]["url"], u)), None)
    if probe is None:                 # nothing that mirrors carry (an old release)
        return ""
    place = find_location(settings)
    if mode == "region":
        region = mirror_region(settings)
        if not region:
            return ""
        where = f"region {region}"
        candidates = _region_mirrors(entry, settings, place)[:REGION_CANDIDATES]
    else:
        if place is None:
            return ""
        where = f"{place[0]:.2f},{place[1]:.2f}"
        candidates = [item for _, item in nearest_mirrors(entry, place[:2], MIRROR_CANDIDATES)]
    saved = _read_mirror_cache("mirrors.json")
    kept = saved.get(eid) or {}
    known = {i["url"] for i in entry_mirrors(entry)} | {""}
    if kept.get("at") == where and kept.get("base") in known and _still_fresh(kept.get("when"), MIRROR_KEEP_DAYS):
        return kept["base"]
    timed = time_bases(entry, probe, [""] + [m["url"] for m in candidates], tries=1 if mode == "region" else None)
    best = next(iter(_fastest(timed)), "")
    saved[eid] = {"base": best, "at": where, "when": _utc_now().isoformat()}
    _write_mirror_cache("mirrors.json", saved)
    _logs.LOG.info(f"{eid}: mirror times from {where}: "
                   + ", ".join(f"{base_name(entry, b) if b else 'official'} {'-' if t is None else f'{t:.2f}s'}"
                               for b, t in timed.items()))
    return best


def in_use(eid, entry, settings):
    """What an entry's images come from now, without going online: (host, how). how is
    "picked", "automatic" (the kept automatic choice), "official" or "not chosen yet"."""
    if not entry_mirrors(entry) or mirror_mode(settings) == "official":
        return official_host(entry) or "", "official"
    if mirror_mode(settings) == "manual":
        pick = mirror_pick(settings, eid)
        if pick == OFFICIAL or not mirror_base(entry, pick):
            return official_host(entry), "official"
        return pick, "picked"
    kept = _read_mirror_cache("mirrors.json").get(eid)
    if not kept:
        return "", "not chosen yet"
    return base_name(entry, kept.get("base") or ""), "automatic"


def failover_bases(eid, entry, settings, url, failed=(), say=None):
    """Where else to get `url` (the servers in `failed`, bases with "" = official, are left
    out): the mirrors your mode allows (your region's, nearest first when you're placed; else
    the nearest anywhere; else those measured fastest before) and the official server, timed
    now; those that answered, fastest first."""
    failed = {failed} if isinstance(failed, str) else set(failed)
    place = find_location(settings)
    mirrors = _region_mirrors(entry, settings, place)
    if not mirrors and place:
        mirrors = [item for _, item in nearest_mirrors(entry, place[:2])]
    if not mirrors:
        times = saved_speeds(eid).get("times") or {}
        mirrors = sorted(entry_mirrors(entry), key=lambda m: (times.get(mirror_id(m)) is None, times.get(mirror_id(m)) or 0))
    bases = [b for b in [""] + [m["url"] for m in mirrors if m["url"] not in failed][:FAILOVER_CANDIDATES]
             if b not in failed]
    return _fastest(time_bases(entry, url, bases, tries=1))


def record_download_speed(speed):
    """Keep a finished download's speed (bytes a second), the last 20 (download_speeds.json)."""
    saved = _read_mirror_cache("download_speeds.json")
    speeds = (saved.get("speeds") or [])[-19:] + [round(speed)]
    _write_mirror_cache("download_speeds.json", {"speeds": speeds, "when": _utc_now().isoformat()})


def typical_download_speed():
    """The middle of your recent download speeds (bytes a second), or None before any."""
    speeds = sorted(_read_mirror_cache("download_speeds.json").get("speeds") or [])
    return speeds[len(speeds) // 2] if speeds else None


def forget_mirror(eid):
    """Time the automatic choice again next run."""
    saved = _read_mirror_cache("mirrors.json")
    if saved.pop(eid, None) is not None:
        _write_mirror_cache("mirrors.json", saved)


from . import appdata as _appdata, common as _common, lists as _lists, logs as _logs, net as _net, process as _process  # noqa: E402,F401
