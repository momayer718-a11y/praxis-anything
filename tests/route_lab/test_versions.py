"""Check full-context version views without a Git checkout or model."""

import json
import random
import unittest

import source_view
from source_view import route_versions as pair


class Versions(unittest.TestCase):
    def test_full_diff(self):
        for eol in ("\n", "\r\n"):
            with self.subTest(eol=eol):
                header = ("line" + eol) * 220
                tail = eol.join(("@@ first @@", "+++ after", "--- before", " \u2028\f", "")) * 20
                before = header + "old" + eol + tail
                after = header + "new" + eol + tail
                view, text = pair.prepare(before, after)
                self.assertEqual(view, "joined")
                self.assertIn("-old" + eol + "+new" + eol, text)
                self.assertIn(" @@ first @@", text)
                self.assertIn(" +++ after", text)
                self.assertIn(" --- before", text)
                self.assertLessEqual(len(text.encode()), len((before + after).encode()) * 0.9)

    def test_separator_is_source_data(self):
        sep = pair.SEPARATOR
        seen = set()
        for a, b in (
            ("x", "y" + sep + "z"),
            ("x" + sep + "y", "z"),
            ("--- after ---", "z"),
            ("x", "--- after ---\nz"),
        ):
            form, view = pair.prepare(a, b)
            self.assertEqual(form, "both")
            self.assertEqual(json.loads(view), {"before": a, "after": b})
            seen.add(view)
        self.assertEqual(len(seen), 4)

    def test_decline(self):
        for before, after in (
            ("one\n", "two\n"),
            ("", "text\n"),
            ("same\n", "same\n"),
            ("x\n" * 201 + "no newline", "x\n" * 201),
            ("\n" * 4097, "\n" * 4096),
            ("a\n" * 600, "b\n" * 600),
        ):
            mode, text = pair.prepare(before, after)
            self.assertEqual(mode, "both")
            self.assertEqual(text, "--- before ---\n" + before + pair.SEPARATOR + after)
        for bad in (1, b"abc", {}, "\0bad", "\ud800", "中" * 90000):
            with self.assertRaises(ValueError):
                pair.prepare("a\n", bad)

    def test_reconstruct(self):
        rng = random.Random(139)
        for _ in range(35):
            lines = [f"original {i} = {rng.randrange(1024)}\n" for i in range(130)]
            edited = lines.copy()
            for _ in range(6):
                pos = rng.randrange(len(edited))
                edited[pos : pos + rng.randrange(3)] = [rng.choice(["-\n", "+\n", "✩\n", "@@ \n"])]
            mode, text = pair.prepare("".join(lines), "".join(edited))
            self.assertEqual(mode, "joined")
            raw = source_view.physical_lines(text[len(pair.LEGEND) :], keepends=True)
            self.assertTrue(pair._round_trip(raw, lines, edited))
            self.assertFalse(pair._round_trip(raw[:-1], lines, edited))
            self.assertFalse(pair._round_trip(raw + ["bad\n"], lines, edited))


if __name__ == "__main__":
    unittest.main()
