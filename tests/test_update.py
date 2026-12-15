# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""An update from start to finish, against a small web server on this computer that looks like a
Debian mirror: version folders, a listing, SHA256SUMS and its signature. Nothing goes online;
signatures are checked by a stand-in (sqv and gpg aren't needed).

Run from the project folder:  python3 -m unittest discover -s tests
"""
import _isolate  # noqa: F401  (first: throwaway settings folders)
import hashlib
import os
import shutil
import sys
import tempfile
import threading
import unittest
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from ostracker import tracker as T  # noqa: E402


class Mirror(BaseHTTPRequestHandler):
    """Serves server.files ({path: bytes}); a folder path lists the names below it.
    server.redirects ({path: link}, optional) answers with a redirect."""
    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.do_GET(head=True)

    def do_GET(self, head=False):
        files = self.server.files
        self.server.requests.append(self.path)
        if self.path in getattr(self.server, "redirects", {}):
            self.send_response(302)
            self.send_header("Location", self.server.redirects[self.path])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path in files:
            body, ctype = files[self.path], "application/octet-stream"
        elif self.path.endswith("/") and any(p.startswith(self.path) for p in files):
            names = sorted({p[len(self.path):].split("/")[0] + ("/" if "/" in p[len(self.path):] else "")
                            for p in files if p.startswith(self.path)})
            body = ("<html><body><a href=\"?C=N;O=D\">Name</a> <a href=\"../\">Parent</a>"
                    + "".join(f'<a href="{n}">{n}</a>' for n in names) + "</body></html>").encode()
            ctype = "text/html"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        if self.path in getattr(self.server, "dates", {}):
            self.send_header("Last-Modified", self.server.dates[self.path])
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head:
            self.wfile.write(body)


def image(version):
    return f"pretend ISO {version}".encode() * 100


class Update(unittest.TestCase):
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
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.server.files, self.server.requests = {}, []
        self.entry = {
            "name": "Debian", "kind": "linux", "section": "distributions",
            "eol": {"13": "2099-01-01", "12": "2001-01-01"},
            "keys": {"file": "debian.asc", "fingerprints": []},
            "cpu": {"x86-64": "amd64"},
            "editions": [{"id": "netinst", "name": "Net install", "kind": "netinst",
                          "match": r"-netinst\.iso$", "main": True},
                         {"id": "dvd", "name": "DVD", "kind": "dvd", "match": r"-DVD-1\.iso$"}],
            "channels": {"stable": {"source": "mirror",
                                    "versions": [{"index": self.base + "/debian-cd/", "match": r"^(\d+\.\d+\.\d+)/$"}],
                                    "line": r"^(\d+)\.",
                                    "folders": ["{index}{version}/{cpu}/iso-cd/"],
                                    "checksums": "SHA256SUMS", "signature": "SHA256SUMS.sign"}}}
        self.settings = dict(T.DEFAULTS, root=str(self.root), follow={"debian": {"channels": ["stable"],
                             "editions": ["netinst"], "lines": None}}, keep={}, frequency={})
        self.signatures = []
        for p in (mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1"}),
                  mock.patch("builtins.print"),
                  mock.patch.object(T, "verify_signature", self.fake_verify),
                  mock.patch.object(sys.modules["ostracker.download"].time, "sleep")):
            p.start()
            self.addCleanup(p.stop)
        self.publish("13.7.0")

    def fake_verify(self, data, sig, entry, keys_dir=None):
        self.signatures.append((Path(data).read_bytes(), Path(sig).read_bytes()))
        if Path(sig).read_bytes() != b"good signature":
            raise T.BadSignature("bad signature (test)")
        return "ok"

    def publish(self, version, sums=None, sig=b"good signature"):
        folder = f"/debian-cd/{version}/amd64/iso-cd/"
        name = f"debian-{version}-amd64-netinst.iso"
        data = image(version)
        self.server.files[folder + name] = data
        self.server.files[folder + f"debian-{version}-amd64-netinst.iso.log"] = b"log"
        text = sums if sums is not None else f"{hashlib.sha256(data).hexdigest()}  {name}\n"
        self.server.files[folder + "SHA256SUMS"] = text.encode()
        self.server.files[folder + "SHA256SUMS.sign"] = sig
        return name

    def update(self, today=None):
        p = T.plan("debian", self.entry, self.settings, self.root, today=today)
        self.assertEqual(p.errors, [])
        return p, T.run(p, self.settings, self.root, progress_cls=Quiet, today=today)

    @property
    def folder(self):
        return T.entry_folder(self.root, self.settings, "debian", self.entry)

    def test_first_update(self):
        p, (o,) = self.update()
        f = self.folder / "13" / "debian-13.7.0-amd64-netinst.iso"
        self.assertEqual(f.read_bytes(), image("13.7.0"))
        self.assertEqual([n for n, _ in o.downloaded], [f.name])
        self.assertTrue((self.folder / "13" / "SHA256SUMS").is_file())          # saved beside it
        self.assertTrue((self.folder / "13" / "SHA256SUMS.sign").is_file())
        rec = T.load_manifest(self.folder)["13"]["files"]["13/" + f.name]
        self.assertEqual((rec["sha256"], rec["signature"], rec["edition"]),
                         (hashlib.sha256(image("13.7.0")).hexdigest(), "ok", "netinst"))
        self.assertIn("13/" + f.name, T.read_sums(self.folder))                 # checksums.sha256
        self.assertFalse((self.folder / "13" / ".ostracker-tmp").exists())
        self.assertFalse(any(".log" in r for r in self.server.requests))         # not an edition

    def test_nothing_new_downloads_nothing(self):
        self.update()
        self.server.requests = []
        p, (o,) = self.update()
        self.assertEqual((o.downloaded, o.note), ([], "up to date"))
        self.assertFalse(any(r.endswith(".iso") for r in self.server.requests))

    def test_new_version_archives_the_old_one(self):
        self.update()
        self.publish("13.8.0")
        p, (o,) = self.update()
        line = self.folder / "13"
        self.assertTrue((line / "debian-13.8.0-amd64-netinst.iso").is_file())
        old = line / "_archive" / "13.7.0"
        self.assertTrue((old / "debian-13.7.0-amd64-netinst.iso").is_file())
        self.assertTrue((old / "SHA256SUMS").is_file())                          # the old checksum file too
        self.assertFalse((line / "debian-13.7.0-amd64-netinst.iso").exists())
        self.assertIn("no keep count set", o.note)
        self.assertEqual(T.load_manifest(self.folder)["13"]["version"], "13.8.0")

    def test_rebuild_with_the_same_version_archives_the_older_build(self):
        self.entry["editions"][0]["match"] = r"-netinst(-b\d+)?\.iso$"
        self.update()
        folder = "/debian-cd/13.7.0/amd64/iso-cd/"
        data = b"rebuilt" * 100
        self.server.files[folder + "debian-13.7.0-amd64-netinst-b2.iso"] = data
        self.server.files[folder + "SHA256SUMS"] += f"{hashlib.sha256(data).hexdigest()}  debian-13.7.0-amd64-netinst-b2.iso\n".encode()
        p, (o,) = self.update()
        line = self.folder / "13"
        self.assertTrue((line / "debian-13.7.0-amd64-netinst-b2.iso").is_file())
        self.assertTrue((line / "_archive" / "13.7.0" / "debian-13.7.0-amd64-netinst.iso").is_file())
        self.assertEqual(list(T.load_manifest(self.folder)["13"]["files"]), ["13/debian-13.7.0-amd64-netinst-b2.iso"])

    def test_md5_only_is_said(self):
        folder = "/debian-cd/13.7.0/amd64/iso-cd/"
        self.server.files[folder + "MD5SUMS"] = f"{hashlib.md5(image('13.7.0')).hexdigest()}  debian-13.7.0-amd64-netinst.iso\n".encode()
        spec = self.entry["channels"]["stable"]
        spec["checksums"] = "MD5SUMS"
        del spec["signature"]
        p, (o,) = self.update()
        self.assertEqual(o.downloaded[0][0], "debian-13.7.0-amd64-netinst.iso")
        self.assertIn("MD5 only", o.note)
        rec = T.load_manifest(self.folder)["13"]["files"]["13/debian-13.7.0-amd64-netinst.iso"]
        self.assertEqual(rec["sha256"], hashlib.sha256(image("13.7.0")).hexdigest())      # verify still uses SHA-256

    def test_board_editions_whatever_the_cpu_types(self):
        # Board images are picked by device: a followed board edition comes whatever CPU types
        # are chosen (here only x86-64), even for "other" (32-bit ARM); other editions don't
        self.entry["cpu"] = {"x86-64": "amd64", "other": "arm"}
        self.entry["editions"] = [{"id": "generic", "name": "PC", "kind": "live", "match": "g", "main": True},
                                  {"id": "rpi2", "name": "Pi 2", "kind": "board", "match": "r"}]
        seen = []

        def fake(eid, entry, channel, spec, want):
            seen.append(list(want.cpus))
            return [T.Release("1", "k", [T.Asset("g-amd64.img", "u1", edition="generic", cpu="x86-64"),
                                         T.Asset("g-arm.img", "u2", edition="generic", cpu="other"),
                                         T.Asset("r-arm.img", "u3", edition="rpi2", cpu="other")], line="stable", channel="stable")]
        self.settings["follow"]["debian"]["editions"] = ["generic", "rpi2"]
        with mock.patch.dict(T.FETCHERS, {"mirror": fake}):
            p = T.plan("debian", self.entry, self.settings, self.root)
            self.assertEqual(sorted(a.name for a in p.releases[0][1]), ["g-amd64.img", "r-arm.img"])
            self.assertEqual(seen[-1], ["x86-64", "other"])
            self.settings["follow"]["debian"]["editions"] = ["generic"]            # no board: only chosen CPU types asked for
            T.plan("debian", self.entry, self.settings, self.root)
            self.assertEqual(seen[-1], ["x86-64"])

    def test_same_name_new_build_archives_the_old_one(self):
        # Debian's weekly builds keep one name; the date of their SHA256SUMS is the version
        folder = "/weekly/amd64/iso-cd/"
        self.entry["editions"][0]["match"] = r"^debian-(?:[\d.]+|testing)-[a-z0-9]+-netinst\.iso$"
        self.entry["channels"]["rolling"] = {"source": "dated", "folders": [self.base + "/weekly/{cpu}/iso-cd/"],
                                             "checksums": "SHA256SUMS", "signature": "SHA256SUMS.sign"}
        self.settings["follow"]["debian"]["channels"] = ["rolling"]
        self.settings["frequency"] = {"debian": "every"}
        self.server.dates = {}

        def build(data, date):
            self.server.files[folder + "debian-testing-amd64-netinst.iso"] = data
            self.server.files[folder + "SHA256SUMS"] = f"{hashlib.sha256(data).hexdigest()}  debian-testing-amd64-netinst.iso\n".encode()
            self.server.files[folder + "SHA256SUMS.sign"] = b"good signature"
            self.server.dates[folder + "SHA256SUMS"] = date
        build(b"week one" * 50, "Mon, 30 Nov 2026 08:42:58 GMT")
        p, (o,) = self.update()
        self.assertEqual((o.line, o.version), ("rolling", "20261130"))
        build(b"week two" * 50, "Mon, 07 Dec 2026 08:42:58 GMT")
        p, (o,) = self.update()
        self.assertEqual((o.version, o.archived), ("20261207", ["rolling/debian-testing-amd64-netinst.iso",
                                                                "rolling/SHA256SUMS", "rolling/SHA256SUMS.sign"]))
        line = self.folder / "rolling"
        self.assertEqual((line / "debian-testing-amd64-netinst.iso").read_bytes(), b"week two" * 50)
        self.assertEqual((line / "_archive" / "20261130" / "debian-testing-amd64-netinst.iso").read_bytes(), b"week one" * 50)
        self.assertTrue((line / "_archive" / "20261130" / "SHA256SUMS").is_file())       # its checksums went with it
        self.assertEqual([c.state for c in T.verify_folder(self.folder) if c.path.endswith(".iso")], ["ok", "ok"])

    def test_same_name_new_build_archives_its_own_signature_too(self):
        # A rebuild under the same name whose image is signed on its own (name.iso.sig): the old
        # signature goes to the archive with the old image instead of being overwritten
        folder = "/weekly/amd64/iso-cd/"
        self.entry["editions"][0]["match"] = r"^debian-(?:[\d.]+|testing)-[a-z0-9]+-netinst\.iso$"
        self.entry["channels"]["rolling"] = {"source": "dated", "folders": [self.base + "/weekly/{cpu}/iso-cd/"],
                                             "checksums": "SHA256SUMS", "signature": "{file}.sig", "signs": "file"}
        self.settings["follow"]["debian"]["channels"] = ["rolling"]
        self.settings["frequency"] = {"debian": "every"}
        self.server.dates = {}

        def build(data, date):
            self.server.files[folder + "debian-testing-amd64-netinst.iso"] = data
            self.server.files[folder + "debian-testing-amd64-netinst.iso.sig"] = b"good signature"
            self.server.files[folder + "SHA256SUMS"] = f"{hashlib.sha256(data).hexdigest()}  debian-testing-amd64-netinst.iso\n".encode()
            self.server.dates[folder + "SHA256SUMS"] = date
        build(b"week one" * 50, "Mon, 30 Nov 2026 08:42:58 GMT")
        self.update()
        build(b"week two" * 50, "Mon, 07 Dec 2026 08:42:58 GMT")
        p, (o,) = self.update()
        self.assertIn("rolling/debian-testing-amd64-netinst.iso.sig", o.archived)
        old = self.folder / "rolling" / "_archive" / "20261130"
        self.assertTrue((old / "debian-testing-amd64-netinst.iso.sig").is_file())
        self.assertTrue((self.folder / "rolling" / "debian-testing-amd64-netinst.iso.sig").is_file())

    def test_keep_count(self):
        self.settings["keep"]["debian/13"] = 0
        self.update()
        self.publish("13.8.0")
        self.update()
        self.assertFalse((self.folder / "13" / "_archive").exists())

    def test_old_version_that_wont_go(self):
        # An archived version whose folder won't empty (a file open over a share leaves a hidden
        # .nfs* / .fuse_hidden* file: "Directory not empty") is left for the next run, and the new
        # download is still recorded
        self.settings["keep"]["debian/13"] = 0
        self.update()
        self.publish("13.8.0")
        real_rmtree = shutil.rmtree

        def busy(path, *a, **kw):
            if "_archive" in str(path):
                raise OSError(39, "Directory not empty", str(path))
            return real_rmtree(path, *a, **kw)
        with mock.patch.object(sys.modules["ostracker.files"].shutil, "rmtree", busy), \
                mock.patch.object(sys.modules["ostracker.files"].time, "sleep"):
            p, (o,) = self.update()
        self.assertEqual(o.failed, [])
        self.assertIn("couldn't remove old version 13.7.0 (Directory not empty", o.note)
        self.assertEqual(T.load_manifest(self.folder)["13"]["version"], "13.8.0")
        self.assertTrue((self.folder / "13" / "_archive" / "13.7.0").is_dir())
        self.update()                        # the next run removes it
        self.assertFalse((self.folder / "13" / "_archive").exists())

    def test_wrong_checksum(self):
        self.server.files.clear()
        self.publish("13.7.0", sums="0" * 64 + "  debian-13.7.0-amd64-netinst.iso\n")
        p, (o,) = self.update()
        self.assertIn("checksum", o.failed[0][1])
        self.assertEqual(list((self.folder / "13").glob("*.iso*")), [])
        self.assertNotIn("version", T.load_manifest(self.folder).get("13", {}))   # tried again next time

    def test_no_published_checksum_no_download(self):
        self.server.files.clear()
        self.publish("13.7.0", sums="")
        p, (o,) = self.update()
        self.assertIn("no published checksum", o.failed[0][1])
        self.assertFalse(any(r.endswith(".iso") for r in self.server.requests))

    def test_bad_signature_no_download(self):
        self.server.files.clear()
        self.publish("13.7.0", sig=b"forged")
        p, (o,) = self.update()
        self.assertIn("bad signature", o.failed[0][1])
        self.assertFalse(any(r.endswith(".iso") for r in self.server.requests))

    def test_end_of_life_line_is_archived(self):
        line12 = self.folder / "12"
        line12.mkdir(parents=True)
        (line12 / "debian-12.15.0-amd64-netinst.iso").write_bytes(b"twelve")
        T.save_manifest(self.folder, {"12": {"version": "12.15.0", "files": {
            "12/debian-12.15.0-amd64-netinst.iso": {"version": "12.15.0", "sha256": "a" * 64}}}})
        p, outcomes = self.update(today=date(2026, 12, 10))
        self.assertEqual(p.ended, ["12"])
        self.assertTrue((line12 / "_archive" / "12.15.0" / "debian-12.15.0-amd64-netinst.iso").is_file())
        self.assertNotIn("12", T.load_manifest(self.folder))

    def ended_line(self):
        line12 = self.folder / "12"
        line12.mkdir(parents=True)
        (line12 / "debian-12.15.0-amd64-netinst.iso").write_bytes(b"twelve")
        T.save_manifest(self.folder, {"12": {"version": "12.15.0", "files": {
            "12/debian-12.15.0-amd64-netinst.iso": {"version": "12.15.0", "sha256": "a" * 64}}}})
        return line12 / "_archive" / "12.15.0" / "debian-12.15.0-amd64-netinst.iso"

    def test_keep_default(self):
        # a line without a count of its own follows keep_default (0: no old versions)
        self.settings["keep_default"] = 0
        self.update()
        self.publish("13.8.0")
        p, (o,) = self.update()
        self.assertFalse((self.folder / "13" / "_archive").exists())
        self.assertIn("removed old version(s) 13.7.0 (keeping no old versions)", o.note)

    def test_entry_count(self):
        # an entry's own count: for its lines without one, before keep_default; a line's own wins
        self.settings.update(keep_default=None, keep={"debian": 0})
        self.assertEqual(T.keep_count(self.settings, "debian", "13"), 0)
        self.assertEqual(T.keep_count(self.settings, "debian", "14"), 0)          # a new line too
        self.assertIsNone(T.keep_count(self.settings, "fedora", "43"))
        self.assertIsNone(T.keep_count(self.settings, "debian", "12", ended=True))  # keep_ended
        self.settings["keep"]["debian/13"] = 2
        self.assertEqual(T.keep_count(self.settings, "debian", "13"), 2)
        self.settings["keep"] = {"debian": 0}
        self.update()
        self.publish("13.8.0")
        p, (o,) = self.update()
        self.assertFalse((self.folder / "13" / "_archive").exists())

    def test_own_count_wins_over_the_default(self):
        self.settings.update(keep_default=0, keep={"debian/13": None})        # null: every old version
        self.update()
        self.publish("13.8.0")
        self.update()
        self.assertTrue((self.folder / "13" / "_archive" / "13.7.0").is_dir())

    def test_ended_line_keeps_its_last_files(self):
        self.settings["keep_default"] = 0                  # keep_ended (the default) protects it
        kept = self.ended_line()
        p, outcomes = self.update(today=date(2026, 12, 10))
        self.assertTrue(kept.is_file())
        self.assertEqual(T.trim_folder("debian", self.folder, self.settings), [])
        self.assertEqual(T.lines_without_keep("debian", self.folder, self.settings), [])

    def test_ended_line_follows_the_keep_count_when_asked(self):
        self.settings.update(keep_default=0, keep_ended=False)
        kept = self.ended_line()
        p, outcomes = self.update(today=date(2026, 12, 10))
        self.assertFalse(kept.exists())
        self.assertIn("removed old version(s) 12.15.0", next(o for o in outcomes if o.line == "12").note)

    def test_trim_ended_line_with_keep_ended_off(self):
        kept = self.ended_line()
        self.update(today=date(2026, 12, 10))                 # retired: keep_default None keeps it
        self.assertTrue(kept.is_file())
        self.settings.update(keep_default=1, keep_ended=False)
        self.assertEqual(T.trim_folder("debian", self.folder, self.settings), [])     # 1 old version: still kept
        self.settings["keep_default"] = 0
        (gone,) = T.trim_folder("debian", self.folder, self.settings)
        self.assertEqual(gone[:2], ("12", "12.15.0"))
        self.assertFalse(kept.exists())

    def test_rolling_waits_until_due(self):
        self.entry["channels"] = {"rolling": self.entry["channels"]["stable"]}
        del self.entry["channels"]["rolling"]["line"]                  # every version: the "rolling" line
        self.settings["follow"]["debian"]["channels"] = ["rolling"]
        self.update(today=date(2026, 12, 1))
        self.publish("13.8.0")
        p, outcomes = self.update(today=date(2026, 12, 10))             # monthly: not yet
        self.assertEqual([(r.version, due) for r, due in p.waiting], [("13.8.0", "2026-12-31")])
        p, (o,) = self.update(today=date(2027, 1, 2))
        self.assertEqual([n for n, _ in o.downloaded], ["debian-13.8.0-amd64-netinst.iso"])

    def test_explain_changes_nothing(self):
        p = T.plan("debian", self.entry, self.settings, self.root)
        (r, wanted), = p.releases
        self.assertEqual([a.name for a in T.todo(p, r, wanted)], ["debian-13.7.0-amd64-netinst.iso"])
        self.assertFalse(self.folder.exists())


    # verify, trim, delete: on what two updates left (13.8.0 current, 13.7.0 archived)

    def two_versions(self):
        self.update()
        self.publish("13.8.0")
        self.update()

    def states(self):
        return {c.path: c.state for c in T.verify_folder(self.folder)}

    def test_verify(self):
        self.two_versions()
        self.assertEqual(self.states(), {
            "13/debian-13.8.0-amd64-netinst.iso": "ok",
            "13/_archive/13.7.0/debian-13.7.0-amd64-netinst.iso": "ok",
            "13/_archive/13.7.0/SHA256SUMS": "ok",
            "13/_archive/13.7.0/SHA256SUMS.sign": "ok"})
        (self.folder / "13" / "debian-13.8.0-amd64-netinst.iso").write_bytes(b"damaged")
        (self.folder / "13" / "_archive" / "13.7.0" / "debian-13.7.0-amd64-netinst.iso").unlink()
        (self.folder / "13" / "_archive" / "13.7.0" / "stray.txt").write_text("?")
        states = self.states()
        self.assertEqual(states["13/debian-13.8.0-amd64-netinst.iso"], "changed")
        self.assertEqual(states["13/_archive/13.7.0/debian-13.7.0-amd64-netinst.iso"], "missing")
        self.assertEqual(states["13/_archive/13.7.0/stray.txt"], "no checksum")

    def test_entry_folders(self):
        self.two_versions()
        (self.root / "linux" / "not-an-entry").mkdir()
        self.assertEqual([(k, e) for k, e, _ in T.entry_folders(self.root, self.settings)], [("linux", "debian")])

    def test_trim(self):
        self.two_versions()
        self.assertEqual(T.trim_folder("debian", self.folder, self.settings), [])      # no keep count: keep all
        self.assertEqual(T.lines_without_keep("debian", self.folder, self.settings), ["13"])
        self.settings["keep"]["debian/13"] = 0
        (gone,) = T.trim_folder("debian", self.folder, self.settings, dry_run=True)
        self.assertEqual(gone[:2], ("13", "13.7.0"))
        self.assertTrue((self.folder / "13" / "_archive" / "13.7.0").is_dir())          # dry run
        T.trim_folder("debian", self.folder, self.settings)
        self.assertFalse((self.folder / "13" / "_archive").exists())
        self.assertTrue((self.folder / "13" / "debian-13.8.0-amd64-netinst.iso").is_file())

    def cli(self, *args):
        T.save_settings(self.settings)
        with mock.patch.object(sys, "stdin") as stdin:
            stdin.isatty.return_value = False
            try:
                return T.main(list(args))
            except SystemExit as e:
                return e.code

    def test_kind_folder_command(self):
        # folder --kind: a kind's own folder; what's there already is moved or left only when asked
        self.two_versions()
        elsewhere = self.root.parent / (self.root.name + "-linux")
        self.addCleanup(shutil.rmtree, elsewhere, True)
        self.assertIn("--move", self.cli("folder", "--kind", "linux", str(elsewhere)))
        self.assertTrue(self.folder.is_dir())                                              # nothing changed
        self.assertIn("inside one another", self.cli("folder", "--kind", "linux", str(self.root / "linux" / "x")))
        self.assertEqual(self.cli("folder", "--kind", "linux", str(elsewhere), "--move"), 0)
        self.settings = T.load_settings()
        self.assertEqual(self.settings["folders"], {"linux": str(elsewhere.resolve())})
        self.assertFalse((self.root / "linux" / "debian").exists())
        self.assertEqual(self.folder, elsewhere.resolve() / "debian")
        self.assertEqual([(k, i) for k, i, _ in T.entry_folders(self.root, self.settings)], [("linux", "debian")])
        self.assertEqual(set(self.states().values()), {"ok"})                              # moved whole
        (elsewhere / "stray").mkdir()
        self.assertEqual(self.cli("folder", "--kind", "linux", "--default", "--leave"), 0)  # no entry folder in the way
        self.settings = T.load_settings()
        self.assertEqual(self.settings["folders"], {})
        self.assertTrue((elsewhere / "debian" / "manifest.json").is_file())                 # left there
        (self.root / "linux" / "debian").mkdir(parents=True)
        (self.root / "linux" / "debian" / "manifest.json").write_text("{}")
        self.settings["folders"] = {"linux": str(elsewhere)}
        self.assertIn("already has debian", self.cli("folder", "--kind", "linux", "--default", "--move"))

    def test_delete_command(self):
        self.two_versions()
        old = "13/_archive/13.7.0/debian-13.7.0-amd64-netinst.iso"
        self.assertEqual(self.cli("delete", "debian"), 0)                               # only lists
        self.assertTrue((self.folder / old).is_file())
        self.assertIn("--yes", self.cli("delete", "debian", old))                       # no keyboard: not without --yes
        self.assertEqual(self.cli("delete", "debian", old, "--yes"), 0)
        self.assertFalse((self.folder / old).exists())
        self.assertIn("Not one of its files", self.cli("delete", "debian", "../../x", "--yes"))
        self.assertEqual(self.cli("delete", "debian", "--all", "--yes"), 0)
        self.assertEqual(T.entry_folders(self.root, self.settings), [])

    def test_deleted_current_file_comes_back(self):
        self.update()
        current = "13/debian-13.7.0-amd64-netinst.iso"
        T.delete_file(self.root, self.folder, current)
        self.assertFalse((self.folder / "13" / "SHA256SUMS").exists())      # went with the line's last file
        p, (o,) = self.update()
        self.assertEqual([n for n, _ in o.downloaded], ["debian-13.7.0-amd64-netinst.iso"])
        self.assertEqual(self.states(), {current: "ok"})

    def test_verify_and_trim_commands(self):
        self.two_versions()
        self.assertEqual(self.cli("verify"), 0)
        (self.folder / "13" / "debian-13.8.0-amd64-netinst.iso").write_bytes(b"damaged")
        self.assertEqual(self.cli("verify", "debian"), 1)
        self.assertEqual(self.cli("trim", "--dry-run"), 0)
        self.assertTrue((self.folder / "13" / "_archive").exists())
        self.settings["keep"]["debian/13"] = 0
        self.assertEqual(self.cli("trim"), 0)
        self.assertFalse((self.folder / "13" / "_archive").exists())
        self.assertIn("No downloaded files", self.cli("verify", "fedora"))

    def with_mirrors(self):
        """Two mirrors of /debian-cd/ on the same test server; you are in Frankfurt."""
        self.entry["mirrors"] = {"official": self.base + "/debian-cd/", "list": [
            {"url": self.base + "/near/debian-cd/", "country": "DE", "at": [49.6, 11.0]},
            {"url": self.base + "/next/debian-cd/", "country": "FR", "at": [48.9, 2.3]},
            {"url": self.base + "/far/debian-cd/", "country": "JP", "at": [35.7, 139.7]}]}
        self.settings["mirror_mode"] = "timezone"
        p = mock.patch.object(T, "find_location", lambda settings, fresh=False, online=True: (50.1, 8.7, "test", "DE"))
        p.start()
        self.addCleanup(p.stop)
        for path, data in list(self.server.files.items()):
            if path.endswith(".iso"):
                self.server.files["/near" + path] = data
                self.server.files["/next" + path] = data

    ISO = "/debian-cd/13.7.0/amd64/iso-cd/debian-13.7.0-amd64-netinst.iso"

    def test_images_from_the_fastest_nearby_mirror(self):
        self.with_mirrors()
        timed = []

        def probe(url, tries=None):                                      # the mirror answers faster
            timed.append(url)
            return 0.1 if "/near/" in url else 0.5
        with mock.patch.object(T, "MIRROR_CANDIDATES", 1), mock.patch.object(T, "probe_mirror", probe):
            _, (o,) = self.update()
        self.assertEqual(len(timed), 2)                                  # the nearest and the official server
        self.assertEqual(o.failed, [])
        self.assertIn("/near" + self.ISO, self.server.requests)
        self.assertNotIn(self.ISO, self.server.requests)
        self.assertFalse(any(r.startswith("/far") for r in self.server.requests))
        gets = [r for r in self.server.requests if r.endswith("SHA256SUMS")]
        self.assertTrue(gets and all(r.startswith("/debian-cd/") for r in gets))   # checksums: official only
        self.assertEqual(T._read_mirror_cache("mirrors.json")["debian"]["base"], self.base + "/near/debian-cd/")

    def test_failover_to_the_fastest_that_works(self):
        # your pick has a bad copy: that one download comes from the fastest other server, which
        # is a mirror here (the official server is slower); your pick stays
        self.with_mirrors()
        self.server.files["/near" + self.ISO] = b"x" * len(self.server.files[self.ISO])   # same size, wrong bytes
        self.settings.update(mirror_mode="manual", mirror={"debian": "127.0.0.1"})
        self.entry["mirrors"]["list"][0]["url"] = self.base + "/near/debian-cd/"
        speeds = {"/next/": 0.1, "/far/": 0.05}

        def probe(url, tries=None):
            return next((t for k, t in speeds.items() if k in url), 0.4)
        with mock.patch.object(T, "probe_mirror", probe), \
                mock.patch.object(T, "mirror_base", lambda e, h: self.base + "/near/debian-cd/"):
            _, (o,) = self.update()
        self.assertEqual(o.failed, [])
        self.assertEqual((self.folder / "13" / "debian-13.7.0-amd64-netinst.iso").read_bytes(), image("13.7.0"))
        self.assertIn("/next" + self.ISO, self.server.requests)          # Europe's fastest, not Japan's
        self.assertNotIn(self.ISO, self.server.requests)                  # the official server: slower
        self.assertEqual(self.settings["mirror"], {"debian": "127.0.0.1"})

    def test_official_only_when_fastest(self):
        self.with_mirrors()
        self.server.files["/near" + self.ISO] = b"x" * len(self.server.files[self.ISO])
        self.settings.update(mirror_mode="manual", mirror={"debian": "127.0.0.1"})
        with mock.patch.object(T, "probe_mirror", lambda url, tries=None: 0.1 if "/debian-cd/13" in url[:40] else 0.5), \
                mock.patch.object(T, "mirror_base", lambda e, h: self.base + "/near/debian-cd/"):
            _, (o,) = self.update()
        self.assertEqual(o.failed, [])
        self.assertIn(self.ISO, self.server.requests)

    def test_a_crawling_download_switches_then_settles_for_the_fastest(self):
        # every server stays below the minimum: after the pick and 3 others, it finishes from
        # the fastest one seen, without a minimum (a speed setting never stops a download)
        self.with_mirrors()
        self.entry["mirrors"]["list"].append({"url": self.base + "/more/debian-cd/", "country": "DE", "at": [52.5, 13.4]})
        for path, data in list(self.server.files.items()):
            if path.startswith("/debian-cd/") and path.endswith(".iso"):
                self.server.files["/more" + path] = data
        self.settings.update(mirror_mode="manual", mirror={"debian": "127.0.0.1"}, mirror_min_speed=50)
        speeds = {"/near/": 1000, "/next/": 4000, "/more/": 2000, "/debian-cd/": 3000}
        real, calls = T.download_part, []

        def download_part(a, line_dir, progress, min_speed=None, window=30, any_server=False):
            where = next(k for k in speeds if a.url.split("127.0.0.1", 1)[1].split(":", 1)[-1].lstrip("0123456789").startswith(k))
            calls.append((where, min_speed))
            if min_speed:
                raise T.SlowDownload("slow", speeds[where])
            return real(a, line_dir, progress, any_server=any_server)
        with mock.patch.object(T, "download_part", download_part), \
                mock.patch.object(T, "probe_mirror", lambda url, tries=None: 0.1), \
                mock.patch.object(T, "mirror_base", lambda e, h: self.base + "/near/debian-cd/"):
            _, (o,) = self.update()
        self.assertEqual(o.failed, [])
        self.assertEqual(len(calls), 5)                                   # the pick, 3 others, then the fastest
        self.assertTrue(all(m for _, m in calls[:4]))
        self.assertEqual(calls[4], ("/next/", None))                     # 4000 B/s: the fastest seen
        self.assertEqual((self.folder / "13" / "debian-13.7.0-amd64-netinst.iso").read_bytes(), image("13.7.0"))
        self.assertEqual(self.settings["mirror"], {"debian": "127.0.0.1"})  # the choice stays

    def test_pause_stops_at_once_instead_of_switching_servers(self):
        # the web app's Pause, Cancel and Remove raise from the progress object: that stops the
        # download, it isn't a server failing (no other server is tried)
        self.with_mirrors()
        self.settings.update(mirror_mode="manual", mirror={"debian": "127.0.0.1"})

        class Stop(Exception):
            pass

        class Stopping(Quiet):
            def update(self, *a, **kw):
                raise Stop("cancelled")
        with mock.patch.object(T, "probe_mirror", side_effect=AssertionError("timed")), \
                mock.patch.object(T, "mirror_base", lambda e, h: self.base + "/near/debian-cd/"):
            p = T.plan("debian", self.entry, self.settings, self.root)
            (o,) = T.run(p, self.settings, self.root, progress_cls=Stopping)
        self.assertTrue(o.failed and "cancelled" in o.failed[0][1])
        isos = [r for r in self.server.requests if r.endswith(".iso")]
        self.assertEqual(isos, ["/near" + self.ISO])                     # only the pick, once

    def test_a_mirror_choice_that_fails_uses_the_official_server(self):
        self.with_mirrors()
        with mock.patch.object(T, "_write_mirror_cache", side_effect=OSError("read-only")), \
                mock.patch.object(T, "probe_mirror", lambda url, tries=None: 0.1):
            _, (o,) = self.update()
        self.assertEqual(o.failed, [])
        self.assertIn(self.ISO, self.server.requests)

    def test_official_mode_is_the_default(self):
        self.with_mirrors()
        self.settings.pop("mirror_mode")
        with mock.patch.object(T, "probe_mirror", side_effect=AssertionError("timed")):
            _, (o,) = self.update()
        self.assertEqual(o.failed, [])
        self.assertIn(self.ISO, self.server.requests)

    def test_manual_without_a_pick_is_official(self):
        self.with_mirrors()
        self.settings["mirror_mode"] = "manual"
        with mock.patch.object(T, "probe_mirror", side_effect=AssertionError("timed")):
            _, (o,) = self.update()
        self.assertEqual(o.failed, [])
        self.assertIn(self.ISO, self.server.requests)

    def test_a_stopped_download_keeps_the_old_checksum_files(self):
        # the new release's image doesn't arrive (here: a bad copy; the same for pause, cancel or
        # a dropped server): the line keeps the old image and the checksum files that cover it
        self.update()
        old_sums = (self.folder / "13" / "SHA256SUMS").read_bytes()
        self.publish("13.8.0")
        self.server.files["/debian-cd/13.8.0/amd64/iso-cd/debian-13.8.0-amd64-netinst.iso"] = b"broken" * 400
        _, (o,) = self.update()
        self.assertTrue(o.failed)
        self.assertEqual(o.archived, [])
        self.assertEqual((self.folder / "13" / "SHA256SUMS").read_bytes(), old_sums)
        self.assertFalse((self.folder / "13" / "_archive").exists())
        rec = T.load_manifest(self.folder)["13"]
        self.assertEqual(rec["sidecars"]["SHA256SUMS"], "13.7.0")
        self.assertEqual(self.states(), {"13/debian-13.7.0-amd64-netinst.iso": "ok"})
        # once it arrives, the new checksum files come with it and the old ones are archived
        self.publish("13.8.0")
        _, (o,) = self.update()
        self.assertEqual(o.failed, [])
        self.assertIn("13/SHA256SUMS", o.archived)
        self.assertNotEqual((self.folder / "13" / "SHA256SUMS").read_bytes(), old_sums)

    def test_unverified_entry(self):
        # SteamOS: no checksum published; downloaded only for an entry marked unverified, with a
        # note, and its SHA-256 recorded so verify catches damage later
        spec = self.entry["channels"]["stable"]
        del spec["checksums"], spec["signature"]
        p, (o,) = self.update()
        self.assertEqual(o.downloaded, [])
        self.assertIn("no published checksum", o.failed[0][1])
        self.entry["unverified"] = {"page": "https://example.org/help", "download": "https://example.org/latest",
                                    "why": "no checksum"}
        p, (o,) = self.update()
        self.assertEqual(o.failed, [])
        self.assertIn("NOT VERIFIED", o.note)
        rec = T.load_manifest(self.folder)["13"]["files"]["13/debian-13.7.0-amd64-netinst.iso"]
        self.assertEqual((rec["sha256"], rec["signature"]), (hashlib.sha256(image("13.7.0")).hexdigest(), "not verified"))
        entries = {"debian": self.entry}
        with mock.patch.object(sys.modules["ostracker.cli"], "_entries", lambda: entries):
            self.settings["follow"] = {}
            self.assertIn("add --yes", self.cli("follow", "debian", "--line", "13"))     # asks first
            self.assertNotIn("debian", T.load_settings()["follow"])
            self.assertEqual(self.cli("follow", "debian", "--line", "13", "--yes"), 0)
            self.assertIn("debian", T.load_settings()["follow"])

    def test_follow_command_releases(self):
        # with end-of-life dates: the supported releases there are now, not new ones; --line
        # adds, --drop-line removes, --line all is every supported release, new ones too
        self.publish("12.9.0")                                   # 12 ended in 2001: not offered
        self.publish("14.1.0")                                   # no date yet: the newest, offered
        entries = {"debian": self.entry}
        with mock.patch.object(sys.modules["ostracker.cli"], "_entries", lambda: entries):
            self.settings["follow"] = {}
            # no release chosen: without a terminal it lists them and stops; with one, it asks
            said = self.cli("follow", "debian")
            self.assertIn("supported releases: 14, 13. Choose with --line", said)
            self.assertNotIn("debian", T.load_settings()["follow"])
            with mock.patch.object(sys, "stdin") as stdin, \
                    mock.patch("builtins.input", side_effect=["15", "1, 13"]) as asked:
                stdin.isatty.return_value = True
                self.assertEqual(T.main(["follow", "debian"]), 0)
            self.assertEqual(asked.call_count, 2)                # 15 isn't one: asked again
            self.settings = T.load_settings()
            del self.settings["follow"]["debian"]
            T.save_settings(self.settings)
            with mock.patch.object(sys, "stdin") as stdin, mock.patch("builtins.input", side_effect=["All", ""]):  # a second ask ends, not loops
                stdin.isatty.return_value = True
                self.assertEqual(T.main(["follow", "debian"]), 0)
            self.assertIsNone(T.load_settings()["follow"]["debian"]["lines"])     # All, any letter case
            # --drop-line on a system not followed yet: every supported release but that one, unasked
            self.settings = T.load_settings()
            del self.settings["follow"]["debian"]
            self.assertEqual(self.cli("follow", "debian", "--drop-line", "13"), 0)
            self.assertEqual(T.load_settings()["follow"]["debian"]["lines"], ["14"])
            self.settings = T.load_settings()
            del self.settings["follow"]["debian"]
            T.save_settings(self.settings)
            with mock.patch.object(sys, "stdin") as stdin, mock.patch("builtins.input", return_value="newest, 13"):
                stdin.isatty.return_value = True
                self.assertEqual(T.main(["follow", "debian"]), 0)
            self.assertEqual(T.load_settings()["follow"]["debian"]["lines"], ["newest", "13"])
            s = T.load_settings()
            s["follow"]["debian"]["lines"] = ["14", "13"]                # back to the answer above
            T.save_settings(s)
            self.assertEqual(T.load_settings()["follow"]["debian"]["lines"], ["14", "13"])
            self.settings = T.load_settings()
            self.assertEqual(self.cli("follow", "debian", "--drop-line", "14"), 0)
            self.assertEqual(T.load_settings()["follow"]["debian"]["lines"], ["13"])
            self.settings = T.load_settings()
            self.assertEqual(self.cli("follow", "debian", "--line", "14"), 0)
            self.assertEqual(T.load_settings()["follow"]["debian"]["lines"], ["13", "14"])
            self.settings = T.load_settings()
            self.assertIn("no releases", self.cli("follow", "debian", "--drop-line", "13", "--drop-line", "14"))
            self.assertEqual(self.cli("follow", "debian", "--line", "all"), 0)
            self.assertIsNone(T.load_settings()["follow"]["debian"]["lines"])
            self.settings = T.load_settings()
            self.assertEqual(self.cli("follow", "debian", "--edition", "dvd"), 0)   # other changes: as it was
            self.assertIsNone(T.load_settings()["follow"]["debian"]["lines"])
            self.settings["follow"] = {}
            del self.entry["eol"]                                # no dates: the newest release
            self.assertEqual(self.cli("follow", "debian"), 0)
            self.assertIsNone(T.load_settings()["follow"]["debian"]["lines"])

    def test_keep_command(self):
        self.assertEqual(self.cli("keep", "default", "0"), 0)
        self.assertEqual(T.load_settings()["keep_default"], 0)
        self.assertEqual(self.cli("keep", "debian/13", "all"), 0)
        self.assertEqual(T.load_settings()["keep"], {"debian/13": None})
        self.settings = T.load_settings()
        self.assertEqual(self.cli("keep", "debian/13", "default"), 0)
        self.assertEqual(T.load_settings()["keep"], {})
        self.settings = T.load_settings()
        self.assertEqual(self.cli("keep", "debian", "2"), 0)                # a whole entry
        self.assertEqual(T.load_settings()["keep"], {"debian": 2})
        self.settings = T.load_settings()
        self.assertEqual(self.cli("keep", "debian", "default"), 0)
        self.assertEqual(T.load_settings()["keep"], {})
        self.settings = T.load_settings()
        self.assertEqual(self.cli("keep", "ended", "no"), 0)
        self.assertIs(T.load_settings()["keep_ended"], False)
        self.settings = T.load_settings()
        self.assertEqual(self.cli("keep"), 0)                        # shows them
        self.assertIn("yes|no", self.cli("keep", "ended", "maybe"))
        self.assertIn("a number", self.cli("keep", "default", "some"))

    def test_update_reports_what_the_keep_count_removed(self):
        self.settings["keep"]["debian/13"] = 0
        self.update()
        self.publish("13.8.0")
        p, (o,) = self.update()
        self.assertIn("removed old version(s) 13.7.0", o.note)


class Quiet:
    """Stands in for the progress bars."""
    def __init__(self, sizes):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def start(self, *a, **k):
        pass

    def update(self, *a):
        pass

    def finish(self, *a, **k):
        pass

    def status(self, *a):
        pass

    def print_above(self, text):
        pass


class KeepSettings(unittest.TestCase):
    """keep_default: 0 for a fresh install, "keep all" (null) for a settings file from before."""
    def setUp(self):
        path = T.settings_path()
        path.unlink(missing_ok=True)
        self.addCleanup(path.unlink, missing_ok=True)

    def test_fresh_install_keeps_no_old_versions(self):
        s = T.load_settings()
        self.assertEqual((s["keep_default"], s["keep_ended"]), (0, True))
        T.save_settings(s)
        self.assertEqual(T.load_settings()["keep_default"], 0)

    def test_older_settings_keep_everything(self):
        path = T.settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"follow": {}, "keep": {"debian/13": 2}}')
        s = T.load_settings()
        self.assertIsNone(s["keep_default"])
        self.assertIsNone(T.keep_count(s, "debian", "12"))
        self.assertEqual(T.keep_count(s, "debian", "13"), 2)

    def test_damaged_or_odd_values_keep_everything(self):
        path = T.settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{not json")
        self.assertIsNone(T.load_settings()["keep_default"])
        for odd in ('-1', '"3"', 'true'):
            path.write_text('{"keep_default": %s}' % odd)
            self.assertIsNone(T.load_settings()["keep_default"], odd)

    def test_keep_count(self):
        s = dict(T.DEFAULTS, keep={"debian/13": 3, "debian/12": None}, keep_default=0, keep_ended=True)
        self.assertEqual(T.keep_count(s, "debian", "13"), 3)
        self.assertIsNone(T.keep_count(s, "debian", "12"))              # its own: every one
        self.assertEqual(T.keep_count(s, "debian", "11"), 0)            # the default
        self.assertIsNone(T.keep_count(s, "debian", "11", ended=True))  # ended: kept
        self.assertEqual(T.keep_count(s, "debian", "13", ended=True), 3)   # its own count still wins
        s["keep_ended"] = False
        self.assertEqual(T.keep_count(s, "debian", "11", ended=True), 0)


class Newest(unittest.TestCase):
    """Following the newest release ("newest" in a system's lines): the newest supported release
    that has every followed edition on every followed CPU type the current release had. Uses
    Update's stand-in mirror and helpers, without running Update's own tests again."""
    setUpClass = classmethod(Update.setUpClass.__func__)
    tearDownClass = classmethod(Update.tearDownClass.__func__)
    fake_verify, publish, update, folder = Update.fake_verify, Update.publish, Update.update, Update.folder

    def setUp(self):
        Update.setUp(self)
        self.entry["eol"]["14"] = "2099-01-01"
        self.entry["editions"][1]["match"] = r"-DVD-1\.iso$"
        self.settings["follow"]["debian"]["lines"] = ["newest"]

    def put(self, version, *files):
        """Publish a version with these (edition, CPU folder) files; it replaces that version's
        checksum files, so list every file the version should have."""
        sums = {}
        for edition, cpu in files:
            folder = f"/debian-cd/{version}/{cpu}/iso-cd/"
            name = f"debian-{version}-{cpu}-{'netinst' if edition == 'netinst' else 'DVD-1'}.iso"
            data = image(version + cpu + edition)
            self.server.files[folder + name] = data
            sums.setdefault(folder, []).append(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
        for folder, lines in sums.items():
            self.server.files[folder + "SHA256SUMS"] = "".join(lines).encode()
            self.server.files[folder + "SHA256SUMS.sign"] = b"good signature"

    def plan(self):
        p = T.plan("debian", self.entry, self.settings, self.root)
        self.assertEqual(p.errors, [])
        return p

    @staticmethod
    def stable(p):
        return sorted(r.line for r, _ in p.releases if r.channel == "stable")

    def two_cpus(self):
        self.entry["cpu"]["arm64"] = "arm64"
        self.settings["cpu"] = ["x86-64", "arm64"]

    def test_newest_follows_the_newest_ready_release(self):
        self.put("14.1.0", ("netinst", "amd64"))
        p = self.plan()
        self.assertEqual(self.stable(p), ["14"])
        self.assertEqual((p.newest, p.newest_waiting), ("14", []))

    def test_newest_waits_for_every_followed_edition(self):
        self.settings["follow"]["debian"]["editions"] = ["netinst", "dvd"]
        self.put("13.7.0", ("netinst", "amd64"), ("dvd", "amd64"))
        self.put("14.1.0", ("netinst", "amd64"))
        self.update()
        p = self.plan()
        self.assertEqual(self.stable(p), ["13"])
        self.assertEqual((p.newest, p.newest_waiting), ("13", [("14", ["dvd (x86-64)"])]))
        self.put("14.1.0", ("netinst", "amd64"), ("dvd", "amd64"))
        self.assertEqual(self.plan().newest, "14")

    def test_newest_waits_for_every_followed_cpu_the_current_release_had(self):
        self.two_cpus()
        self.put("13.7.0", ("netinst", "amd64"), ("netinst", "arm64"))
        self.update()
        self.put("14.1.0", ("netinst", "amd64"))
        p = self.plan()
        self.assertEqual((p.newest, p.newest_waiting), ("13", [("14", ["netinst (arm64)"])]))

    def test_newest_ignores_a_cpu_the_current_release_never_had(self):
        self.two_cpus()
        self.update()                                   # 13: x86-64 only
        self.put("14.1.0", ("netinst", "amd64"))
        p = self.plan()
        self.assertEqual((p.newest, p.newest_waiting), ("14", []))

    def test_moving_on_keeps_the_old_release(self):
        self.update()
        self.put("14.1.0", ("netinst", "amd64"))
        self.update()
        old = self.folder / "13" / "debian-13.7.0-amd64-netinst.iso"
        self.assertTrue(old.is_file())
        self.assertFalse((self.folder / "13" / T.ARCHIVE).exists())
        self.assertIn("13", T.load_manifest(self.folder))
        self.assertTrue((self.folder / "14" / "debian-14.1.0-amd64-netinst.iso").is_file())

    def test_newest_never_moves_back_when_the_current_release_vanishes(self):
        # 14 downloaded; then its folder answers "not found" (a mirror sync): 13 isn't taken
        self.put("14.1.0", ("netinst", "amd64"))
        self.update()
        self.assertFalse((self.folder / "13").exists())
        for name in [n for n in self.server.files if n.startswith("/debian-cd/14.1.0/")]:
            del self.server.files[name]
        p = self.plan()
        self.assertEqual((p.newest, self.stable(p)), ("", []))

    def test_newest_stays_when_an_added_edition_is_only_in_an_older_release(self):
        self.put("13.7.0", ("netinst", "amd64"), ("dvd", "amd64"))
        self.put("14.1.0", ("netinst", "amd64"))
        self.update()                                   # Newest: 14 (netinst)
        self.settings["follow"]["debian"]["editions"] = ["netinst", "dvd"]
        p = self.plan()
        self.assertEqual(self.stable(p), ["14"])
        self.assertEqual((p.newest, p.newest_waiting), ("14", [("14", ["dvd (x86-64)"])]))

    def test_newest_and_ticked_release(self):
        self.settings["follow"]["debian"]["lines"] = ["newest", "13"]
        self.put("14.1.0", ("netinst", "amd64"))
        self.assertEqual(self.stable(self.plan()), ["13", "14"])

    def test_newest_and_ticked_same_release(self):
        self.settings["follow"]["debian"]["lines"] = ["newest", "14"]
        self.put("14.1.0", ("netinst", "amd64"))
        self.assertEqual(self.stable(self.plan()), ["14"])

    def test_newest_nothing_ready(self):
        self.settings["follow"]["debian"]["editions"] = ["dvd"]
        self.put("14.1.0", ("netinst", "amd64"))
        p = self.plan()
        self.assertEqual((p.newest, self.stable(p)), ("", []))

    def test_newest_source_error_picks_nothing(self):
        def broken(eid, entry, channel, spec, want):
            raise RuntimeError("the mirror didn't answer (test)")
        with mock.patch.dict(T.FETCHERS, {"mirror": broken}):
            p = T.plan("debian", self.entry, self.settings, self.root)
        self.assertNotEqual(p.errors, [])
        self.assertEqual((p.newest, p.newest_waiting, p.releases), ("", [], []))

    def test_newest_numbered_lines_on_other_channels(self):
        # FreeBSD's snapshots are numbered too: they follow the release Newest picked
        self.entry["eol"]["15"] = "2099-01-01"
        self.entry["channels"]["rolling"] = dict(self.entry["channels"]["stable"])
        self.settings["follow"]["debian"]["channels"] = ["stable", "rolling"]

        def fake(eid, entry, channel, spec, want):
            return [T.Release(f"{n}.0", f"k{n}{channel}", [T.Asset(f"{n}-{channel}.iso", "u", edition="netinst", cpu="x86-64")],
                              line=str(n), channel=channel) for n in (15, 14)]
        with mock.patch.dict(T.FETCHERS, {"mirror": fake}):
            p = self.plan()
        self.assertEqual(p.newest, "15")
        self.assertEqual(sorted(r.line for r, _ in p.releases if r.channel == "rolling"), ["15"])

    # The command line

    cli = Update.cli

    def commands(self):
        return mock.patch.object(sys.modules["ostracker.cli"], "_entries", lambda: {"debian": self.entry})

    @staticmethod
    def said():
        import builtins
        return "\n".join(" ".join(str(a) for a in c.args) for c in builtins.print.call_args_list)

    def lines_after(self, *args):
        self.cli(*args)
        self.settings = T.load_settings()
        return (self.settings["follow"].get("debian") or {}).get("lines", "not followed")

    def test_follow_newest_command(self):
        with self.commands():
            self.settings["follow"] = {}
            self.assertEqual(self.lines_after("follow", "debian", "--line", "newest"), ["newest"])
            self.settings["follow"]["debian"]["lines"] = ["13"]
            self.assertEqual(self.lines_after("follow", "debian", "--line", "newest"), ["13", "newest"])
            self.assertEqual(self.lines_after("follow", "debian", "--drop-line", "newest"), ["13"])
            self.settings["follow"]["debian"]["lines"] = ["newest"]
            self.assertIn("no releases", self.cli("follow", "debian", "--drop-line", "newest"))
            self.assertEqual(T.load_settings()["follow"]["debian"]["lines"], ["newest"])
            self.settings["follow"]["debian"]["lines"] = ["newest", "13"]
            self.assertIsNone(self.lines_after("follow", "debian", "--line", "all"))

    def test_follow_newest_needs_release_choices(self):
        del self.entry["eol"]
        with self.commands():
            self.settings["follow"] = {}
            self.assertIn("already follows its newest release", self.cli("follow", "debian", "--line", "newest"))
            self.assertNotIn("debian", T.load_settings()["follow"])

    def test_explain_says_what_newest_does(self):
        self.settings["follow"]["debian"]["editions"] = ["netinst", "dvd"]
        self.put("13.7.0", ("netinst", "amd64"), ("dvd", "amd64"))
        self.put("14.1.0", ("netinst", "amd64"))
        with self.commands():
            self.assertEqual(self.cli("explain", "debian"), 0)
        self.assertIn("Newest: 13", self.said())
        self.assertIn("14: waiting for dvd (x86-64)", self.said())

    def test_list_shows_newest(self):
        with self.commands():
            self.assertEqual(self.cli("list"), 0)
        self.assertIn("; newest)", self.said())

    def test_without_newest_unchanged(self):
        self.settings["follow"]["debian"]["lines"] = ["13"]
        self.put("14.1.0", ("netinst", "amd64"))
        p = self.plan()
        self.assertEqual((self.stable(p), p.newest), (["13"], ""))


if __name__ == "__main__":
    unittest.main()
