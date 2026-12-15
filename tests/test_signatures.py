# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Signature checks with the real programs: sqv and gpg. A throwaway key is made with gpg for
each run; a test is skipped when the program it needs isn't installed.

One test checks Debian's real SHA256SUMS against the key file in the list; it goes online, so
it only runs when asked:  OSTRACKER_ONLINE=1 python3 -m unittest discover -s tests

Run from the project folder:  python3 -m unittest discover -s tests
"""
import _isolate  # noqa: F401  (first: throwaway settings folders)
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from ostracker import tracker as T  # noqa: E402

PROGRAMS = sys.modules["ostracker.programs"]
GPG = shutil.which("gpg")


def gpg(home, *args, data=None):
    return subprocess.run([GPG, "--batch", "--no-tty", "--homedir", str(home), *args],
                          input=data, capture_output=True, check=True)


def only(name):
    """find_program as if `name` were the only signature checker installed."""
    real = PROGRAMS.find_program
    return mock.patch.object(PROGRAMS, "find_program",
                             lambda n: real(n) if n == name else None)


@unittest.skipUnless(GPG, "gpg isn't installed (it makes the test keys)")
class Signatures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmp.name)
        cls.keys = cls.tmp / "keys"
        cls.keys.mkdir()
        cls.fp = {}
        for who in ("project", "stranger"):
            home = cls.tmp / f"gnupg-{who}"
            home.mkdir(mode=0o700)
            gpg(home, "--passphrase", "", "--quick-gen-key", f"{who} <{who}@example.invalid>",
                "ed25519", "sign", "never")
            out = gpg(home, "--with-colons", "--list-keys").stdout.decode()
            cls.fp[who] = next(l.split(":")[9] for l in out.splitlines() if l.startswith("fpr:"))
            (cls.keys / f"{who}.asc").write_bytes(gpg(home, "--armor", "--export").stdout)
            setattr(cls, f"home_{who}", home)
        cls.data = cls.tmp / "SHA256SUMS"
        cls.data.write_text("ab" * 32 + "  test.iso\n")
        cls.sig = cls.tmp / "SHA256SUMS.sign"
        cls.sig.write_bytes(gpg(cls.home_project, "--detach-sign", data=cls.data.read_bytes()).stdout)
        cls.forged = cls.tmp / "forged.sign"
        cls.forged.write_bytes(gpg(cls.home_stranger, "--detach-sign", data=cls.data.read_bytes()).stdout)
        cls.changed = cls.tmp / "changed"
        cls.changed.write_text("cd" * 32 + "  test.iso\n")

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["gpgconf", "--homedir", str(cls.home_project), "--kill", "all"], capture_output=True)
        subprocess.run(["gpgconf", "--homedir", str(cls.home_stranger), "--kill", "all"], capture_output=True)
        cls._tmp.cleanup()

    def entry(self, who="project"):
        return {"name": "Test", "keys": {"file": f"{who}.asc", "fingerprints": [self.fp[who]]}}

    def check(self, data, sig, who="project"):
        return T.verify_signature(data, sig, self.entry(who), keys_dir=self.keys)

    def test_key_file_fingerprint(self):
        # keys.py reads the same fingerprint gpg gives
        self.assertEqual(T.fingerprints((self.keys / "project.asc").read_text()), [self.fp["project"]])

    def each_checker(self, test):
        """Run test() once with each signature checker installed, as if it were the only one."""
        for name in ("sqv", "gpg"):
            if shutil.which(name):
                with self.subTest(checker=name), only(name):
                    test()

    def test_good_signature(self):
        self.each_checker(lambda: self.assertEqual(self.check(self.data, self.sig), "ok"))

    def test_changed_file(self):
        self.each_checker(lambda: self.assertRaises(T.BadSignature, self.check, self.changed, self.sig))

    def test_signed_by_someone_else(self):
        self.each_checker(lambda: self.assertRaises(T.BadSignature, self.check, self.data, self.forged))

    def test_signature_is_not_a_signature(self):
        junk = self.tmp / "junk.sign"
        junk.write_bytes(b"not a signature")
        self.each_checker(lambda: self.assertRaises(T.BadSignature, self.check, self.data, junk))

    def test_gpg_wants_a_pinned_key(self):
        # A key file holding a key the entry doesn't pin is caught when the list loads; gpg
        # checks the pin again anyway.
        entry = {"name": "Test", "keys": {"file": "project.asc", "fingerprints": [self.fp["stranger"]]}}
        with only("gpg"), self.assertRaises(T.BadSignature):
            T.verify_signature(self.data, self.sig, entry, keys_dir=self.keys)

    def test_clearsigned(self):
        # Lines starting with a dash and lines with trailing spaces are where the OpenPGP rules
        # for the signed text matter
        text = "# SHA256 checksums  \n-dash line\n" + "ab" * 32 + "  test.iso\n"
        signed = self.tmp / "CHECKSUM"
        signed.write_bytes(gpg(self.home_project, "--clearsign", data=text.encode()).stdout)
        changed = self.tmp / "CHECKSUM.changed"
        changed.write_text(signed.read_text().replace("test.iso", "evil.iso"))
        def test():
            self.assertEqual(T.verify_signature(signed, None, self.entry(), keys_dir=self.keys), "ok")
            with self.assertRaises(T.BadSignature):
                T.verify_signature(changed, None, self.entry(), keys_dir=self.keys)
        self.each_checker(test)
        with self.assertRaises(T.BadSignature):
            T.verify_signature(self.data, None, self.entry(), keys_dir=self.keys)      # not clearsigned

    def test_sqv_reads_clearsigned_files_whole(self):
        # sqv 1.2 and later check a clearsigned file themselves (--cleartext): a stand-in that
        # says so in its --help and records how it was called
        signed = self.tmp / "CHECKSUM.whole"
        signed.write_bytes(gpg(self.home_project, "--clearsign", data=b"ab  test.iso\n").stdout)
        calls = self.tmp / "calls"
        fake = self.tmp / "sqv-new"
        fake.write_text(f"#!/bin/sh\necho \"$@\" >> {calls}\n"
                        'case "$*" in *--help*) echo "--signature-file --cleartext"; exit 0;; esac\n'
                        'case "$*" in *good*) exit 0;; esac\necho "Message has been manipulated" >&2; exit 1\n')
        fake.chmod(0o755)
        with mock.patch.object(PROGRAMS, "find_program", lambda n: str(fake) if n == "sqv" else None):
            good = self.tmp / "good-CHECKSUM"
            good.write_bytes(signed.read_bytes())
            self.assertEqual(T.verify_signature(good, None, self.entry(), keys_dir=self.keys), "ok")
            with self.assertRaises(T.BadSignature):
                T.verify_signature(signed, None, self.entry(), keys_dir=self.keys)
        last = calls.read_text().splitlines()[-1].split()
        self.assertIn("--cleartext", last)
        self.assertEqual(last[-1], str(signed))                      # the file itself, not a part of it

    def test_only_the_signed_text_is_read(self):
        # Lines added before or after the signed block aren't part of what was checked
        signed = gpg(self.home_project, "--clearsign", data=("ab" * 32 + "  test.iso\n").encode()).stdout.decode()
        tampered = ("cd" * 32 + "  other.iso\n" + signed + "ef" * 64 + "  test.iso\n").encode()
        p = mock.Mock(entry=self.entry())
        with mock.patch.object(sys.modules["ostracker.process"], "fetch_small", lambda url: tampered), \
                mock.patch.object(T, "verify_signature", lambda *a, **k: "ok"):
            sums, status, _, _ = T._checked_sums(p, "https://x/CHECKSUM", T.INLINE, {}, self.tmp)
        self.assertEqual(sums, {"test.iso": "sha256:" + "ab" * 32})

    def test_old_format_sqv_refuses_goes_to_gpg(self):
        # A stand-in sqv that refuses every signature for its format, as the real one does
        # openSUSE's version 3 signatures
        fake = self.tmp / "sqv"
        fake.write_text("#!/bin/sh\necho 'Error: Policy rejected packet type' >&2\nexit 1\n")
        fake.chmod(0o755)
        real = PROGRAMS.find_program
        with mock.patch.object(PROGRAMS, "find_program", lambda n: str(fake) if n == "sqv" else real(n)):
            self.assertEqual(self.check(self.data, self.sig), "ok (by gpg: an old signature format sqv refuses)")
            with self.assertRaises(T.BadSignature):
                self.check(self.changed, self.sig)                                   # still checked
        with mock.patch.object(PROGRAMS, "find_program", lambda n: str(fake) if n == "sqv" else None):
            self.assertTrue(self.check(self.data, self.sig).startswith("not checked"))

    def test_no_checker_installed(self):
        with only("nothing"):
            self.assertTrue(self.check(self.data, self.sig).startswith("not checked"))

    def test_no_key_file(self):
        self.assertTrue(T.verify_signature(self.data, self.sig, {"name": "Test"}).startswith("not checked"))


SIGNIFY = shutil.which("signify-openbsd") or shutil.which("signify")


@unittest.skipUnless(SIGNIFY, "signify isn't installed")
class Signify(unittest.TestCase):
    """OpenBSD's signify, with throwaway keys: the checksums inside the signature (signify -e,
    SHA256.sig) or beside it."""
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.keys = self.tmp / "keys"
        self.keys.mkdir()
        for name in ("test-80-base", "test-81-base", "stranger"):
            subprocess.run([SIGNIFY, "-G", "-n", "-p", str(self.keys / f"{name}.pub"), "-s", str(self.tmp / f"{name}.sec")],
                           check=True, capture_output=True)
        self.sums = self.tmp / "SHA256"
        self.sums.write_text(f"SHA256 (cd80.iso) = {'ab' * 32}\n")
        self.entry = {"name": "Test", "keys": {"signify": ["test-80-base.pub", "test-81-base.pub"]}}

    def sign(self, key, embedded=True):
        out = self.tmp / "SHA256.sig"
        subprocess.run([SIGNIFY, "-S", "-s", str(self.tmp / f"{key}.sec"), "-m", str(self.sums), "-x", str(out)]
                       + (["-e"] if embedded else []), check=True, capture_output=True)
        return out

    def test_key_file(self):
        self.assertEqual(len(T.signify_key((self.keys / "test-80-base.pub").read_text())), 16)
        with self.assertRaises(T.KeyFileError):
            T.signify_key("untrusted comment: x\nnot base64!\n")

    def test_embedded(self):
        sig = self.sign("test-80-base")
        self.assertTrue(sig.read_text().startswith("untrusted comment: verify with test-80-base.pub"))
        self.assertEqual(T.verify_signature(sig, None, self.entry, keys_dir=self.keys), "ok")
        self.assertEqual(T.parse_checksums(sig.read_text()), {"cd80.iso": "sha256:" + "ab" * 32})
        changed = self.tmp / "changed.sig"
        changed.write_text(sig.read_text().replace("cd80.iso", "evil.iso"))
        with self.assertRaises(T.BadSignature):
            T.verify_signature(changed, None, self.entry, keys_dir=self.keys)

    def test_checksums_read_from_the_signed_file(self):
        # How an update reads OpenBSD's SHA256.sig: checked, then the checksums after its two
        # signature lines (process._checked_sums, as for a clearsigned file)
        data = self.sign("test-80-base").read_bytes()
        p = mock.Mock(entry=self.entry)
        real = T.verify_signature
        with mock.patch.object(sys.modules["ostracker.process"], "fetch_small", lambda url: data), \
                mock.patch.object(T, "verify_signature", lambda path, sig, entry: real(path, sig, entry, keys_dir=self.keys)):
            sums, status, _, _ = T._checked_sums(p, "https://x/SHA256.sig", T.INLINE, {}, self.tmp)
        self.assertEqual((sums, status), ({"cd80.iso": "sha256:" + "ab" * 32}, "ok"))

    def test_detached(self):
        sig = self.sign("test-81-base", embedded=False)
        self.assertEqual(T.verify_signature(self.sums, sig, self.entry, keys_dir=self.keys), "ok")

    def test_key_the_list_does_not_pin(self):
        sig = self.sign("stranger")
        with self.assertRaisesRegex(T.BadSignature, "doesn't have"):
            T.verify_signature(sig, None, self.entry, keys_dir=self.keys)
        # Claiming a pinned key's name doesn't help
        forged = self.tmp / "forged.sig"
        forged.write_text(sig.read_text().replace("stranger.pub", "test-80-base.pub"))
        with self.assertRaises(T.BadSignature):
            T.verify_signature(forged, None, self.entry, keys_dir=self.keys)

    def test_no_signify(self):
        with mock.patch.object(PROGRAMS, "find_program", lambda n: None):
            self.assertTrue(T.verify_signature(self.sign("test-80-base"), None, self.entry,
                                               keys_dir=self.keys).startswith("not checked"))


OPENSSL = shutil.which("openssl")


@unittest.skipUnless(OPENSSL, "openssl isn't installed")
class OpenSSL(unittest.TestCase):
    """OPNsense's way: an RSA key per release, a base64 signature over the checksum file."""
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.keys = self.tmp / "keys"
        self.keys.mkdir()
        for name in ("old", "new", "stranger"):
            sec = self.tmp / f"{name}.sec"
            subprocess.run([OPENSSL, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(sec)],
                           check=True, capture_output=True)
            subprocess.run([OPENSSL, "pkey", "-in", str(sec), "-pubout", "-out", str(self.keys / f"{name}.pub")],
                           check=True, capture_output=True)
        self.sums = self.tmp / "OPNsense-26.7-checksums-amd64.sha256"
        self.sums.write_text(f"SHA256 (OPNsense-26.7-vga-amd64.img.bz2) = {'ab' * 32}\n")
        self.entry = {"name": "Test", "keys": {"openssl": ["new.pub", "old.pub"]}}

    def sign(self, key, data=None, armor=True):
        raw = subprocess.run([OPENSSL, "dgst", "-sha256", "-sign", str(self.tmp / f"{key}.sec"), str(data or self.sums)],
                             check=True, capture_output=True).stdout
        sig = self.tmp / "sums.sig"
        import base64
        sig.write_bytes(base64.encodebytes(raw) if armor else raw)
        return sig

    def test_key_file(self):
        der = subprocess.run([OPENSSL, "pkey", "-pubin", "-in", str(self.keys / "new.pub"), "-outform", "DER"],
                             check=True, capture_output=True).stdout
        import hashlib
        self.assertEqual(T.openssl_key((self.keys / "new.pub").read_text()), hashlib.sha256(der).hexdigest())
        with self.assertRaises(T.KeyFileError):
            T.openssl_key("-----BEGIN PGP PUBLIC KEY BLOCK-----\nxyz\n")

    def test_good_with_any_pinned_key(self):
        for key in ("new", "old"):
            self.assertEqual(T.verify_signature(self.sums, self.sign(key), self.entry, keys_dir=self.keys), "ok")
        self.assertEqual(T.verify_signature(self.sums, self.sign("new", armor=False), self.entry, keys_dir=self.keys), "ok")

    def test_bad(self):
        with self.assertRaises(T.BadSignature):
            T.verify_signature(self.sums, self.sign("stranger"), self.entry, keys_dir=self.keys)
        sig = self.sign("new")
        self.sums.write_text(self.sums.read_text().replace("vga", "evil"))
        with self.assertRaises(T.BadSignature):
            T.verify_signature(self.sums, sig, self.entry, keys_dir=self.keys)

    def test_cosign_ecdsa_over_the_image(self):
        # Bazzite's way: cosign sign-blob, an ECDSA P-256 signature over the image itself, base64
        sec, pub = self.tmp / "cosign.sec", self.keys / "cosign.pub"
        subprocess.run([OPENSSL, "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256", "-out", str(sec)],
                       check=True, capture_output=True)
        subprocess.run([OPENSSL, "pkey", "-in", str(sec), "-pubout", "-out", str(pub)], check=True, capture_output=True)
        image = self.tmp / "bazzite-stable-live-amd64.iso"
        image.write_bytes(b"iso" * 1000)
        entry = {"name": "Bazzite", "keys": {"openssl": ["cosign.pub"]}}
        sig = self.sign("cosign", image)
        self.assertEqual(T.verify_signature(image, sig, entry, keys_dir=self.keys), "ok")
        image.write_bytes(b"evil" * 1000)
        with self.assertRaises(T.BadSignature):
            T.verify_signature(image, sig, entry, keys_dir=self.keys)

    def test_no_openssl(self):
        with mock.patch.object(PROGRAMS, "find_program", lambda n: None):
            self.assertTrue(T.verify_signature(self.sums, self.sign("new"), self.entry,
                                               keys_dir=self.keys).startswith("not checked"))


@unittest.skipUnless(os.environ.get("OSTRACKER_ONLINE"), "goes online: set OSTRACKER_ONLINE=1")
class DebianOnline(unittest.TestCase):
    """Debian's real SHA256SUMS and its signature, checked with the key file in the list."""
    URL = "https://cdimage.debian.org/debian-cd/current/amd64/iso-cd/"

    def test_real_signature(self):
        entries, _ = T.load()
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("SHA256SUMS", "SHA256SUMS.sign"):
                with urllib.request.urlopen(self.URL + name, timeout=30) as r:
                    (Path(tmp) / name).write_bytes(r.read())
            checkers = [n for n in ("sqv", "gpg") if shutil.which(n)]
            if not checkers:
                self.skipTest("neither sqv nor gpg is installed")
            for name in checkers:
                with self.subTest(checker=name), only(name):
                    self.assertEqual(T.verify_signature(Path(tmp) / "SHA256SUMS", Path(tmp) / "SHA256SUMS.sign",
                                                        entries["debian"]), "ok")


if __name__ == "__main__":
    unittest.main()
