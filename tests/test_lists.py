# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""The list and what it relies on: entry checks, key files and their fingerprints, checksum
files, and which release lines count as supported. Offline.

Run from the project folder:  python3 -m unittest discover -s tests
"""
import _isolate  # noqa: F401  (first: throwaway settings folders)
import copy
import json
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from ostracker import tracker as T  # noqa: E402

DEBIAN_KEYS = ["DF9B9C49EAA9298432589D76DA87E80D6294BE9B", "F41D30342F3546695F65C66942468F4009EA8AC3"]


class TheList(unittest.TestCase):
    def test_every_entry_loads(self):
        entries, problems = T.load()
        self.assertEqual(problems, [])
        self.assertIn("debian", entries)

    def test_list_is_in_the_standard_layout(self):
        import importlib.util
        path = Path(__file__).resolve().parent.parent / "scripts" / "format_list.py"
        spec = importlib.util.spec_from_file_location("format_list", path)
        fmt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fmt)
        self.assertEqual(fmt.format_list(json.loads(fmt.LIST.read_text(encoding="utf-8"))),
                         fmt.LIST.read_text(encoding="utf-8"), "run: python3 scripts/format_list.py")

    def test_debian_key_file_holds_the_pinned_keys(self):
        found = T.fingerprints((T.KEYS_DIR / "debian.asc").read_text())
        self.assertEqual(sorted(found), sorted(DEBIAN_KEYS))

    def test_fingerprint_spelling_doesnt_matter(self):
        self.assertEqual(T.normal("df9b 9c49 eaa9 2984 3258  9d76 da87 e80d 6294 be9b"), DEBIAN_KEYS[0])

    def test_damaged_key_file(self):
        text = (T.KEYS_DIR / "debian.asc").read_text().splitlines()
        text[5] = text[5][:10] + ("A" if text[5][10] != "A" else "B") + text[5][11:]
        with self.assertRaises(T.KeyFileError):
            T.fingerprints("\n".join(text))


class EntryChecks(unittest.TestCase):
    def setUp(self):
        entries, _ = T.load()
        self.debian = copy.deepcopy(entries["debian"])

    def bad(self, change, words, eid="debian"):
        e = copy.deepcopy(self.debian)
        change(e)
        with self.assertRaises(T.ListError) as cm:
            T.validate_entry(eid, e)
        self.assertIn(words, str(cm.exception))

    def test_good_entry(self):
        T.validate_entry("debian", self.debian)

    def test_bad_id(self):
        self.bad(lambda e: None, "ids are lowercase", eid="Debian 13")

    def test_unknown_key(self):
        self.bad(lambda e: e.update(colour="red"), "unknown keys")

    def test_wrong_pinned_fingerprint(self):
        self.bad(lambda e: e["keys"].update(fingerprints=DEBIAN_KEYS[:1]), "but the entry pins")

    def test_key_file_outside_the_keys_folder(self):
        self.bad(lambda e: e["keys"].update(file="../os.json"), "isn't in")

    def test_two_main_editions(self):
        self.bad(lambda e: [ed.update(main=True) for ed in e["editions"]], "exactly one edition")

    def test_unknown_source(self):
        self.bad(lambda e: e["channels"]["stable"].update(source="ftp"), "unknown source")

    def test_unknown_channel(self):
        self.bad(lambda e: e["channels"].update(beta=e["channels"]["stable"]), "channels are among")

    def test_bad_eol_date(self):
        self.bad(lambda e: e.update(eol={"13": "June 2028"}), "YYYY-MM-DD")

    def test_bad_regex(self):
        self.bad(lambda e: e["editions"][0].update(match="(unclosed"), "debian/")


class Checksums(unittest.TestCase):
    H = "ab" * 32

    def test_gnu(self):
        self.assertEqual(T.parse_checksums(f"{self.H}  a.iso\n{self.H} *b.iso\n"),
                         {"a.iso": "sha256:" + self.H, "b.iso": "sha256:" + self.H})

    def test_bsd(self):
        self.assertEqual(T.parse_checksums(f"SHA256 (FreeBSD-15.1-RELEASE-amd64-disc1.iso) = {self.H}"),
                         {"FreeBSD-15.1-RELEASE-amd64-disc1.iso": "sha256:" + self.H})

    def test_sections_and_the_strongest_hash(self):
        # GParted's and Clonezilla's CHECKSUMS.TXT: every hash of each file, in sections; B2SUMS
        # are as long as SHA-512 ones and must not be read as them
        md5, sha512, b2 = "1" * 32, "2" * 128, "3" * 128
        text = (f"### MD5SUMS:\n{md5}  g.iso\n\n### SHA256SUMS:\n{self.H}  g.iso\n\n"
                f"### SHA512SUMS:\n{sha512}  g.iso\n\n### B2SUMS:\n{b2}  g.iso\n{b2}  only-b2.iso\n")
        self.assertEqual(T.parse_checksums(text), {"g.iso": "sha512:" + sha512})
        # Without sections, the strongest whatever the order; a comment is just a comment
        self.assertEqual(T.parse_checksums(f"# checksums\n{self.H}  a.iso\n{md5}  a.iso\n"), {"a.iso": "sha256:" + self.H})

    def test_inside_a_clearsigned_message(self):
        text = ("-----BEGIN PGP SIGNED MESSAGE-----\nHash: SHA256\n\n"
                f"# Fedora-Workstation-Live-45.iso: 2400000000 bytes\nSHA256 (Fedora-Workstation-Live-45.iso) = {self.H}\n"
                "-----BEGIN PGP SIGNATURE-----\n\niQIzBAEBCAAdFiEE\n-----END PGP SIGNATURE-----\n")
        self.assertEqual(T.parse_checksums(text), {"Fedora-Workstation-Live-45.iso": "sha256:" + self.H})

    def test_other_lengths_and_junk(self):
        sums = T.parse_checksums(f"{'c' * 128}  big.iso\n{'d' * 63}  short.iso\nSHA256 (x.iso) = {'e' * 40}\nhello\n")
        self.assertEqual(sums, {"big.iso": "sha512:" + "c" * 128})

    def test_leading_dot_slash(self):
        self.assertEqual(T.parse_checksums(f"{self.H}  ./a.iso"), {"a.iso": "sha256:" + self.H})


class ReleaseLines(unittest.TestCase):
    entry = {"name": "Test", "eol": {"13": "2028-06-30", "12": "2026-06-10"}}

    def test_list_dates(self):
        today = date(2026, 12, 10)
        self.assertTrue(T.supported(self.entry, "13", "13.2", today))
        self.assertFalse(T.supported(self.entry, "12", "12.9", today))
        self.assertIsNone(T.supported(self.entry, "14", "14.0", today))

    def test_unknown_lines_only_the_newest(self):
        ok = T.line_filter({"name": "Test"}, date(2026, 12, 10))
        self.assertEqual([ok("3", "3.1"), ok("2", "2.9"), ok("1", "1.4")], [True, False, False])

    def test_known_lines_and_an_unknown_newer_one(self):
        ok = T.line_filter(self.entry, date(2026, 12, 10))
        self.assertEqual([ok("14", "14.0"), ok("13", "13.2"), ok("12", "12.9")], [True, True, False])


if __name__ == "__main__":
    unittest.main()
