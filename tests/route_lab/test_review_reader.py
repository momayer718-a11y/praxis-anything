"""The patch reader accepts only exact, ordered source hunks."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from review_reader import ReviewReader, command, diff_ranges

BINARY = (
    Path(sys.argv.pop()).resolve(strict=True)
    if __name__ == "__main__" and len(sys.argv) > 1
    else None
)


class TestPatches(unittest.TestCase):
    def test_same_line_edit(self):
        root = "diff --git a/before b/after\nindex ab..cd 100644\n--- a/before\n+++ b/after\n"
        text = root + "@@ -2 +2 @@\n-old\n+new\n"
        files = {"before": "lead\nold\ntail\n", "after": "lead\nnew\ntail\n"}
        self.assertEqual(diff_ranges(text, files), {"before": [(2, 2)], "after": [(2, 2)]})
        for corrupt in (
            text[:-1],
            text.replace("new", "wrong"),
            text.replace("-2", "-3"),
            text + "@@ -2 +2 @@\n-old\n+new\n",
            text.replace("+2", "+2,2"),
        ):
            with self.assertRaises(ValueError):
                diff_ranges(corrupt, files)
        for change in ({"before": "new\nold\ntail\n"}, {"after": "lead\nnew\ndifferent\n"}):
            with self.assertRaises(ValueError):
                diff_ranges(text, dict(files, **change))

    def test_no_model_filename_or_command(self):
        r = ReviewReader(None, None, "", {})
        for q in (
            {"view": "changes", "path": "input"},
            {"view": ["before"]},
            {"view": "open"},
            {},
        ):
            self.assertFalse(r.tool("read_versions", q)[0])
        self.assertFalse(r.tool("read_versions", {"view": "both"})[0])

    @unittest.skipUnless(BINARY, "pass the compiled Praxis binary for native checks")
    def test_native(self):
        common = "".join(f"行{i}\n" for i in range(91))
        for a, b in (
            ("one\n", "two\n"),
            ("", "first\n"),
            ("last\n", ""),
            ("no newline", "no newline\n"),
            ("   before\r\n", "after\r\n"),
            ("first\n" + common + "last\n", "二\n三\n" + common + "终\n"),
            ("-\n", " \n"),
        ):
            with TemporaryDirectory() as tmp:
                files = {"before": a, "after": b}
                root = Path(tmp).resolve()
                for name, data in files.items():
                    (root / name).write_bytes(data.encode())
                parsed = diff_ranges(command(BINARY, root, "changes"), files)
                self.assertEqual(set(parsed), set(files))
                reader = ReviewReader(BINARY, root, "Compare changes", files)
                reader.begin("model")
                for view in ("changes", "both", "after", "before"):
                    self.assertTrue(reader.tool("read_versions", {"view": view})[0])
                self.assertFalse(reader.tool("read_versions", {"view": "after"})[0])


if __name__ == "__main__":
    unittest.main()
