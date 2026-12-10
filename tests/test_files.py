# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
# (mostly copied from Emu Tracker 1.9.1's tests/test_files.py)
"""Files OS Tracker keeps: safe writes, manifests, archiving and the keep count, the GitHub
token's limits, the one-copy-at-a-time lock and deleting files by hand. Everything happens in
temporary folders.

Run from the project folder:  python3 -m unittest discover -s tests
"""
import _isolate  # noqa: F401  (first: throwaway settings folders)
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from ostracker import tracker as T  # noqa: E402

PROJECT = Path(__file__).resolve().parent.parent


class TempFolder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)


class Index(unittest.TestCase):
    # tracker.X is the owning module's X, both ways
    def test_reads_and_writes_reach_the_owner(self):
        download = sys.modules["ostracker.download"]
        self.assertIs(T.download_part, download.download_part)
        with mock.patch.object(T, "DOWNLOAD_ATTEMPTS", 7):
            self.assertEqual(download.DOWNLOAD_ATTEMPTS, 7)
        self.assertEqual(download.DOWNLOAD_ATTEMPTS, 3)

    def test_imported_names_are_not_listed(self):
        self.assertEqual(T._OWNER["Path"] if "Path" in T._OWNER else None, None)
        self.assertEqual(T._OWNER["write_safely"], "common")

    def test_unknown_name(self):
        with self.assertRaises(AttributeError):
            T.no_such_name


class WriteSafely(TempFolder):
    def test_writes_and_replaces(self):
        p = self.dir / "a.json"
        T.write_safely(p, "one")
        T.write_safely(p, "two")
        self.assertEqual(p.read_text(encoding="utf-8"), "two")
        self.assertEqual(sorted(x.name for x in self.dir.iterdir()), ["a.json"])   # no temp file left

    def test_a_failed_write_keeps_the_old_file(self):
        p = self.dir / "a.json"
        T.write_safely(p, "good")
        with self.assertRaises(TypeError):
            T.write_safely(p, 12345)              # fails part-way: after the temp file is opened
        self.assertEqual(p.read_text(encoding="utf-8"), "good")
        self.assertEqual(sorted(x.name for x in self.dir.iterdir()), ["a.json"])

    @unittest.skipIf(os.name == "nt", "no file modes on Windows")
    def test_private_from_the_start(self):
        # the token must never sit in a file others can read, not even the temporary one
        modes, real_fsync = [], os.fsync
        common = sys.modules["ostracker.common"]

        def fsync(fd):
            modes.append(os.fstat(fd).st_mode & 0o777)
            real_fsync(fd)
        old = os.umask(0o022)
        try:
            with mock.patch.object(common.os, "fsync", fsync):
                T.write_safely(self.dir / "token.txt", "secret", private=True)
        finally:
            os.umask(old)
        self.assertEqual(modes, [0o600])
        self.assertEqual(os.stat(self.dir / "token.txt").st_mode & 0o777, 0o600)

    def test_makes_the_folder(self):
        T.write_safely(self.dir / "new" / "a.txt", "x")
        self.assertTrue((self.dir / "new" / "a.txt").is_file())


class Manifest(TempFolder):
    def test_round_trip_and_checksums(self):
        entry = self.dir / "debian"
        (entry / "13").mkdir(parents=True)
        (entry / "13" / "netinst.iso").write_bytes(b"data")
        manifest = {"stable": {"key": "k1", "files": {"13/netinst.iso": {"key": "k1", "sha256": "ab" * 32}}}}
        T.save_manifest(entry, manifest)
        self.assertEqual(T.load_manifest(entry), manifest)
        self.assertIn("13/netinst.iso", (entry / T.ARCHIVE_SUMS).read_text())

    def test_damaged_or_missing_is_empty(self):
        entry = self.dir / "debian"
        self.assertEqual(T.load_manifest(entry), {})
        entry.mkdir()
        (entry / "manifest.json").write_text('{"stable": {"files"')      # cut off half-way
        self.assertEqual(T.load_manifest(entry), {})


