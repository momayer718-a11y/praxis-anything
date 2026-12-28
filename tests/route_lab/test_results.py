"""Negative checks using a copy of the published aggregate, with no model."""

from copy import deepcopy
import json
import unittest

from check_results import DEFAULT, check, per_pass


class PublishedResults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = json.loads(DEFAULT.read_text(encoding="utf-8"))

    def test_all_attempts(self):
        self.assertEqual(check(self.original), 7792)

    def test_costs_charge_failures_and_distinguish_bare_answers(self):
        study = self.original["studies"]["window"]
        arm = study["models"]["qwen25_15b"]["arms"]["auto"]
        self.assertEqual(per_pass(arm, "passed")[:3], (45, 1097.33, 1097.33))
        self.assertEqual(per_pass(arm, "strict")[:3], (18, 2743.33, 2743.33))
        empty = {"orders": [{"strict": 0}]}
        self.assertEqual(per_pass(empty, "strict"), (0, None, None, None))

    def test_incomplete_study(self):
        data = deepcopy(self.original)
        del data["studies"]["fair"]
        data["episode_count"] -= 640
        with self.assertRaises(AssertionError):
            check(data)

    def test_inconsistent_counts(self):
        for field, value in (
            ("passed", 81), ("proof", 0), ("fresh", 0), ("output", 0),
            ("turns", 80), ("cached", -1), ("wall_s", 1),
            ("initial_planner_focus", 81), ("cli_calls", 0),
        ):
            data = deepcopy(self.original)
            model = data["studies"]["fair"]["models"]["qwen3_4b"]
            model["arms"]["manual"]["orders"][0][field] = value
            with self.subTest(field=field), self.assertRaises(AssertionError):
                check(data)

    def test_inconsistent_pairs(self):
        for patch in (
            dict(both_passed_attempts=101, gained_attempts=47, lost_attempts=7),
            dict(faster_attempts=0),
            dict(logical_saved_pct=0),
            dict(fresh_saved_pct=0),
            dict(elapsed_saved_pct=0),
        ):
            data = deepcopy(self.original)
            model = data["studies"]["fair"]["models"]["qwen3_4b"]
            model["auto_vs"]["manual"].update(patch)
            with self.subTest(patch=patch), self.assertRaises(AssertionError):
                check(data)

    def test_distinct_inputs_preserve_weight(self):
        data = deepcopy(self.original)
        model = data["studies"]["window"]["models"]["qwen3_4b"]
        sensitivity = model["auto_vs"]["static"]["input_weight_sensitivity"]
        sensitivity["equal_input_weight"]["completion_pp"] = -100
        with self.assertRaises(AssertionError):
            check(data)


if __name__ == "__main__":
    unittest.main()
