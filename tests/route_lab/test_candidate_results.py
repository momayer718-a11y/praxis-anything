"""Exercise the public four-arm data check without model or raw transcript."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

from candidate_summary import check
from check_results import overview


class PublishedCandidates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = Path(__file__).resolve().parents[2] / "docs/candidate-routing.json"
        cls.source = json.loads(p.read_text(encoding="utf-8"))

    def test_attempts_and_questions(self):
        self.assertEqual(check(self.source), 1024)
        for key in ("episode_count", "questions", "orders"):
            doc = deepcopy(self.source)
            doc[key] += 1
            with self.subTest(key=key), self.assertRaises(AssertionError):
                check(doc)

    def test_cross_study_summary(self):
        root = Path(__file__).resolve().parents[2] / "docs"
        main, misses = [json.loads((root / p).read_text(encoding="utf-8"))
                        for p in ("standalone-routing.json", "deferred-routing.json")]
        count, rows = overview(main, misses, self.source)
        self.assertEqual((count, len(rows)), (9356, 12))
        by_key = {(x[0], x[1]): x[6:] for x in rows}
        self.assertEqual(by_key["window", "qwen3_4b"], ("20->26", "20->26", 16.67, 7.33, 5.47, 4.44))
        self.assertEqual(by_key["reminder_fair", "qwen25_15b"][:2], ("37->49", "37->26"))
        broken = deepcopy(self.source)
        broken["models"]["qwen3_4b"]["revision"] = "different"
        with self.assertRaises(AssertionError):
            overview(main, misses, broken)
        follow_up = json.loads((root / "signature-routing.json").read_text(encoding="utf-8"))
        n, extended = overview(main, misses, self.source, follow_up)
        self.assertEqual((n, len(extended)), (9548, 14))
        self.assertEqual(extended[:-2], rows)
        self.assertEqual(check(follow_up, signature=True), 192)
        for field in ("invalid_locate", "fresh", "candidate_calls"):
            changed = deepcopy(follow_up)
            data = changed["results"]["qwen3_4b"]["new24"]
            data["arms"]["guided"]["orders"][0][field] += 1
            with self.subTest(key=field), self.assertRaises(AssertionError):
                check(changed, signature=True)

    def test_no_duplicate_or_missing_groups(self):
        doc = deepcopy(self.source)
        del doc["results"]["qwen3_4b"]["ordinal8"]
        with self.assertRaises(AssertionError):
            check(doc)
        doc = deepcopy(self.source)
        doc["results"]["qwen25_15b"]["old8"]["arms"]["auto"]["orders"].pop()
        with self.assertRaises(AssertionError):
            check(doc)

    def test_inconsistent_arms(self):
        for arm, field, value in (
            ("fixed", "candidate_calls", 1),
            ("menu", "automatic_candidate_calls", 1),
            ("auto", "candidate_success", 9),
            ("auto", "candidate_with_proof", 9),
            ("auto", "candidate_with_pass", 9),
            ("guided", "wall_s", float("nan")),
            ("guided", "input", 0),
            ("guided", "native_calls", 17),
        ):
            doc = deepcopy(self.source)
            x = doc["results"]["qwen3_4b"]["old8"]
            x["arms"][arm]["orders"][0][field] = value
            with self.subTest(arm=arm, field=field), self.assertRaises(AssertionError):
                check(doc)

    def test_new24_is_a_partition(self):
        for key in ("turns", "wall_s", "native_calls", "planner_locate_requests", "correct"):
            doc = deepcopy(self.source)
            x = doc["results"]["qwen25_15b"]["context8"]
            x["arms"]["guided"]["orders"][1][key] += 1
            with self.subTest(key=key), self.assertRaises(AssertionError):
                check(doc)

    def test_pairing(self):
        for field in ("gains", "losses", "both_passed", "faster", "completion_pp",
                      "token_drop", "prompt_drop", "fresh_drop", "latency_drop"):
            doc = deepcopy(self.source)
            x = doc["results"]["qwen3_4b"]["new24"]
            x["comparisons"]["auto_vs_guided"][field] += 1
            with self.subTest(field=field), self.assertRaises(AssertionError):
                check(doc)

    def test_early_failures_stay_in_the_totals(self):
        for k in ("fresh", "wall_s", "candidate_success"):
            doc = deepcopy(self.source)
            x = doc["results"]["qwen3_4b"]["new24"]["primary_by_lookup"]
            x["empty"]["auto"][k] += 1
            with self.subTest(key=k), self.assertRaises(AssertionError):
                check(doc)


if __name__ == "__main__":
    unittest.main()