class KeepCount(TempFolder):
    """Old versions are only ever deleted when a keep count has been chosen."""
    def archive(self, *versions):
        line = self.dir / "13"
        line.mkdir(exist_ok=True)
        for i, v in enumerate(versions):
            f = line / "netinst.iso"
            f.write_bytes(v.encode())
            with mock.patch("builtins.print"):
                T.archive_or_delete(f, v, prune=False, keep=self.keep)
            os.utime(line / "_archive" / f"{v}__netinst.iso", (1000 + i, 1000 + i))
        return line / "_archive"

    def test_no_keep_count_keeps_everything(self):
        self.keep = None
        arch = self.archive("13.0", "13.1", "13.2", "13.3")
        self.assertEqual(len(T.read_sums(arch)), 4)
        self.assertEqual(T.prune_archive(arch), [])

    def test_keep_count(self):
        self.keep = None
        arch = self.archive("13.0", "13.1", "13.2")
        with mock.patch("builtins.print"):
            gone = T.prune_archive(arch, keep=1)
        self.assertEqual([v for v, _ in gone], ["13.1", "13.0"])
        self.assertEqual(sorted(T.read_sums(arch)), ["13.2__netinst.iso"])

    def test_dry_run_deletes_nothing(self):
        self.keep = None
        arch = self.archive("13.0", "13.1")
        self.assertEqual([v for v, _ in T.prune_archive(arch, keep=1, dry_run=True)], ["13.0"])
        self.assertEqual(len(list(arch.glob("*__*"))), 2)

    def test_keep_none(self):
        self.keep = None
        arch = self.archive("13.0", "13.1")
        with mock.patch("builtins.print"):
            T.prune_archive(arch, keep=0)
        self.assertEqual(list(arch.glob("*__*")), [])

    def test_archiving_applies_the_count(self):
        self.keep = 2
        arch = self.archive("13.0", "13.1", "13.2")
        self.assertEqual(len(list(arch.glob("*__*"))), 2)


class GitHubToken(unittest.TestCase):
    # the GitHub token goes to GitHub's API and nowhere else
    def sent(self, url):
        reqs = []
        opener = sys.modules["ostracker.net"]._GITHUB_OPENER
        with mock.patch.object(T, "GITHUB", {**T.GITHUB, "token": "secret-token"}), \
                mock.patch("urllib.request.urlopen", lambda req, timeout=None: reqs.append(req) or "ok"), \
                mock.patch.object(opener, "open", lambda req, timeout=None: reqs.append(req) or "ok"), \
                mock.patch("builtins.print"):
            T.http_open(url)
        req = reqs[0]
        return req.get_header("Authorization"), req

    def test_only_to_githubs_api(self):
        auth, req = self.sent("https://api.github.com/repos/o/r/releases/latest")
        self.assertEqual(auth, "Bearer secret-token")
        self.assertNotIn("Authorization", req.headers)     # not passed on if GitHub redirects
        for url in ("https://api.github.com.example.org/o/r",
                    "https://example.org/api.github.com/o/r",
                    "https://example.org/api/v1/repos/api.github.com/x",
                    "http://api.github.com/repos/o/r",
                    "https://github.com/o/r/releases/download/v1/tool.iso"):
            with self.subTest(url=url):
                self.assertIsNone(self.sent(url)[0])

    def test_redirects_keep_the_token_only_within_githubs_api(self):
        handler = sys.modules["ostracker.net"]._GitHubRedirect()
        req = urllib.request.Request("https://api.github.com/repos/old/name/releases/latest")
        req.add_unredirected_header("Authorization", "Bearer secret-token")
        moved = handler.redirect_request(req, None, 301, "Moved", {},
                                         "https://api.github.com/repositories/123/releases/latest")
        self.assertEqual(moved.get_header("Authorization"), "Bearer secret-token")
        away = handler.redirect_request(req, None, 302, "Found", {}, "https://example.org/x")
        self.assertIsNone(away.get_header("Authorization"))
        self.assertNotIn("Authorization", away.headers)


