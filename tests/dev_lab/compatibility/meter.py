"""Historical row summaries and numeric boundaries of mandatory measurements."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from summary import read_rows


class LegacyTotals(unittest.TestCase):
    def test_same_value_at_the_row_level(self):
        row = dict(
            kind="q", seed=1, arm="auto", passed=False, actions=[],
            wall_ms=1, model_ms=0, tool_ms=0,
            input=5, output=2, turns=[dict(input=5, output=2)],
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "rows"
            for field in ("input", "output"):
                with self.subTest(field=field):
                    changed = dict(row, **{field: float(row[field])})
                    path.write_text(json.dumps(changed))
                    result, = read_rows(path)
                    self.assertEqual(result["tokens"], 7)
                    self.assertEqual(result["cached"], 0)
                    self.assertEqual(result["fresh"], 7)

    def test_required_measurement_error_type(self):
        row = dict(
            kind="q", seed=1, arm="auto", passed=False, actions=[],
            wall_ms=3, model_ms=1, tool_ms=0, input=2, output=1,
            turns=[dict(input=2, output=1)],
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "log"
            for name in ("passed", "input", "output", "turns"):
                malformed = row.copy()
                del malformed[name]
                with self.subTest(missing=name):
                    path.write_text(json.dumps(malformed))
                    with self.assertRaises(AssertionError):
                        read_rows(path)
            for name in ("input", "output"):
                turn = row["turns"][0].copy()
                del turn[name]
                with self.subTest(turn=name):
                    path.write_text(json.dumps(dict(row, turns=[turn])))
                    with self.assertRaises(AssertionError):
                        read_rows(path)

    def test_false_proof_cannot_be_a_pass(self):
        row = dict(
            kind="q", seed=1, arm="auto", passed=True, proof=False, actions=[],
            wall_ms=3, model_ms=1, tool_ms=0, input=2, output=1,
            turns=[dict(input=2, output=1)],
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "log"
            path.write_text(json.dumps(row))
            with self.assertRaises(AssertionError):
                read_rows(path)

    def test_positive_proof_still_needs_a_verdict(self):
        row = dict(
            kind="q", seed=1, arm="auto", passed=True, proof=True, actions=[],
            wall_ms=3, model_ms=1, tool_ms=0, input=2, output=1,
            turns=[dict(input=2, output=1)],
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "log"
            path.write_text(json.dumps(row))
            with self.assertRaises(AssertionError):
                read_rows(path)

    def test_integer_clock_is_finite_even_above_float_range(self):
        large = 10**309
        row = dict(
            kind="q", seed=1, arm="auto", passed=False, actions=[],
            wall_ms=large, model_ms=large, tool_ms=0, input=2, output=1,
            turns=[dict(input=2, output=1)],
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "log"
            path.write_text(json.dumps(row))
            result, = read_rows(path)
            self.assertEqual(result["model_ms"], large)


if __name__ == "__main__":
    unittest.main()
