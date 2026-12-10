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
        self.server.files, self.server.requests = {}, []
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


class PerFileHash(unittest.TestCase):
    def test_bare_hash_or_alias_name(self):
        a = T.Asset("x.iso", "https://h/x.iso", checksums="https://h/x.iso.sha256")
        self.assertEqual(T._per_file_hash(a, T.parse_checksums(H + "\n")), "sha256:" + H)
        self.assertEqual(T._per_file_hash(a, T.parse_checksums(f"{H}  x-Build1.iso\n")), "sha256:" + H)
        shared = T.Asset("x.iso", "https://h/x.iso", checksums="https://h/SHA256SUMS")
        self.assertEqual(T._per_file_hash(shared, T.parse_checksums(f"{H}  other.iso\n")), "")


if __name__ == "__main__":
    unittest.main()