# Holds the lock in another program until its input is closed. Prints "held" once it has it.
HOLDER = """
import sys
sys.path.insert(0, sys.argv[1])
from ostracker import tracker as T
with T.COLLECTION_LOCK.hold(sys.argv[2]):
    print("held", flush=True)
    sys.stdin.read()
"""


class OtherProgram:
    def other_program(self, folder=None):
        p = subprocess.Popen([sys.executable, "-c", HOLDER, str(PROJECT / "src"), str(folder or self.dir)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.finish, p)
        self.assertEqual(p.stdout.readline().strip(), "held")
        return p

    @staticmethod
    def finish(p):
        p.kill()
        p.wait(10)
        for pipe in (p.stdin, p.stdout):
            if pipe and not pipe.closed:
                pipe.close()


class OneCopyAtATime(OtherProgram, TempFolder):
    def test_busy_while_another_program_works(self):
        p = self.other_program()
        with self.assertRaises(T.FolderBusy):
            with T.COLLECTION_LOCK.hold(self.dir):
                pass
        p.stdin.close()                           # the other program finishes...
        p.wait(10)
        with T.COLLECTION_LOCK.hold(self.dir):    # ...and we can start
            pass

    def test_a_crashed_program_leaves_no_lock(self):
        p = self.other_program()
        p.kill()
        p.wait(10)
        with T.COLLECTION_LOCK.hold(self.dir):
            pass

    def test_several_jobs_in_one_program_share_it(self):
        # the app will run a few downloads at once: all share the lock, and the last one lets go
        with T.COLLECTION_LOCK.hold(self.dir):
            with T.COLLECTION_LOCK.hold(self.dir):
                pass
            self.assertIsNotNone(T.COLLECTION_LOCK._file)       # the first job still holds it
        self.assertIsNone(T.COLLECTION_LOCK._file)
        p = self.other_program()                                 # now free for others
        p.stdin.close()
        p.wait(10)


class DeleteFiles(OtherProgram, TempFolder):
    """Deleting an entry's files by hand (the command line's delete, later the app)."""
    def setUp(self):
        super().setUp()
        self.root = self.dir
        self.entry = self.root / "linux" / "debian"
        line = self.entry / "13"
        line.mkdir(parents=True)
        (line / "debian-13.3.0-amd64-netinst.iso").write_bytes(b"s" * 10)
        rolling = self.entry / "rolling"
        rolling.mkdir()
        (rolling / "debian-testing-amd64-netinst.iso").write_bytes(b"n" * 7)
        arch = line / "_archive"
        arch.mkdir()
        (arch / "13.1__debian-13.1.0-amd64-netinst.iso").write_bytes(b"o" * 20)
        (arch / "13.2__debian-13.2.0-amd64-netinst.iso").write_bytes(b"p" * 30)
        os.utime(arch / "13.1__debian-13.1.0-amd64-netinst.iso", (1000, 1000))      # 13.2 is the newer one
        T.write_sums(arch, {"13.1__debian-13.1.0-amd64-netinst.iso": "a" * 64,
                            "13.2__debian-13.2.0-amd64-netinst.iso": "b" * 64})
        T.save_manifest(self.entry, {
            "stable": {"version": "13.3", "key": "k1", "files": {
                "13/debian-13.3.0-amd64-netinst.iso": {"key": "k1", "version": "13.3", "sha256": "c" * 64}}},
            "rolling": {"version": "20261207", "key": "k2", "files": {
                "rolling/debian-testing-amd64-netinst.iso": {"key": "k2", "version": "20261207",
                                                             "sha256": "d" * 64}}}})

    def test_listing(self):
        got = T.stored_files(self.entry)
        self.assertEqual([(ch, [f.path for f in fs]) for ch, fs in got.current],
                         [("stable", ["13/debian-13.3.0-amd64-netinst.iso"]),
                          ("rolling", ["rolling/debian-testing-amd64-netinst.iso"])])
        self.assertEqual([v for v, _ in got.older], ["13.2", "13.1"])  # newest first
        old = got.older[1][1][0]
        self.assertEqual((old.path, old.name, old.archived),
                         ("13/_archive/13.1__debian-13.1.0-amd64-netinst.iso",
                          "13/debian-13.1.0-amd64-netinst.iso", True))
        self.assertEqual(got.size, 10 + 7 + 20 + 30)
        self.assertTrue(T.stored_files(self.root / "linux" / "nothing").empty)

    def test_delete_an_older_version(self):
        f = T.delete_file(self.root, self.entry, "13/_archive/13.1__debian-13.1.0-amd64-netinst.iso")
        self.assertEqual(f.size, 20)
        arch = self.entry / "13" / "_archive"
        self.assertEqual(T.read_sums(arch), {"13.2__debian-13.2.0-amd64-netinst.iso": "b" * 64})
        T.delete_file(self.root, self.entry, "13/_archive/13.2__debian-13.2.0-amd64-netinst.iso")
        self.assertFalse(arch.exists())                     # empty: gone, checksum list too

    def test_delete_a_current_file(self):
        T.delete_file(self.root, self.entry, "13/debian-13.3.0-amd64-netinst.iso")
        self.assertFalse((self.entry / "13" / "debian-13.3.0-amd64-netinst.iso").exists())
        manifest = T.load_manifest(self.entry)
        self.assertEqual(T.channel_state(manifest, "stable")["files"], {})
        self.assertIn("rolling/debian-testing-amd64-netinst.iso", T.channel_state(manifest, "rolling")["files"])
        self.assertEqual(T.read_sums(self.entry), {"rolling/debian-testing-amd64-netinst.iso": "d" * 64})

    def test_only_listed_files(self):
        (self.dir / "secret.txt").write_text("keep")
        (self.entry / "mine.txt").write_text("keep")
        for path in ("../../secret.txt", str(self.dir / "secret.txt"), "manifest.json", "mine.txt",
                     "13/_archive/" + T.ARCHIVE_SUMS, "13\\debian-13.3.0-amd64-netinst.iso", "",
                     "13/../13/debian-13.3.0-amd64-netinst.iso", "13"):
            with self.assertRaises(FileNotFoundError, msg=path):
                T.delete_file(self.root, self.entry, path)
        self.assertTrue((self.dir / "secret.txt").exists())
        self.assertTrue((self.entry / "mine.txt").exists())

    def test_links_out_are_not_followed(self):
        (self.dir / "secret.txt").write_text("keep")
        link = self.entry / "13" / "_archive" / "13.0__evil.iso"
        link.symlink_to(self.dir / "secret.txt")
        self.assertNotIn("13/_archive/13.0__evil.iso", [f.path for f in T.stored_files(self.entry).files])
        T.delete_all(self.root, self.entry)
        self.assertTrue((self.dir / "secret.txt").exists())

    def test_delete_all(self):
        gone = T.delete_all(self.root, self.entry)
        self.assertEqual((len(gone.files), gone.size), (4, 67))
        self.assertFalse(self.entry.exists())               # nothing else was in it
        self.assertTrue((self.root / "linux").is_dir())
        self.assertTrue(T.delete_all(self.root, self.entry).empty)     # nothing left: fine

    def test_delete_all_keeps_other_files(self):
        (self.entry / "13" / "notes.txt").write_text("mine")
        T.delete_all(self.root, self.entry)
        self.assertEqual(sorted(p.relative_to(self.entry).as_posix() for p in self.entry.rglob("*")),
                         ["13", "13/notes.txt", "manifest.json"])
        self.assertTrue(T.stored_files(self.entry).empty)

    def test_not_while_another_program_works(self):
        self.other_program(self.root)
        with self.assertRaises(T.FolderBusy):
            T.delete_file(self.root, self.entry, "13/debian-13.3.0-amd64-netinst.iso")
        with self.assertRaises(T.FolderBusy):
            T.delete_all(self.root, self.entry)
        self.assertTrue((self.entry / "13" / "debian-13.3.0-amd64-netinst.iso").exists())


if __name__ == "__main__":
    unittest.main()
