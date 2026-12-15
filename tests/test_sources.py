# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""The mirror fetcher's ways of finding versions and files, against a small web server on this
computer: version folders, versions in file names, links on a page, checksum files per folder or
per image, folders shared by every CPU type, rebuilt images and respins. Offline.

Run from the project folder:  python3 -m unittest discover -s tests
"""
import _isolate  # noqa: F401  (first: throwaway settings folders)
import os
import sys
import threading
import unittest
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ostracker import tracker as T  # noqa: E402
from test_update import Mirror  # noqa: E402

H = "ab" * 32


class Sources(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Mirror)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.server.files, self.server.requests, self.server.redirects, self.server.dates = {}, [], {}, {}
        for p in (mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1"}), mock.patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def serve(self, *paths, body=b"x"):
        for path in paths:
            self.server.files[path] = body

    def entry(self, spec, editions, cpu=None):
        return {"name": "Test", "cpu": cpu or {"x86-64": "amd64"},
                "editions": [dict(e, kind="live", name=e["id"]) for e in editions], "channels": {}}

    def fetch(self, entry, spec, channel="stable", cpus=("x86-64",), line_ok=None):
        return T.fetch_mirror("test", entry, channel, spec, T.Want(list(cpus), line_ok))

    def names(self, release):
        return sorted((a.edition, a.cpu, a.name, a.version) for a in release.assets)

    def test_versions_in_file_names(self):
        self.serve("/lmde/lmde-6-cinnamon-64bit.iso", "/lmde/lmde-7-cinnamon-64bit.iso", "/lmde/sha256sum.txt")
        spec = {"versions": [{"index": self.base + "/lmde/", "match": r"^lmde-(\d+)-cinnamon", "from": "files"}],
                "checksums": "sha256sum.txt"}
        (r,) = self.fetch(self.entry(spec, [{"id": "cin", "match": r"cinnamon"}], {"x86-64": "64bit"}), spec)
        self.assertEqual((r.version, r.line), ("7", "stable"))            # one line, named after the channel
        (a,) = r.assets
        self.assertEqual((a.name, a.checksums), ("lmde-7-cinnamon-64bit.iso", self.base + "/lmde/sha256sum.txt"))

    def test_links_on_a_page_with_checksums_per_file(self):
        self.server.files["/download/"] = (
            f'<a href="{self.base}/kde/26.1.0/os-kde-26.1.0.iso">KDE</a>'
            f'<a href="/gnome/26.1.0/os-gnome-26.1.0.iso">GNOME</a>'
            f'<a href="{self.base}/kde/25.0.3/os-kde-25.0.3.iso">old</a>').encode()
        spec = {"versions": [{"index": self.base + "/download/", "match": r"/os-\w+-([\d.]+)\.iso$", "from": "links"}],
                "checksums": "{file}.sha256", "signature": "{file}.sig", "signs": "file"}
        (r,) = self.fetch(self.entry(spec, [{"id": "kde", "match": "kde"}, {"id": "gnome", "match": "gnome"}]), spec)
        self.assertEqual(r.version, "26.1.0")
        kde = next(a for a in r.assets if a.edition == "kde")
        self.assertEqual((kde.url, kde.checksums, kde.signature, kde.signs),
                         (self.base + "/kde/26.1.0/os-kde-26.1.0.iso", self.base + "/kde/26.1.0/os-kde-26.1.0.iso.sha256",
                          self.base + "/kde/26.1.0/os-kde-26.1.0.iso.sig", "file"))
        self.assertEqual(len(r.assets), 2)

    def test_per_file_checksum_only_when_listed(self):
        self.serve("/v/1.0/a.iso", "/v/1.0/a.iso.sha256", "/v/1.0/b.iso")
        spec = {"versions": [{"index": self.base + "/v/", "match": r"^([\d.]+)/$"}], "folders": ["{index}{version}/"],
                "checksums": "{file}.sha256"}
        (r,) = self.fetch(self.entry(spec, [{"id": "a", "match": r"^a\.iso$"}, {"id": "b", "match": r"^b\.iso$"}]), spec)
        sums = {a.name: a.checksums for a in r.assets}
        self.assertEqual(sums, {"a.iso": self.base + "/v/1.0/a.iso.sha256", "b.iso": ""})

    def test_folder_shared_by_cpu_types(self):
        self.serve("/k/os-2026.3/os-2026.3-installer-amd64.iso", "/k/os-2026.3/os-2026.3-installer-arm64.iso",
                   "/k/os-2026.3/SHA256SUMS")
        spec = {"versions": [{"index": self.base + "/k/", "match": r"^os-([\d.]+)/$"}], "folders": ["{index}os-{version}/"],
                "checksums": "SHA256SUMS"}
        e = self.entry(spec, [{"id": "inst", "match": "installer"}], {"x86-64": "amd64", "arm64": "arm64"})
        (r,) = self.fetch(e, spec, cpus=("x86-64", "arm64"))
        self.assertEqual([(a.cpu, a.name) for a in sorted(r.assets, key=lambda a: a.cpu)],
                         [("arm64", "os-2026.3-installer-arm64.iso"), ("x86-64", "os-2026.3-installer-amd64.iso")])

    def test_newest_build_of_each_image(self):
        self.serve("/r/9.9/Rocky-9.9-20261112.0-x86_64-boot.iso", "/r/9.9/Rocky-9.9-20261118.0-x86_64-boot.iso",
                   "/r/9.9/CHECKSUM")
        spec = {"versions": [{"index": self.base + "/r/", "match": r"^(\d+\.\d+)/$"}], "folders": ["{index}{version}/"],
                "line": r"^(\d+)\.", "checksums": "CHECKSUM"}
        (r,) = self.fetch(self.entry(spec, [{"id": "boot", "match": "boot"}], {"x86-64": "x86_64"}), spec)
        self.assertEqual([a.name for a in r.assets], ["Rocky-9.9-20261118.0-x86_64-boot.iso"])

    def test_respin_takes_the_missing_edition_from_the_version_before(self):
        self.serve("/u/24.04.5/u-24.04.5-desktop-amd64.iso", "/u/24.04.5/u-24.04.5-server-amd64.iso",
                   "/u/24.04.5.1/u-24.04.5.1-desktop-amd64.iso", "/u/24.04.5/SHA256SUMS", "/u/24.04.5.1/SHA256SUMS")
        spec = {"versions": [{"index": self.base + "/u/", "match": r"^([\d.]+)/$"}], "folders": ["{index}{version}/"],
                "line": r"^(\d+\.\d+)", "files": "-{version}-", "checksums": "SHA256SUMS"}
        (r,) = self.fetch(self.entry(spec, [{"id": "desktop", "match": "desktop"}, {"id": "server", "match": "server"}]), spec)
        self.assertEqual((r.version, r.line), ("24.04.5.1", "24.04"))
        self.assertEqual(self.names(r), [("desktop", "x86-64", "u-24.04.5.1-desktop-amd64.iso", ""),
                                         ("server", "x86-64", "u-24.04.5-server-amd64.iso", "24.04.5")])

    def test_channel_lines_are_always_followed(self):
        ok = T.line_filter({"name": "Test"}, date(2026, 12, 10))
        self.assertEqual([ok("stable", "2026.3"), ok("rolling", "2026-W50"), ok("3", "3.1"), ok("2", "2.9")],
                         [True, True, True, False])

    def test_spec_checks(self):
        good = {"source": "mirror", "versions": [{"index": "https://x/", "match": r"^(\d+)", "from": "files"}],
                "checksums": "{file}.sha256"}
        T.check_spec("t", good)
        for bad, words in ((dict(good, folders=["{index}"]), "folders goes with versions from folders"),
                           (dict(good, signs="iso"), "signs is checksums, file or inline"),
                           (dict(good, versions=[{"index": "https://x/", "match": "x", "from": "files"}]), "(group)"),
                           (dict(good, versions=[{"index": "https://x/", "match": "(x)", "from": "ftp"}]), "from: folders")):
            with self.subTest(words=words), self.assertRaises(T.ListError) as cm:
                T.check_spec("t", bad)
            self.assertIn(words, str(cm.exception))

    # The JSON fetchers

    def test_popos_build_names_in_order(self):
        import json
        def build(v, name, n):
            return json.dumps({"url": f"https://iso.example/{v}/pop-os_{v}_amd64_{name}_{n}.iso", "sha_sum": H,
                               "size": 5, "build": str(n)}).encode()
        self.server.files["/b/26.04/generic"] = build("26.04", "generic", 9)
        self.server.files["/b/22.04/intel"] = build("22.04", "intel", 58)       # older name
        spec = {"feed": self.base + "/b/{version}/{build}", "versions": ["26.04", "22.04"], "builds": ["generic|intel"]}
        e = self.entry(spec, [{"id": "generic", "match": r"_(?:generic|intel)_"}])
        r26, r22 = T.fetch_popos("p", e, "stable", spec, T.Want(["x86-64"]))
        self.assertEqual([(r.line, a.name, a.version) for r in (r26, r22) for a in r.assets],
                         [("26.04", "pop-os_26.04_amd64_generic_9.iso", "26.04-build9"),
                          ("22.04", "pop-os_22.04_amd64_intel_58.iso", "22.04-build58")])

    def test_alpine_branches_and_yaml(self):
        self.serve("/alpine/v3.24/x", "/alpine/v3.25/x")
        for b, v in (("3.25", "3.25.0"), ("3.24", "3.24.4")):
            self.server.files[f"/alpine/v{b}/releases/x86_64/latest-releases.yaml"] = (
                f"---\n-\n  title: \"Virtual\"\n  flavor: alpine-virt\n  file: alpine-virt-{v}-x86_64.iso\n"
                f"  version: {v}\n  sha256: {H}\n  size: 7\n"
                f"-\n  title: \"Netboot\"\n  file: alpine-netboot-{v}-x86_64.tar.gz\n  sha256: {H}\n").encode()
        spec = {"index": self.base + "/alpine/"}
        e = self.entry(spec, [{"id": "virt", "match": r"^alpine-virt-.*\.iso$"}], {"x86-64": "x86_64"})
        r25, r24 = T.fetch_alpine("a", e, "stable", spec, T.Want(["x86-64"]))
        self.assertEqual((r25.line, r25.version, r24.version), ("3.25", "3.25.0", "3.24.4"))
        (a,) = r25.assets
        self.assertEqual((a.name, a.size, a.digest, a.signs), ("alpine-virt-3.25.0-x86_64.iso", 7, "sha256:" + H, "file"))
        self.assertTrue(a.signature.endswith("alpine-virt-3.25.0-x86_64.iso.asc"))

    def test_tails(self):
        import json
        self.server.files["/tails.json"] = json.dumps({"installations": [{"version": "7.19", "installation-paths": [
            {"type": "img", "target-files": [{"url": "https://dl.example/tails-amd64-7.19.img", "sha256": H, "size": 3}]},
            {"type": "iso", "target-files": [{"url": "https://dl.example/tails-amd64-7.19.iso", "sha256": H, "size": 3}]}]}]}).encode()
        spec = {"feed": self.base + "/tails.json"}
        e = self.entry(spec, [{"id": "usb", "match": r"\.img$"}, {"id": "iso", "match": r"\.iso$"}])
        (r,) = T.fetch_tails("t", e, "stable", spec, T.Want(["x86-64"]))
        self.assertEqual((r.version, r.line, sorted(a.edition for a in r.assets)), ("7.19", "stable", ["iso", "usb"]))
        self.assertEqual(r.assets[0].signature, r.assets[0].url + ".sig")

    def test_libreelec_stable_and_testing(self):
        import json
        def img(dev, v):
            return {"releases": {"0": {"image": {"name": f"LibreELEC-{dev}-{v}.img.gz", "sha256": H, "size": "4", "subpath": ""}}}}
        self.server.files["/releases.json"] = json.dumps({
            "LibreELEC-12.2": {"url": "http://releases.example/", "project": {"Generic.x86_64": img("Generic.x86_64", "12.2.1"),
                                                                              "RPi2.arm": img("RPi2.arm", "12.2.1")}},
            "LibreELEC-13.0": {"url": "http://releases.example/", "project": {"Generic.x86_64": img("Generic.x86_64", "12.95.1")}}}).encode()
        spec = {"feed": self.base + "/releases.json"}
        e = self.entry(spec, [{"id": "generic", "match": "Generic"}, {"id": "rpi2", "match": "RPi2"}],
                       {"x86-64": "x86_64", "other": "arm"})
        (stable,) = T.fetch_libreelec("l", e, "stable", spec, T.Want(["x86-64"]))
        (testing,) = T.fetch_libreelec("l", e, "testing", spec, T.Want(["x86-64"]))
        self.assertEqual((stable.version, testing.version), ("12.2.1", "12.95.1"))
        self.assertEqual([a.url for a in stable.assets], ["https://releases.example/LibreELEC-Generic.x86_64-12.2.1.img.gz"])

    def test_redirect(self):
        # The "latest" links redirect to the build; a linked image without its .sha256 isn't kept
        b = "/releases/26.05/nixos-26.05.15807.1a67/"
        for ed in ("minimal", "gnome"):
            self.server.redirects[f"/nixos-26.05/latest-{ed}-x86_64.iso"] = f"{self.base}{b}nixos-{ed}-26.05.15807.1a67-x86_64.iso"
        self.serve(b + "nixos-minimal-26.05.15807.1a67-x86_64.iso", b + "nixos-gnome-26.05.15807.1a67-x86_64.iso", body=b"iso" * 3)
        self.server.files[b + "nixos-minimal-26.05.15807.1a67-x86_64.iso.sha256"] = \
            f"{H}  nixos-minimal-26.05.15807.1a67-x86_64.iso\n".encode()
        spec = {"latest": self.base + "/nixos-{line}/latest-{edition}-{cpu}.iso", "lines": ["26.05", "25.11"],
                "version": r"/nixos-([\d.]+\.[0-9a-f]+)/[^/]+$", "checksums": "{file}.sha256"}
        e = self.entry(spec, [{"id": "minimal", "match": "^nixos-minimal-"}, {"id": "gnome", "match": "^nixos-gnome-"}],
                       {"x86-64": "x86_64"})
        (r,) = T.fetch_redirect("n", e, "stable", spec, T.Want(["x86-64"]))      # 25.11: no links at all
        (a,) = r.assets
        self.assertEqual((r.line, r.version, a.name, a.size, a.digest),
                         ("26.05", "26.05.15807.1a67", "nixos-minimal-26.05.15807.1a67-x86_64.iso", 9, "sha256:" + H))
        self.server.files[b + "nixos-minimal-26.05.15807.1a67-x86_64.iso.sha256"] = f"{H}  other.iso\n".encode()
        with self.assertRaises(T.SourceError):
            T.fetch_redirect("n", e, "stable", spec, T.Want(["x86-64"]))

    def test_gentoo_builds_per_cpu(self):
        self.server.files["/amd64/latest-iso.txt"] = (
            "-----BEGIN PGP SIGNED MESSAGE-----\nHash: SHA256\n\n# Latest as of today\n"
            "20261206T170153Z/install-amd64-minimal-20261206T170153Z.iso 1052\n"
            "20261206T170153Z/livegui-amd64-20261206T170153Z.iso 4509\n-----BEGIN PGP SIGNATURE-----\nxyz\n").encode()
        self.server.files["/arm64/latest-iso.txt"] = b"20261206T234605Z/install-arm64-minimal-20261206T234605Z.iso 867\n"
        spec = {"pointer": self.base + "/{cpu}/latest-iso.txt"}
        e = self.entry(spec, [{"id": "minimal", "match": "^install-"}, {"id": "livegui", "match": "^livegui-"}],
                       {"x86-64": "amd64", "arm64": "arm64"})
        (r,) = T.fetch_gentoo("g", e, "rolling", spec, T.Want(["x86-64", "arm64"]))
        self.assertEqual((r.version, r.line), ("20261206T234605Z", "rolling"))       # the newest build
        self.assertEqual(sorted((a.edition, a.cpu, a.version, a.size) for a in r.assets),
                         [("livegui", "x86-64", "20261206T170153Z", 4509), ("minimal", "arm64", "20261206T234605Z", 867),
                          ("minimal", "x86-64", "20261206T170153Z", 1052)])
        a = next(a for a in r.assets if a.cpu == "arm64")
        self.assertEqual((a.url, a.checksums, a.signs),
                         (self.base + "/arm64/20261206T234605Z/install-arm64-minimal-20261206T234605Z.iso",
                          self.base + "/arm64/20261206T234605Z/install-arm64-minimal-20261206T234605Z.iso.sha256", "inline"))

    def sf_feed(self, project, paths):
        items = "".join(
            f"<item><title><![CDATA[{p}]]></title><media:content url=\"x\" filesize=\"{size}\">"
            f"<media:hash algo=\"md5\">{md5}</media:hash></media:content></item>" for p, size, md5 in paths)
        self.server.files[f"/rss/{project}"] = (
            '<?xml version="1.0"?><rss xmlns:media="http://video.search.yahoo.com/mrss/" version="2.0">'
            f"<channel>{items}</channel></rss>").encode()

    def test_sourceforge(self):
        md5 = "c" * 32
        self.sf_feed("tool", [("/live/2.0-1/tool-2.0-1-amd64.iso.sha256", 1, md5), ("/live/2.0-1/tool-2.0-1-amd64.iso", 70, md5),
                              ("/live/2.0-1/tool-2.0-1-amd64.zip", 60, md5), ("/live/1.9-4/tool-1.9-4-amd64.iso", 50, md5),
                              ("/live/1.9-4/tool-1.9-4-i686.iso", 40, md5), ("/other/3.0-1/tool-3.0-1-amd64.iso", 1, md5)])
        spec = {"project": "tool", "path": "/live/", "match": r"^([\d.]+-\d+)/", "checksums": "{file}.sha256"}
        e = self.entry(spec, [{"id": "iso", "match": r"\.iso$"}, {"id": "zip", "match": r"\.zip$"}])
        with mock.patch.object(T, "SF_FEED", self.base + "/rss/{project}"), \
                mock.patch.object(T, "SF_FILES", self.base + "/sf/{project}"):
            (r,) = T.fetch_sourceforge("t", e, "stable", spec, T.Want(["x86-64"]))
            iso, zip_ = sorted(r.assets, key=lambda a: a.edition)
            self.assertEqual((r.version, iso.url, iso.size), ("2.0-1", self.base + "/sf/tool/live/2.0-1/tool-2.0-1-amd64.iso", 70))
            self.assertEqual((iso.checksums, iso.digest), (iso.url + ".sha256", ""))      # the project's own checksum
            self.assertEqual((zip_.checksums, zip_.digest), ("", "md5:" + md5))           # else SourceForge's MD5
            # A checksum list on the project's own site
            spec["checksums"] = "https://tool.example/CHECKSUMS.TXT"
            (r,) = T.fetch_sourceforge("t", e, "stable", spec, T.Want(["x86-64"]))
            self.assertEqual({a.checksums for a in r.assets}, {"https://tool.example/CHECKSUMS.TXT"})

    def test_sourceforge_spec_checks(self):
        spec = {"source": "sourceforge", "project": "tool", "path": "/live/", "match": r"^([\d.]+)/",
                "checksums": "http://tool.example/CHECKSUMS.TXT"}
        with self.assertRaises(T.ListError):
            T.check_spec("t", spec)                                                       # not https
        spec["checksums"] = "{file}.sha256"
        T.check_spec("t", spec)
        with self.assertRaises(T.ListError):
            T.check_spec("t", dict(spec, match="^[\\d.]+/"))                           # no (group)

    def test_github(self):
        import json
        D = "sha256:" + H

        def rel(tag, pre, *names, digest=D):
            return {"tag_name": tag, "prerelease": pre, "draft": False, "assets": [
                {"name": n, "size": 5, "digest": digest, "updated_at": "t",
                 "browser_download_url": f"https://github.com/o/r/releases/download/{tag}/{n}"} for n in names]}
        feed = [rel("v3.0-rc1", True, "tool-3.0-rc1-64bit.iso"), rel("v2.1", False, "tool-2.1-64bit.iso", "tool-2.1-32bit.iso"),
                {"tag_name": "v4", "prerelease": False, "draft": True, "assets": []}]
        feed.sort(key=lambda r: r.get("draft"), reverse=True)          # a draft first: never taken
        self.server.files["/repos/o/r/releases"] = json.dumps(feed).encode()
        spec = {"repo": "o/r"}
        e = self.entry(spec, [{"id": "iso", "match": r"\.iso$"}], {"x86-64": "64bit"})
        with mock.patch.object(T, "GITHUB_RELEASES", self.base + "/repos/{repo}/releases"):
            (s,) = T.fetch_github("g", e, "stable", spec, T.Want(["x86-64"]))
            (t,) = T.fetch_github("g", e, "testing", spec, T.Want(["x86-64"]))
            self.assertEqual((s.version, [a.name for a in s.assets], s.assets[0].digest), ("2.1", ["tool-2.1-64bit.iso"], D))
            self.assertEqual(t.version, "3.0-rc1")
            # No pre-release newer than the stable one: nothing for testing
            self.server.files["/repos/o/r/releases"] = json.dumps(feed[2:]).encode()
            self.assertEqual(T.fetch_github("g", e, "testing", spec, T.Want(["x86-64"])), [])
            # Files from before GitHub gave digests: the release's own checksum file
            self.server.files["/repos/o/r/releases"] = json.dumps(
                [rel("v1.0", False, "tool-1.0-64bit.iso", "SHA256SUM", digest=None)]).encode()
            (old,) = T.fetch_github("g", e, "stable", dict(spec, checksums="SHA256SUM"), T.Want(["x86-64"]))
            self.assertEqual((old.assets[0].digest, old.assets[0].checksums),
                             ("", "https://github.com/o/r/releases/download/v1.0/SHA256SUM"))

    def test_fedora_folder_decides(self):
        import json
        dl = "https://download.example/pub/fedora/linux/releases/"
        self.server.files["/releases.json"] = json.dumps([
            {"version": "45", "arch": "x86_64", "sha256": H, "size": "9",
             "link": dl + "45/Workstation/x86_64/iso/Fedora-Workstation-Live-45-1.4.x86_64.iso"},
            {"version": "45", "arch": "x86_64", "sha256": H, "size": "9",
             "link": dl + "45/Server/x86_64/iso/Fedora-Server-dvd-x86_64-45-1.4.iso"},
            {"version": "46 Beta", "arch": "x86_64", "sha256": H, "size": "9",          # names a file not there
             "link": dl + "test/46_Beta/Workstation/x86_64/iso/Fedora-Workstation-Live-46-1.2.x86_64.iso"}]).encode()
        self.serve("/pub/fedora/linux/releases/45/Workstation/x86_64/iso/Fedora-Workstation-Live-45-1.4.x86_64.iso",
                   "/pub/fedora/linux/releases/45/Workstation/x86_64/iso/Fedora-Workstation-45-1.4-x86_64-CHECKSUM",
                   "/pub/fedora/linux/releases/test/46_Beta/Workstation/x86_64/iso/Fedora-Workstation-Live-46_Beta-1.1.x86_64.iso",
                   "/pub/fedora/linux/releases/test/46_Beta/Workstation/x86_64/iso/Fedora-Workstation-iso-46_Beta-1.1-x86_64-CHECKSUM")
        spec = {"feed": self.base + "/releases.json"}
        e = self.entry(spec, [{"id": "workstation", "match": "^Fedora-Workstation-Live-"}, {"id": "server-dvd", "match": "-Server-dvd-"}],
                       {"x86-64": "x86_64"})
        with mock.patch.object(T, "FEDORA_MASTER", self.base + "/pub/"):
            (r,) = T.fetch_fedora("f", e, "stable", spec, T.Want(["x86-64"], None, {"workstation"}))
            ws, server = sorted(r.assets, key=lambda a: a.edition, reverse=True)
            self.assertEqual((ws.checksums, ws.signs, ws.digest),
                             (self.base + "/pub/fedora/linux/releases/45/Workstation/x86_64/iso/Fedora-Workstation-45-1.4-x86_64-CHECKSUM",
                              "inline", ""))                                     # the signed CHECKSUM decides
            self.assertEqual((server.checksums, server.digest), ("", "sha256:" + H))  # not followed: not looked at
            self.assertEqual(sum("/Server/" in q for q in self.server.requests), 0)
            (t,) = T.fetch_fedora("f", e, "testing", spec, T.Want(["x86-64"], None, {"workstation"}))
            (a,) = [a for a in t.assets if a.edition == "workstation"]
            self.assertEqual((t.line, a.name, a.url), ("testing", "Fedora-Workstation-Live-46_Beta-1.1.x86_64.iso",
                                                       dl + "test/46_Beta/Workstation/x86_64/iso/Fedora-Workstation-Live-46_Beta-1.1.x86_64.iso"))

    def test_versions_in_folders_of_the_index(self):
        # FreeBSD: each version folder holds several RCs (RC2 after BETA3); the checksum file is
        # named after the image without its edition part ({base}); snapshots join two groups
        r = "/releases/"
        self.serve(r + "15.1/FreeBSD-15.1-RELEASE-amd64-disc1.iso", r + "15.1/CHECKSUM.SHA256-FreeBSD-15.1-RELEASE-amd64",
                   r + "15.2/FreeBSD-15.2-BETA3-amd64-disc1.iso", r + "15.2/CHECKSUM.SHA256-FreeBSD-15.2-BETA3-amd64",
                   r + "15.2/FreeBSD-15.2-RC2-amd64-disc1.iso", r + "15.2/FreeBSD-15.2-RC2-amd64-mini-memstick.img",
                   r + "15.2/CHECKSUM.SHA256-FreeBSD-15.2-RC2-amd64", r + "ISO-IMAGES.txt")
        eds = [{"id": "disc1", "match": r"-disc1\.iso$"}, {"id": "mini", "match": r"-mini-memstick\.img$"},
               {"id": "memstick", "match": r"-memstick\.img$"}]
        spec = {"versions": [{"index": self.base + r, "in": r"^\d+\.\d+/$", "from": "files",
                              "match": r"^FreeBSD-(\d+\.\d+-(?:ALPHA|BETA|RC)\d+)-{cpu}-"}],
                "checksums": "CHECKSUM.SHA256-{base}"}
        T.check_spec("t", {"source": "mirror", **spec, "versions": [dict(spec["versions"][0], index="https://x/")]})
        (t,) = self.fetch(self.entry(spec, eds), spec, "testing")
        self.assertEqual((t.version, t.line), ("15.2-RC2", "testing"))
        self.assertEqual(sorted((a.edition, a.checksums.rsplit("/", 1)[-1]) for a in t.assets),
                         [("disc1", "CHECKSUM.SHA256-FreeBSD-15.2-RC2-amd64"), ("mini", "CHECKSUM.SHA256-FreeBSD-15.2-RC2-amd64")])
        s = "/snapshots/"
        self.serve(s + "15.2/FreeBSD-15.2-STABLE-amd64-20261126-1a2b3c-287000-disc1.iso",
                   s + "15.2/FreeBSD-15.2-STABLE-amd64-20261203-86582534da3e-287085-disc1.iso",
                   s + "15.2/CHECKSUM.SHA256-FreeBSD-15.2-STABLE-amd64-20261203-86582534da3e-287085",
                   s + "16.0/FreeBSD-16.0-CURRENT-amd64-20261204-0f0f0f-300000-disc1.iso")
        spec = {"versions": [{"index": self.base + s, "in": r"^\d+\.\d+/$", "from": "files",
                              "match": r"^FreeBSD-(\d+\.\d+-(?:STABLE|CURRENT))-{cpu}-(\d+)-[0-9a-f]+-\d+-"}],
                "line": r"^(\d+)\.", "checksums": "CHECKSUM.SHA256-{base}"}
        got = {r.line: (r.version, r.assets[0].checksums.rsplit("/", 1)[-1])
               for r in self.fetch(self.entry(spec, eds), spec, "rolling")}
        self.assertEqual(got, {"15": ("15.2-STABLE-20261203", "CHECKSUM.SHA256-FreeBSD-15.2-STABLE-amd64-20261203-86582534da3e-287085"),
                               "16": ("16.0-CURRENT-20261204", "")})       # no checksum file listed: none
        with self.assertRaises(T.ListError):
            T.check_spec("t", {"source": "mirror", "checksums": "x",
                               "versions": [{"index": "https://x/", "match": "^(1)/$", "in": "^x/$"}], "folders": ["{index}"]})

    def test_version_order_with_prereleases(self):
        order = ["15.1", "15.2-ALPHA1", "15.2-BETA1", "15.2-BETA3", "15.2-RC1", "15.2-RC2", "15.3-BETA1"]
        self.assertEqual(sorted(reversed(order), key=T.version_key), order)
        self.assertEqual(T.version_key("27.05pre1137158.f13cc2263db2")[:3], [27, 5, 1137158])   # pre: not a marker

    def test_dated_folders(self):
        # Debian's weekly builds: the same names every week; the checksum file's date is the version
        f = "/weekly-builds/amd64/iso-cd/"
        self.serve(f + "debian-testing-amd64-netinst.iso", f + "SHA256SUMS", f + "SHA256SUMS.sign")
        self.server.dates[f + "SHA256SUMS"] = "Mon, 07 Dec 2026 04:12:00 GMT"
        spec = {"folders": [self.base + "/weekly-builds/{cpu}/iso-cd/", self.base + "/weekly-builds/{cpu}/iso-dvd/"],
                "checksums": "SHA256SUMS", "signature": "SHA256SUMS.sign"}
        e = self.entry(spec, [{"id": "netinst", "match": "-netinst\\.iso$"}])
        (r,) = T.fetch_dated("d", e, "rolling", spec, T.Want(["x86-64"]))     # iso-dvd: not there, skipped
        (a,) = r.assets
        self.assertEqual((r.version, r.line, a.version, a.signature), ("20261207", "rolling", "20261207", self.base + f + "SHA256SUMS.sign"))
        self.server.dates.clear()
        with self.assertRaises(T.SourceError):                                # no date: can't tell builds apart
            T.fetch_dated("d", e, "rolling", spec, T.Want(["x86-64"]))

    def test_fixed_files_dated_by_their_json(self):
        # Bazzite: one address per image, rebuilt in place; build_date in <file>.json is the version
        f = "/bazzite-stable-live-amd64.iso"
        self.serve(f, f + "-CHECKSUM", f + ".sig")
        self.serve(f + ".json", body=b'{"iso": "x", "build_date": "2026-11-25T16:52:56Z"}')
        spec = {"files": [self.base + "/bazzite-stable-live-{cpu}.iso", self.base + "/bazzite-gnome-stable-live-{cpu}.iso"],
                "checksums": "{file}-CHECKSUM", "signature": "{file}.sig", "signs": "file", "date": "{file}.json"}
        e = self.entry(spec, [{"id": "kde", "match": "^bazzite-stable-live"}, {"id": "gnome", "match": "^bazzite-gnome"}])
        (r,) = T.fetch_fixed("b", e, "stable", spec, T.Want(["x86-64"], None, {"kde"}))   # gnome: not followed, not asked
        (a,) = r.assets
        self.assertEqual((r.version, a.name, a.checksums, a.signature, a.signs),
                         ("20261125", "bazzite-stable-live-amd64.iso", self.base + f + "-CHECKSUM", self.base + f + ".sig", "file"))
        self.assertFalse(any("gnome" in q for q in self.server.requests))
        del spec["date"]                                                    # else: the checksum file's date
        self.server.dates[f + "-CHECKSUM"] = "Mon, 07 Dec 2026 04:12:00 GMT"
        (r,) = T.fetch_fixed("b", e, "stable", spec, T.Want(["x86-64"], None, {"kde"}))
        self.assertEqual(r.version, "20261207")

    def test_an_edition_from_folders_of_its_own(self):
        # CachyOS Handheld: its own folder, built on its own dates, added to the line of the rest
        for v in ("261122", "261123"):
            self.serve(f"/desktop/{v}/cachyos-desktop-linux-{v}.iso", f"/desktop/{v}/cachyos-desktop-linux-{v}.iso.sha256")
        self.serve("/handheld/260628/cachyos-handheld-linux-260628.iso", "/handheld/260628/cachyos-handheld-linux-260628.iso.sha256")
        spec = {"versions": [{"index": self.base + "/desktop/", "match": r"^(\d{6})/$", "editions": ["desktop"]},
                             {"index": self.base + "/handheld/", "match": r"^(\d{6})/$", "editions": ["handheld"]}],
                "folders": ["{index}{version}/"], "checksums": "{file}.sha256"}
        https = [dict(v, index=v["index"].replace(self.base, "https://x")) for v in spec["versions"]]
        T.check_spec("cachyos/rolling", dict(spec, source="mirror", versions=https))
        e = self.entry(spec, [{"id": "desktop", "match": r"desktop.*\.iso$"}, {"id": "handheld", "match": r"handheld.*\.iso$"}])
        (r,) = self.fetch(e, spec, channel="rolling")
        self.assertEqual(r.version, "261123")
        self.assertEqual(self.names(r), [("desktop", "x86-64", "cachyos-desktop-linux-261123.iso", "261123"),
                                         ("handheld", "x86-64", "cachyos-handheld-linux-260628.iso", "260628")])
        # a newer handheld build alone is a new version of the line (the frequency check sees it)
        self.serve("/handheld/261201/cachyos-handheld-linux-261201.iso", "/handheld/261201/cachyos-handheld-linux-261201.iso.sha256")
        (r,) = self.fetch(e, spec, channel="rolling")
        self.assertEqual(r.version, "261201")
        self.assertEqual(self.names(r), [("desktop", "x86-64", "cachyos-desktop-linux-261123.iso", "261123"),
                                         ("handheld", "x86-64", "cachyos-handheld-linux-261201.iso", "261201")])
        with self.assertRaises(T.ListError):
            T.check_spec("x", dict(spec, source="mirror", versions=[dict(https[0], editions="desktop")]))

    def test_fedora_rawhide(self):
        import json
        dl = "https://download.example/pub/fedora/linux/"
        self.server.files["/releases.json"] = json.dumps([
            {"version": "44", "arch": "x86_64", "sha256": H, "size": "9",
             "link": dl + "releases/44/Spins/x86_64/iso/Fedora-KDE-Live-44-1.6.x86_64.iso"},
            {"version": "45", "arch": "x86_64", "sha256": H, "size": "9",
             "link": dl + "releases/45/Workstation/x86_64/iso/Fedora-Workstation-Live-45-1.4.x86_64.iso"}]).encode()
        w = "/pub/fedora/linux/development/rawhide/Workstation/x86_64/iso/"
        self.serve(w + "Fedora-Workstation-Live-Rawhide-20261209.n.0.x86_64.iso",
                   w + "Fedora-Workstation-Live-Rawhide-20261210.n.0.x86_64.iso",
                   w + "Fedora-Workstation-iso-Rawhide-20261210.n.0-x86_64-CHECKSUM")
        spec = {"feed": self.base + "/releases.json", "rawhide": dl + "development/rawhide/"}
        e = self.entry(spec, [{"id": "workstation", "match": "^Fedora-Workstation-Live-"}, {"id": "kde", "match": "^Fedora-KDE-"}],
                       {"x86-64": "x86_64"})
        with mock.patch.object(T, "FEDORA_MASTER", self.base + "/pub/"):
            (r,) = T.fetch_fedora("f", e, "rolling", spec, T.Want(["x86-64"]))   # KDE: not in 45's links
        (a,) = r.assets
        self.assertEqual((r.version, r.line, a.name, a.url, a.checksums, a.signature),
                         ("20261210.n.0", "rolling", "Fedora-Workstation-Live-Rawhide-20261210.n.0.x86_64.iso",
                          dl + "development/rawhide/Workstation/x86_64/iso/Fedora-Workstation-Live-Rawhide-20261210.n.0.x86_64.iso",
                          self.base + w + "Fedora-Workstation-iso-Rawhide-20261210.n.0-x86_64-CHECKSUM", ""))

    def test_redirect_rolling_is_one_line(self):
        b = "/releases/27.05/nixos-27.05pre1137158.f13c/"
        self.server.redirects["/nixos-unstable/latest-minimal-x86_64.iso"] = f"{self.base}{b}nixos-minimal-27.05pre1137158.f13c-x86_64.iso"
        self.serve(b + "nixos-minimal-27.05pre1137158.f13c-x86_64.iso", body=b"iso")
        self.server.files[b + "nixos-minimal-27.05pre1137158.f13c-x86_64.iso.sha256"] = \
            f"{H}  nixos-minimal-27.05pre1137158.f13c-x86_64.iso\n".encode()
        spec = {"latest": self.base + "/nixos-{line}/latest-{edition}-{cpu}.iso", "lines": ["unstable"],
                "version": r"/nixos-(\d+\.\d+(?:\.\d+|pre\d+)\.[0-9a-f]+)/[^/]+$", "checksums": "{file}.sha256"}
        e = self.entry(spec, [{"id": "minimal", "match": "^nixos-minimal-"}], {"x86-64": "x86_64"})
        (r,) = T.fetch_redirect("n", e, "rolling", spec, T.Want(["x86-64"], lambda line, v: False))  # no support check
        self.assertEqual((r.line, r.version), ("rolling", "27.05pre1137158.f13c"))


class CpuInName(unittest.TestCase):
    def test_same_name_for_two_cpu_types(self):
        e = {"cpu": {"x86-64": "amd64", "arm64": "arm64"}}
        r = T.Release("8.0", "k", [T.Asset("cd80.iso", "u1", cpu="x86-64"), T.Asset("cd80.iso", "u2", cpu="arm64"),
                                   T.Asset("x-amd64.iso", "u3", cpu="x86-64")], line="8.0")
        T.cpu_in_name(e, r)
        self.assertEqual([(a.name, a.published) for a in r.assets],
                         [("cd80-amd64.iso", "cd80.iso"), ("cd80-arm64.iso", "cd80.iso"), ("x-amd64.iso", "")])
        T.cpu_in_name(e, r)                                                       # only once
        self.assertEqual(r.assets[0].name, "cd80-amd64.iso")
        one = T.Release("8.0", "k", [T.Asset("cd80.iso", "u1", cpu="x86-64")], line="8.0")
        T.cpu_in_name({"cpu": {"x86-64": "amd64"}}, one)                          # one CPU type: as published
        self.assertEqual(one.assets[0].name, "cd80.iso")


class PerFileHash(unittest.TestCase):
    def test_bare_hash_or_alias_name(self):
        a = T.Asset("x.iso", "https://h/x.iso", checksums="https://h/x.iso.sha256")
        self.assertEqual(T._per_file_hash(a, T.parse_checksums(H + "\n")), "sha256:" + H)
        self.assertEqual(T._per_file_hash(a, T.parse_checksums(f"{H}  x-Build1.iso\n")), "sha256:" + H)
        shared = T.Asset("x.iso", "https://h/x.iso", checksums="https://h/SHA256SUMS")
        self.assertEqual(T._per_file_hash(shared, T.parse_checksums(f"{H}  other.iso\n")), "")

    def test_name_with_its_folder(self):
        # memtest86+'s sha256sum.txt: v9.10/mt86plus_9.10_x86_64.iso.zip
        a = T.Asset("m.iso.zip", "https://h/v9.10/m.iso.zip", checksums="https://h/v9.10/sha256sum.txt")
        self.assertEqual(T._in_a_folder(a, T.parse_checksums(f"{H}  v9.10/m.iso.zip\n{'cd' * 32}  v9.10/m.grub.iso.zip\n")),
                         "sha256:" + H)
        self.assertEqual(T._in_a_folder(a, T.parse_checksums(f"{H}  a/m.iso.zip\n{'cd' * 32}  b/m.iso.zip\n")), "")  # which?


if __name__ == "__main__":
    unittest.main()
