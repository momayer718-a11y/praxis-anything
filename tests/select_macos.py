"""Test archive parsing and private selector invariants without a build."""

import importlib.util
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/select-macos.py"
SPEC = importlib.util.spec_from_file_location("selector", SCRIPT)
selector = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(selector)


class Selection(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.archive = self.root / "sample.tar.gz"
        self.binary = b"test binary"
        self.receipt = {"schema_version": 1, "package": "praxis-agent",
                        "rust_target": "aarch64-apple-darwin",
                        "binary": {"name": "praxis-next", "bytes": len(self.binary),
                                   "sha256": selector.digest(self.binary)}}

    def make_archive(self, *, extra=None, receipt=None, target_type=tarfile.REGTYPE):
        with tarfile.open(self.archive, "w:gz") as tar:
            directory = tarfile.TarInfo("praxis-agent")
            directory.type = tarfile.DIRTYPE
            tar.addfile(directory)
            for name, kind, data in [
                ("praxis-agent/praxis-next", target_type, self.binary),
                ("praxis-agent/BUILD-RECEIPT.json", tarfile.REGTYPE,
                 json.dumps(self.receipt).encode() if receipt is None else receipt),
                *([extra] if extra else []),
            ]:
                member = tarfile.TarInfo(name)
                member.type = kind
                member.size = len(data)
                if kind == tarfile.SYMTYPE:
                    member.linkname = "../outside"
                tar.addfile(member, io.BytesIO(data))
        return selector.digest(self.archive.read_bytes())

    def test_valid_archive_and_digest_mismatch(self):
        sha = self.make_archive()
        self.assertEqual(selector.read_package(self.archive, sha, "arm64"),
                         (selector.digest(self.binary), self.binary))
        with self.assertRaisesRegex(ValueError, "archive SHA-256 mismatch"):
            selector.read_package(self.archive, "0" * 64, "arm64")

    def test_archive_member_boundaries(self):
        for name in ("../outside", "praxis-agent/praxis-next"):
            with self.subTest(name=name):
                sha = self.make_archive(extra=(name, tarfile.REGTYPE, b"extra"))
                with self.assertRaisesRegex(ValueError, "unexpected archive member"):
                    selector.read_package(self.archive, sha, "arm64")
        sha = self.make_archive(target_type=tarfile.SYMTYPE)
        with self.assertRaisesRegex(ValueError, "unexpected archive member"):
            selector.read_package(self.archive, sha, "arm64")

    def test_receipt_boundaries(self):
        sha = self.make_archive(receipt=b'{"package":"a","package":"b"}')
        with self.assertRaisesRegex(ValueError, "duplicate receipt key"):
            selector.read_package(self.archive, sha, "arm64")
        self.receipt["binary"]["sha256"] = "0" * 64
        sha = self.make_archive()
        with self.assertRaisesRegex(ValueError, "binary receipt mismatch"):
            selector.read_package(self.archive, sha, "arm64")
        with self.assertRaisesRegex(ValueError, "unsupported Praxis receipt"):
            selector.read_package(self.archive, sha, "x86_64")

    def test_unmanaged_existing_selector(self):
        unmanaged = self.root / selector.SELECTOR
        unmanaged.write_bytes(self.binary)
        with self.assertRaisesRegex(ValueError, "not a symlink"):
            selector.change(self.root, "arm64", "clear")
        self.assertEqual(unmanaged.read_bytes(), self.binary)

    def test_prefix_permissions_alias_and_stale_expectation(self):
        with self.assertRaisesRegex(ValueError, "selector changed"):
            selector.change(self.root, "arm64", "clear", expected="0" * 64)
        private = self.root / "private"
        private.mkdir(0o700)
        alias = self.root / "alias"
        alias.symlink_to(private, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "canonical absolute"):
            selector.change(alias, "arm64", "status")
        private.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "mode-0700"):
            selector.change(private, "arm64", "status")

    def test_nonregular_inputs_are_rejected(self):
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        with self.assertRaisesRegex(ValueError, "expected regular file"):
            selector.bounded_file(fifo, 32)
        link = self.root / "link"
        link.symlink_to(fifo)
        with self.assertRaises(OSError):
            selector.bounded_file(link, 32)


if __name__ == "__main__":
    unittest.main()
