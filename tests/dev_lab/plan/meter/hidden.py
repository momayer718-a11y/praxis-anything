import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from replicates import combine
from summary import read_rows


def sample(mode="tracked"):
    rows = []
    for arm in ("auto", "manual"):
        passed = arm == "auto"
        turns = []
        for prompt, generated, reused in ((4, 3, 0), (10, 7, 7), (22, 2, 17)):
            t = dict(input=prompt, output=generated)
            if mode != "legacy":
                cached = 0 if mode == "cold" else reused
                t.update(prefilled=prompt - cached, reused=cached)
            turns.append(t)
        rows.append(dict(
            seed=22, kind="lookup", arm=arm, passed=passed, proof=True,
            correct=passed, strict_passed=False, actions=[], input=36, output=12,
            turns=turns, model_ms=0, tool_ms=0.0, wall_ms=12.75,
        ))
    return rows


class MeasurementContract(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, rows, name="batch"):
        path = self.root / name
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        return path

    def reject(self, rows):
        with self.assertRaises(AssertionError):
            read_rows(self.write(rows))

    def test_valid_modes_and_exact_reuse_ceiling(self):
        for mode, cache in (("tracked", 24), ("cold", 0), ("legacy", 0)):
            with self.subTest(mode=mode):
                p = self.write(sample(mode))
                q = self.write(sample(mode)[::-1], "other")
                read = read_rows(p)
                self.assertEqual([(r["tokens"], r["cached"], r["fresh"]) for r in read],
                                 [(48, cache, 48 - cache)] * 2)
                result = combine([p, q])
                self.assertEqual(result["repetitions"], 2)
                self.assertEqual(result["arms"]["manual"]["passed"], 0)
                self.assertEqual(result["arms"]["manual"]["tokens"], 96)
                self.assertEqual(result["arms"]["auto"]["fresh"], 2 * (48 - cache))

    def test_zero_measured_is_still_measured(self):
        cold = self.write(sample("cold"))
        legacy = self.write(sample("legacy"), "legacy")
        for files in ([legacy, cold], [cold, legacy]):
            with self.subTest(files=files), self.assertRaises(AssertionError):
                combine(files)

    def test_empty_runs(self):
        try:
            combine([])
        except Exception as error:
            self.assertIsInstance(error, AssertionError)
        else:
            self.fail("empty report was accepted")

    def test_measurements_must_be_consistent_within_a_file(self):
        for keys in (("reused",), ("prefilled",), ("reused", "prefilled")):
            for row, pos in ((0, 0), (0, 2), (1, 1)):
                with self.subTest(keys=keys, row=row, turn=pos):
                    rows = sample("cold")
                    for key in keys:
                        del rows[row]["turns"][pos][key]
                    self.reject(rows)
        rows = sample("cold")
        rows[1] = sample("legacy")[1]
        self.reject(rows)

    def test_every_row_starts_cold_and_only_the_previous_turn_counts(self):
        for pos, reused in ((0, 1), (1, 8), (2, 18), (2, -1), (1, 0.5), (1, True),
                            (2, 1.0), (1, 10)):
            with self.subTest(turn=pos, reused=reused):
                rows = sample()
                turn = rows[1]["turns"][pos]
                turn.update(reused=reused, prefilled=turn["input"] - reused)
                self.reject(rows)
        for prefilled in (False, True, 3.0, 0):
            with self.subTest(prefilled=prefilled):
                rows = sample()
                turn = rows[0]["turns"][1]
                turn.update(input=5, reused=5 - prefilled, prefilled=prefilled)
                rows[0]["input"] = 31
                rows[0]["turns"][2].update(reused=12, prefilled=10)
                self.reject(rows)

    def test_turn_counts_are_strict_integers_even_in_legacy_data(self):
        for field in ("input", "output"):
            for value in (True, 1.0, 1.5, 0, -2):
                with self.subTest(field=field, value=value):
                    rows = sample("legacy")
                    turns = rows[1]["turns"]
                    turns[2][field] = value
                    rows[1][field] = sum(t[field] for t in turns)
                    self.reject(rows)

    def test_flags_and_durations(self):
        for field in ("passed", "correct", "proof", "strict_passed"):
            with self.subTest(field=field):
                rows = sample()
                rows[0][field] = int(rows[0][field])
                self.reject(rows)
        for field in ("wall_ms", "model_ms", "tool_ms"):
            for value in (True, -0.5, float("inf"), float("nan")):
                with self.subTest(field=field, value=value):
                    rows = sample()
                    rows[1][field] = value
                    self.reject(rows)
        rows = sample()
        rows[0]["wall_ms"] = 0
        self.reject(rows)

    def test_original_sum_and_verdict_checks_remain(self):
        for field, value in (("input", 35), ("output", 11), ("correct", False)):
            with self.subTest(field=field):
                rows = sample()
                rows[0][field] = value
                self.reject(rows)
        rows = sample()
        rows[1]["strict_passed"] = True
        self.reject(rows)


if __name__ == "__main__":
    unittest.main()
