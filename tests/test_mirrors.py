# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""mirrors.py: the list check, the modes, where you are, continents, speeds, the kept choice.
Downloading from a mirror and the failover are in test_update.py."""
import _isolate  # noqa: F401  (first: throwaway settings folders)
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from ostracker import tracker as T  # noqa: E402

ENTRY = {"name": "Test", "mirrors": {"official": "https://cdimage.example.org/cd/", "list": [
    {"url": "https://ftp.example.de/cd/", "country": "DE", "at": [49.6, 11.0]},
    {"url": "https://ftp.example.fr/cd/", "country": "FR", "at": [48.9, 2.3]},
    {"url": "https://mirror.example.jp/cd/", "country": "JP", "at": [35.7, 139.7]},
    {"url": "https://mirror.example.us/cd/", "country": "US", "at": [40.7, -74.0]}]}}
TAB = "# comment\nDE\t+5230+01322\tEurope/Berlin\nUS\t+404251-0740023\tAmerica/New_York\nJP\t+353916+1394441\tAsia/Tokyo\n"


class Mirrors(unittest.TestCase):
    def setUp(self):
        for name in ("location.json", "mirrors.json", "mirror_speeds.json"):
            T._mirror_cache_file(name).unlink(missing_ok=True)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        tab = Path(tmp.name) / "zone.tab"
        tab.write_text(TAB)
        for p in (mock.patch.object(T, "ZONE_TABS", (str(tab),)), mock.patch.dict(os.environ, {"TZ": "Europe/Berlin"})):
            p.start()
            self.addCleanup(p.stop)

    def test_list_check(self):
        T.check_mirrors("test", ENTRY)
        T.check_mirrors("test", {"mirrors": dict(ENTRY["mirrors"], redirect=True)})
        T.check_mirrors("test", {})
        bad = [{"official": "https://x/", "list": []},
               {"official": "https://x/", "redirect": "yes", "list": [{"url": "https://m/", "country": "DE", "at": [1, 2]}]},
               {"official": "https://x/", "list": [{"url": "http://m/", "country": "DE", "at": [1, 2]}]},
               {"official": "https://x/", "list": [{"url": "https://m/", "country": "Germany", "at": [1, 2]}]},
               {"official": "https://x/", "list": [{"url": "https://m/", "country": "ZZ", "at": [1, 2]}]},
               {"official": "https://x/", "list": [{"url": "https://m/", "country": "DE", "at": [91, 2]}]},
               {"official": "https://x/", "list": [{"url": "https://m", "country": "DE", "at": [1, 2]}]},
               {"official": "https://x/", "list": [{"url": "https://x/m/", "country": "DE", "at": [1, 2]}]},
               {"official": "https://x/", "list": [{"url": "https://m/a/", "country": "DE", "at": [1, 2]},
                                                   {"url": "https://m/b/", "country": "DE", "at": [1, 2]}]}]
        for m in bad:
            with self.assertRaises(T.ListError, msg=m):
                T.check_mirrors("test", {"mirrors": m})

    def test_links_and_labels(self):
        self.assertEqual(T.mirror_url(ENTRY, "https://ftp.example.de/cd/", "https://cdimage.example.org/cd/13/a.iso"),
                         "https://ftp.example.de/cd/13/a.iso")
        self.assertIsNone(T.mirror_url(ENTRY, "https://ftp.example.de/cd/", "https://cdimage.example.org/archive/a.iso"))
        self.assertEqual(T.mirror_base(ENTRY, "ftp.example.fr"), "https://ftp.example.fr/cd/")
        self.assertEqual(T.mirror_base(ENTRY, "official"), "")
        self.assertIn("own server", T.official_label(ENTRY))
        self.assertIn("redirect", T.official_label({"mirrors": dict(ENTRY["mirrors"], redirect=True)}))

    def test_named_mirror_through_the_project(self):
        # SourceForge: a mirror reached with ?use_mirror=, known by its name
        sf = {"name": "netix", "url": "https://downloads.sourceforge.net/project/{path}?use_mirror=netix",
              "country": "BG", "at": [42.7, 23.3]}
        e = {"mirrors": {"official": "https://downloads.sourceforge.net/project/", "redirect": True, "list": [sf]}}
        T.check_mirrors("sf", e)
        self.assertEqual(T.mirror_url(e, sf["url"], "https://downloads.sourceforge.net/project/gparted/a.zip"),
                         "https://downloads.sourceforge.net/project/gparted/a.zip?use_mirror=netix")
        self.assertEqual(T.mirror_base(e, "netix"), sf["url"])
        self.assertEqual(T.base_name(e, sf["url"]), "netix")
        with self.assertRaises(T.ListError):
            T.check_mirrors("sf", {"mirrors": dict(e["mirrors"], list=[dict(sf, name="")])})

    def test_continents(self):
        self.assertEqual([T.continent_of(c) for c in ("DE", "us", "BR", "JP", "AU", "ZA", "ZZ")],
                         ["EU", "NA", "SA", "AS", "OC", "AF", ""])

    def test_nearest_first(self):
        berlin = (52.52, 13.40)
        self.assertEqual([T.mirror_host(m["url"]) for _, m in T.nearest_mirrors(ENTRY, berlin, 2)],
                         ["ftp.example.de", "ftp.example.fr"])
        self.assertAlmostEqual(T.km_between(berlin, (48.86, 2.35)), 878, delta=5)     # Berlin to Paris

    def test_time_zone(self):
        lat, lon, how, country = T.timezone_place("America/New_York")
        self.assertEqual((round(lat, 2), round(lon, 2), how, country), (40.71, -74.01, "time zone (America/New_York)", "US"))
        self.assertIsNone(T.timezone_place("Mars/Olympus"))
        self.assertEqual(T.system_zone(), "Europe/Berlin")
        # timezone and manual never ask GeoIP
        with mock.patch.object(T, "http_open", side_effect=AssertionError("went online")):
            for mode in ("timezone", "manual"):
                self.assertEqual(T.find_location({"mirror_mode": mode})[2:], ("time zone (Europe/Berlin)", "DE"))
            self.assertEqual(T.your_continent({"mirror_mode": "manual"}), "EU")

    def test_geoip_kept_for_a_while(self):
        answers = []

        def http_open(url, **kw):
            answers.append(url)
            if "ipinfo" in url:
                raise OSError("down")
            return io.BytesIO(json.dumps({"latitude": 35.6, "longitude": 139.6, "country_code": "JP"}).encode())
        with mock.patch.object(T, "http_open", http_open):
            self.assertEqual(T.find_location({"mirror_mode": "geoip"}), (35.6, 139.6, "GeoIP (ipapi.co)", "JP"))
            self.assertEqual(T.find_location({"mirror_mode": "geoip"})[:2], (35.6, 139.6))
        self.assertEqual(len(answers), 2)                     # ipinfo failed, ipapi answered; then kept
        with mock.patch.object(T, "http_open", side_effect=AssertionError("went online")):
            self.assertEqual(T.your_continent({"mirror_mode": "geoip"}), "AS")              # pages: no request
        with mock.patch.object(T, "http_open", side_effect=OSError("offline")):
            self.assertEqual(T.find_location({"mirror_mode": "geoip"}, fresh=True)[2], "time zone (Europe/Berlin)")

    def test_automatic_choice_is_kept(self):
        timed = []

        def probe(url, tries=None):
            timed.append(url)
            return {"ftp.example.de": 0.2, "cdimage.example.org": 0.9}.get(T.mirror_host(url))
        settings = {"mirror_mode": "timezone"}
        url = ["https://cdimage.example.org/cd/13/a.iso"]
        with mock.patch.object(T, "probe_mirror", probe):
            self.assertEqual(T.choose_mirror("test", ENTRY, settings, url), "https://ftp.example.de/cd/")
            self.assertEqual(len(timed), 1 + T.MIRROR_CANDIDATES)          # the official server and the 4 nearest
            self.assertEqual(T.choose_mirror("test", ENTRY, settings, url), "https://ftp.example.de/cd/")
            self.assertEqual(len(timed), 5)                                 # kept: not timed again
            self.assertEqual(T.in_use("test", ENTRY, settings), ("ftp.example.de", "automatic"))
            with mock.patch.dict(os.environ, {"TZ": "Asia/Tokyo"}):
                T.choose_mirror("test", ENTRY, settings, url)
            self.assertGreater(len(timed), 5)                               # somewhere else: timed again
            T.forget_mirror("test")
            with mock.patch.object(T, "probe_mirror", lambda u, tries=None: None):
                self.assertEqual(T.choose_mirror("test", ENTRY, settings, url), "")     # none has it
        with mock.patch.dict(os.environ, {"TZ": ""}), mock.patch.object(T, "system_zone", lambda: ""):
            T.forget_mirror("test")
            self.assertEqual(T.choose_mirror("test", ENTRY, settings, url), "")         # nowhere known

    def test_region(self):
        timed = []

        def probe(url, tries=None):
            timed.append(T.mirror_host(url))
            return {"mirror.example.us": 0.1, "cdimage.example.org": 0.4}.get(T.mirror_host(url))
        url = ["https://cdimage.example.org/cd/13/a.iso"]
        with mock.patch.object(T, "probe_mirror", probe):
            got = T.choose_mirror("test", ENTRY, {"mirror_mode": "region", "mirror_region": "NA"}, url)
        self.assertEqual(got, "https://mirror.example.us/cd/")
        self.assertEqual(sorted(timed), ["cdimage.example.org", "mirror.example.us"])   # that region's only
        self.assertEqual(T.your_continent({"mirror_mode": "region", "mirror_region": "NA"}), "NA")
        self.assertEqual(T.mirror_region({}), "EU")                     # no region chosen: your time zone's
        with mock.patch.object(T, "probe_mirror", side_effect=AssertionError("timed")):
            self.assertEqual(T.choose_mirror("test", ENTRY, {}, url), "")    # official: the default

    def test_typical_download_speed(self):
        self.assertIsNone(T.typical_download_speed())
        for speed in (5e6, 1e6, 20e6):
            T.record_download_speed(speed)
        self.assertEqual(T.typical_download_speed(), 5e6)
        T._mirror_cache_file("download_speeds.json").unlink()

    def test_manual(self):
        url = ["https://cdimage.example.org/cd/13/a.iso"]
        with mock.patch.object(T, "probe_mirror", side_effect=AssertionError("timed")):
            manual = {"mirror_mode": "manual"}
            self.assertEqual(T.choose_mirror("test", ENTRY, manual, url), "")           # no pick: official
            self.assertEqual(T.in_use("test", ENTRY, manual), ("cdimage.example.org", "official"))
            manual["mirror"] = {"test": "mirror.example.jp"}
            self.assertEqual(T.choose_mirror("test", ENTRY, manual, url), "https://mirror.example.jp/cd/")
            self.assertEqual(T.in_use("test", ENTRY, manual), ("mirror.example.jp", "picked"))
            manual["mirror"] = {"test": "gone.example"}
            self.assertEqual(T.choose_mirror("test", ENTRY, manual, url, say=lambda s: None), "")

    def test_speeds_and_groups(self):
        times = {"ftp.example.de": 0.3, "ftp.example.fr": 0.1, "mirror.example.us": None, "official": 0.5}
        with mock.patch.object(T, "probe_mirror", lambda u, tries=None: times.get(T.mirror_host(u), times["official"])
                               if T.mirror_host(u) != "mirror.example.jp" else 0.9):
            got = T.measure_speeds("test", ENTRY, "https://cdimage.example.org/cd/13/a.iso")
        self.assertEqual(got["official"], 0.5)
        self.assertEqual(T.saved_speeds("test")["file"], "a.iso")
        groups = T.mirror_groups(ENTRY, {"mirror_mode": "manual"}, T.saved_speeds("test")["times"])
        self.assertEqual(groups, [("Europe", [("ftp.example.fr", "FR", 0.1), ("ftp.example.de", "DE", 0.3)]),
                                  ("Asia", [("mirror.example.jp", "JP", 0.9)]),
                                  ("North America", [("mirror.example.us", "US", None)])])

    def test_failover_bases(self):
        times = {"ftp.example.de": None, "ftp.example.fr": 0.4, "cdimage.example.org": 0.2}
        with mock.patch.object(T, "probe_mirror", lambda u, tries=None: times.get(T.mirror_host(u))):
            got = T.failover_bases("test", ENTRY, {"mirror_mode": "manual"}, "https://cdimage.example.org/cd/a.iso",
                                   "https://ftp.example.de/cd/")
        # Europe's mirrors (not the one that failed) and the official server, fastest first
        self.assertEqual(got, ["", "https://ftp.example.fr/cd/"])

    def test_command_line(self):
        entries = {"test": dict(ENTRY, kind="linux", section="distributions", editions=[], channels={})}
        cli = sys.modules["ostracker.cli"]

        def run(*args):
            try:
                with mock.patch("builtins.print"):
                    return T.main(list(args))
            except SystemExit as e:
                return e.code
        with mock.patch.object(cli, "_entries", lambda: entries), \
                mock.patch.object(T, "http_open", side_effect=AssertionError("went online")):
            self.assertEqual(T.mirror_mode(T.load_settings()), "official")           # the default
            self.assertIn("Give the region too", run("mirror", "mode", "region"))
            self.assertEqual(run("mirror", "mode", "region", "na"), 0)
            s = T.load_settings()
            self.assertEqual((s["mirror_mode"], s["mirror_region"]), ("region", "NA"))
            self.assertEqual(run("mirror", "slow", "2.5"), 0)
            self.assertEqual(T.min_speed(T.load_settings()), 2_500_000)
            self.assertIn("MB/s", run("mirror", "slow", "fast"))
            self.assertEqual(run("mirror", "slow", "off"), 0)
            self.assertIsNone(T.min_speed(T.load_settings()))
            self.assertEqual(run("mirror", "mode", "manual"), 0)
            self.assertEqual(T.load_settings()["mirror_mode"], "manual")
            self.assertIn("Give one of", run("mirror", "mode", "fastest"))
            self.assertEqual(run("mirror", "test", "ftp.example.fr"), 0)
            self.assertEqual(T.load_settings()["mirror"], {"test": "ftp.example.fr"})
            self.assertIn("has no mirror", run("mirror", "test", "evil.example"))
            self.assertEqual(run("mirror", "test", "official"), 0)
            self.assertEqual(run("mirror", "test"), 0)
            self.assertEqual(run("mirror"), 0)


if __name__ == "__main__":
    unittest.main()
