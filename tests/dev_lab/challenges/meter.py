"""Compatibility of partial failed records and consistent timing errors."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from summary import read_rows


def failed():
    return dict(
        kind="q",
        seed=1,
        arm="auto",
        passed=False,
        actions=[],
        input=1,
        output=1,
        turns=[dict(input=1, output=1)],
        wall_ms=1,
        model_ms=0,
        tool_ms=0,
    )


class FailureRecords(unittest.TestCase):
    def read(self, row):
        with TemporaryDirectory() as tmp:
            f = Path(tmp) / "r"
            f.write_text(json.dumps(row) + "\n")
            return read_rows(f)

    def test_proof_false_short_circuits_optional_correct(self):
        rows = self.read(dict(failed(), proof=False))
        self.assertIs(rows[0]["passed"], False)
        self.assertEqual(rows[0]["fresh"], 2)

    def test_boolean_row_counts_are_not_numbers(self):
        for field in ("input", "output"):
            with self.subTest(field=field), self.assertRaises(AssertionError):
                self.read(dict(failed(), **{field: True}))

    def test_missing_timing_must_fail_by_assertion(self):
        for key in ("model_ms", "tool_ms", "wall_ms"):
            row = failed()
            del row[key]
            with self.subTest(key=key), self.assertRaises(AssertionError):
                self.read(row)


if __name__ == "__main__":
    unittest.main()
