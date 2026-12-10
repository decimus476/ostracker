# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""scripts/list_health.py against a small web server on this computer: what counts as broken and
what's for review, and the weeks-in-a-row count kept in the issue. Offline.

Run from the project folder:  python3 -m unittest discover -s tests
"""
import _isolate  # noqa: F401  (first: throwaway settings folders)
import importlib.util
import os
import sys
import threading
import unittest
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))
from ostracker import tracker as T  # noqa: E402
from test_update import Mirror  # noqa: E402

_spec = importlib.util.spec_from_file_location("list_health", HERE.parent / "scripts" / "list_health.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
SUM = "ab" * 32


class Health(unittest.TestCase):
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
        for p in (mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1"}), mock.patch("builtins.print"),
                  mock.patch.object(T, "verify_signature", self.fake_verify)):
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def fake_verify(data, sig, entry, keys_dir=None):
        if Path(sig).read_bytes() != b"good signature":
            raise T.BadSignature("signed by an unknown key (test)")
        return "ok"

    def entry(self):
        return {"name": "Test OS", "kind": "linux", "section": "distributions", "eol": {"1": "2099-01-01"},
                "cpu": {"x86-64": "amd64"},
                "editions": [{"id": "dvd", "name": "DVD", "kind": "dvd", "match": r"-dvd\.iso$", "main": True},
                             {"id": "net", "name": "Net", "kind": "netinst", "match": r"-net\.iso$"}],
                "channels": {"stable": {"source": "mirror",
                                        "versions": [{"index": self.base + "/os/", "match": r"^(\d+\.\d+)/$"}],
                                        "line": r"^(\d+)\.", "folders": ["{index}{version}/"],
                                        "checksums": "SHA256SUMS", "signature": "SHA256SUMS.sign"}}}

    def publish(self, files, listed, signature=b"good signature", modified="Mon, 07 Dec 2026 04:00:00 GMT"):
        for name in files:
            self.server.files[f"/os/1.2/{name}"] = b"iso"
            self.server.dates[f"/os/1.2/{name}"] = modified
        self.server.files["/os/1.2/SHA256SUMS"] = "".join(f"{SUM}  {n}\n" for n in listed).encode()
        self.server.files["/os/1.2/SHA256SUMS.sign"] = signature

    def check(self, entry=None):
        return H.check(("test", entry or self.entry()), today=date(2026, 12, 10))

    def test_healthy(self):
        self.publish(["test-1.2-dvd.iso", "test-1.2-net.iso"], ["test-1.2-dvd.iso", "test-1.2-net.iso"])
        r = self.check()
        self.assertEqual((r.broken, r.review, r.versions), ([], [], ["stable 1: 1.2"]))

    def test_broken(self):
        self.publish(["test-1.2-net.iso"], [], signature=b"other key")
        r = self.check()
        self.assertEqual(len(r.broken), 2)
        self.assertIn("doesn't check out", r.broken[0])
        self.assertIn("main edition (DVD)", r.broken[1])
        self.publish(["test-1.2-dvd.iso", "test-1.2-net.iso"], ["test-1.2-dvd.iso"])
        (msg,) = self.check().broken
        self.assertIn("`test-1.2-net.iso` isn't in its checksum file", msg)
        self.server.files = {}
        (msg,) = self.check().broken
        self.assertEqual(msg, "stable: no release found")

    def test_for_review(self):
        self.publish(["test-1.2-dvd.iso"], ["test-1.2-dvd.iso"], modified="Mon, 02 Sep 2024 04:00:00 GMT")
        (msg,) = self.check().review
        self.assertTrue(msg.startswith("QUIET:"), msg)
        e = self.entry()
        e["eol"] = {"1": "2026-01-01"}
        r = self.check(e)
        self.assertEqual((r.broken, r.review), ([], ["EOL: every stable release line has reached its end of life"]))

    def test_report_and_weeks(self):
        ok, bad = H.Result("a", {"name": "Alpha"}), H.Result("b", {"name": "Beta"})
        bad.broken.append("stable: no release found")
        issue = {"body": 'x\n<!-- list-health-state: {"weeks": {"b": 2, "gone": 5}} -->\n'}
        before = H.previous_weeks(issue)
        weeks = {r.eid: before.get(r.eid, 0) + 1 for r in (ok, bad) if r.broken}
        self.assertEqual(weeks, {"b": 3})
        text = H.report([ok, bad], weeks, 2)
        self.assertIn("**1 broken**, 1 for review", text)
        self.assertIn("broken 3 weeks in a row: retire it?", text)


if __name__ == "__main__":
    unittest.main()
