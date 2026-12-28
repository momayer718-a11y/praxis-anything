"""Measurement validation at the run and replicate boundaries."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from replicates import combine
from summary import read_rows


def run(mode="tracked"):
    rows = []
    for arm in ("manual", "auto"):
        turns = []
        # The third turn can reuse exactly five tokens, even though the
        # first turn was much larger and the second input alone was four.
        for prompt, generated, reused in ((12, 4, 0), (4, 1, 3), (7, 2, 5)):
            turn = dict(input=prompt, output=generated)
            if mode != "legacy":
                if mode == "zero":
                    reused = 0
                turn.update(reused=reused, prefilled=prompt - reused)
            turns.append(turn)
        passed = arm == "auto"
        rows.append(dict(kind="probe", seed=5, arm=arm, actions=[], passed=passed,
                         correct=True, proof=passed, strict_passed=False,
                         wall_ms=0.25, model_ms=0, tool_ms=0.0, turns=turns,
                         input=23, output=7, sha256="same"))
    return rows


class Accounting(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)

    def log(self, rows, name="rows"):
        path = self.base / name
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf8")
        return path

    def reject(self, rows):
        with self.assertRaises(AssertionError):
            read_rows(self.log(rows))

    def test_valid_bounds_and_failed_attempts_are_counted(self):
        for mode, cached in (("tracked", 8), ("zero", 0), ("legacy", 0)):
            with self.subTest(mode=mode):
                first = self.log(run(mode))
                second = self.log(reversed(run(mode)), "again")
                rows = read_rows(first)
                self.assertEqual([r["passed"] for r in rows], [False, True])
                for row in rows:
                    self.assertEqual((row["tokens"], row["cached"], row["fresh"]),
                                     (30, cached, 30 - cached))
                result = combine([first, second])
                manual = result["arms"]["manual"]
                self.assertEqual((manual["n"], manual["passed"]), (2, 0))
                self.assertEqual((manual["tokens"], manual["cached"], manual["fresh"]),
                                 (60, 2 * cached, 60 - 2 * cached))

    def test_zero_is_still_measured_across_replicates(self):
        zero = self.log(run("zero"))
        legacy = self.log(run("legacy"), "old")
        measured = self.log(run(), "positive")
        self.assertEqual(combine([zero, measured])["arms"]["auto"]["cached"], 8)
        for files in ([], [legacy, zero], [zero, legacy], [measured, zero, legacy]):
            with self.subTest(files=files), self.assertRaises(AssertionError):
                combine(files)

    def test_uniform_presence_within_a_file(self):
        for tracked_first in (True, False):
            for level in ("row", "turn"):
                with self.subTest(tracked_first=tracked_first, level=level):
                    rows, other = run("zero"), run("legacy")
                    if not tracked_first:
                        rows, other = other, rows
                    if level == "row":
                        rows[1] = other[1]
                    else:
                        rows[1]["turns"][1] = other[1]["turns"][1]
                    self.reject(rows)
        for field in ("reused", "prefilled"):
            with self.subTest(missing_everywhere=field):
                rows = run("zero")
                for row in rows:
                    for turn in row["turns"]:
                        del turn[field]
                self.reject(rows)

    def test_counts_and_immediately_previous_turn(self):
        for index, reused, prefilled in (
            (0, 1, 11), (1, -1, 5), (1, 4, 0), (1, 5, -1),
            (2, 6, 1), (2, 4, 2), (1, 3.0, 1), (1, 3, 1.0),
            (1, False, 4), (1, True, 3), (1, 3, True),
        ):
            with self.subTest(index=index, reused=reused, prefilled=prefilled):
                rows = run()
                rows[1]["turns"][index].update(reused=reused, prefilled=prefilled)
                self.reject(rows)

    def test_legacy_turns_still_require_positive_integers(self):
        for field in ("input", "output"):
            for value in (True, 2.0, 0, -1):
                with self.subTest(field=field, value=value):
                    rows = run("legacy")
                    row = rows[1]
                    row["turns"][1][field] = value
                    row[field] = sum(t[field] for t in row["turns"])
                    self.reject(rows)

    def test_boolean_flags_are_not_integer_flags(self):
        for field, value in (("passed", 1), ("correct", 1), ("proof", 1),
                             ("strict_passed", 0), ("strict_passed", None)):
            with self.subTest(field=field, value=value):
                rows = run()
                rows[1][field] = value
                self.reject(rows)
        rows = run()
        del rows[0]["proof"]
        rows[0]["correct"] = 0
        self.reject(rows)

    def test_durations_are_numbers(self):
        for field in ("wall_ms", "model_ms", "tool_ms"):
            for value in (True, -0.001, float("inf"), float("-inf"), float("nan"), "1", None):
                with self.subTest(field=field, value=value):
                    rows = run()
                    rows[0][field] = value
                    self.reject(rows)
        rows = run()
        rows[0]["wall_ms"] = 0
        self.reject(rows)

    def test_existing_consistency_checks(self):
        for change in (dict(input=24), dict(output=8), dict(strict_passed=True),
                       dict(correct=True, proof=True), dict(sha256="different")):
            with self.subTest(change=change):
                rows = run()
                rows[0].update(change)
                self.reject(rows)


if __name__ == "__main__":
    unittest.main()
