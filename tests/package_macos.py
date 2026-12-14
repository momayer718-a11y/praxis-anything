"""Unit-check the macOS packager's local source and destination boundaries."""

import importlib.util
import tempfile
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/package-macos.py"
SPEC = importlib.util.spec_from_file_location("packager", SCRIPT)
packager = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(packager)


class Packaging(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory(prefix="praxis verify "))
        self.root = Path(directory).resolve()
        self.binary = self.root / "target" / "praxis-next"
        self.binary.parent.mkdir()
        self.inputs = sorted(packager.SOURCES)
        for name in self.inputs:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name, encoding="utf-8")

    def dep_info(self, sources, binary=None):
        def escape(path):
            return str(path).replace(" ", r"\ ")

        inputs = " ".join(escape(self.root / name) for name in sources)
        self.binary.with_suffix(".d").write_text(
            f"{escape(binary or self.binary)}: {inputs}\n", encoding="utf-8")

    def test_exact_inputs_with_spaces(self):
        self.dep_info(self.inputs)
        self.assertEqual(packager.source_inventory(self.root, self.binary), {
            name: packager.sha256(self.root / name) for name in self.inputs
        })

    def test_wrong_binary_and_missing_input(self):
        self.dep_info(self.inputs, self.root / "other")
        with self.assertRaisesRegex(ValueError, "dep-info rule"):
            packager.source_inventory(self.root, self.binary)
        self.dep_info(self.inputs[:-1])
        with self.assertRaisesRegex(ValueError, "local inputs changed"):
            packager.source_inventory(self.root, self.binary)

    def test_unapproved_file_and_alias(self):
        extra = self.root / "other.rs"
        extra.write_text("unexpected", encoding="utf-8")
        self.dep_info(self.inputs + [extra])
        with self.assertRaisesRegex(ValueError, "local inputs changed"):
            packager.source_inventory(self.root, self.binary)
        alias = self.root / "alias.rs"
        alias.symlink_to(extra)
        self.dep_info(self.inputs + [alias])
        with self.assertRaisesRegex(ValueError, "canonical regular input"):
            packager.source_inventory(self.root, self.binary)

    def test_never_overwrites_existing_file_or_dangling_symlink(self):
        output = self.root / "out.tar.gz"
        output.write_bytes(b"unchanged")
        with self.assertRaises(FileExistsError):
            packager.package(output, "arm64")
        self.assertEqual(output.read_bytes(), b"unchanged")
        link = self.root / "link.tar.gz"
        link.symlink_to(self.root / "not-created")
        with self.assertRaises(FileExistsError):
            packager.package(link, "arm64")
        self.assertTrue(link.is_symlink())


if __name__ == "__main__":
    unittest.main()
