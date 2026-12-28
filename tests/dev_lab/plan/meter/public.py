import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from replicates import combine
from summary import read_rows


def entries():
    return [
        dict(kind="route", seed=7, arm=arm, passed=True, actions=[],
             wall_ms=5, model_ms=4, tool_ms=1, input=14, output=5,
             turns=[dict(input=4, output=2, reused=0, prefilled=4),
                    dict(input=10, output=3, reused=5, prefilled=5)])
        for arm in ("manual", "auto")
    ]


class Accounting(unittest.TestCase):
    def write(self, rows, name="run"):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / name
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return path

    def test_reuse_beyond_previous_turn(self):
        rows = entries()
        rows[1]["turns"][1].update(reused=7, prefilled=3)
        with self.assertRaises(AssertionError):
            read_rows(self.write(rows))

    def test_do_not_pool_legacy_with_measured(self):
        rows = entries()
        measured = self.write(rows)
        for row in rows:
            for turn in row["turns"]:
                del turn["prefilled"], turn["reused"]
        legacy = self.write(rows, "old")
        self.assertEqual([r["cached"] for r in read_rows(legacy)], [0, 0])
        with self.assertRaises(AssertionError):
            combine([measured, legacy])

    def test_nonfinite_time_is_invalid(self):
        rows = entries()
        rows[0]["tool_ms"] = float("nan")
        with self.assertRaises(AssertionError):
            read_rows(self.write(rows))


if __name__ == "__main__":
    unittest.main()
