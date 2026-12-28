"""Negative checks for paired scoring. The fixtures below contain no model measurements."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from bench import parse
from replicates import combine
from summary import read_rows, summarize


class ModelResponses(unittest.TestCase):
    def test_malformed_response_is_a_failed_attempt(self):
        for text in (
            '{"value":1e999}',
            '{"value":NaN}',
            '{"value":[-Infinity]}',
            r'{"value":"\ud800"}',
            r'{"\udfff":1}',
            '{"a":1,"a":2}',
            json.dumps({"op": "first", "literal": "字" * 6000}),
        ):
            self.assertIsNone(parse(text))
        self.assertEqual(parse(r'{"value":"\ud83c\udf43"}'), {"value": "🍃"})


def row(kind, arm, passed, ms, generated):
    return dict(
        kind=kind,
        arm=arm,
        passed=passed,
        correct=passed,
        proof=True,
        wall_ms=ms,
        model_ms=ms - 1,
        tool_ms=1,
        seed=1,
        sha256="mock-" + kind,
        input=50,
        output=generated,
        actions=[],
        turns=[
            dict(input=20, prefilled=20, reused=0, output=1),
            dict(input=30, prefilled=10, reused=20, output=generated - 1),
        ],
    )


class Measurement(unittest.TestCase):
    def test_first_line_and_inline_visibility(self):
        from engineering import covers

        source = "α\nerr[one]\r\nerr[two]"

        def valid(n, text):
            hit = dict(line=n, text=text)
            return covers(
                {"first": "err["},
                [dict(result=dict(complete=True, route="first", match=hit))],
                source,
            )

        self.assertTrue(valid(2, "err[one]\r\n"))
        self.assertFalse(valid(3, "err[two]"))
        self.assertFalse(valid(2, "err[two]"))
        self.assertFalse(valid(2, "err[one]\n"))
        self.assertFalse(
            covers(["*"], [dict(result=dict(route="inline", complete=True, text="α"))], source)
        )

    def test_archived_line_check_and_current_literal_check(self):
        from overview_study import score

        item = dict(raw="fn test\n", expected={"n": 1}, proof={"first": "fn "})
        hit = dict(line=1, text=item["raw"])
        action = dict(
            mode="--query",
            query='{"op":"first","literal":"fn"}',
            result=dict(complete=True, route="first", match=hit),
        )
        row = dict(answer={"n": 1}, actions=[action], turns=[dict(unwrapped=False)])
        self.assertFalse(score(row, item)["passed"])
        self.assertTrue(score(row, item, replay_9435f7f=True)["passed"])
        action["result"]["match"]["text"] = "other"
        self.assertFalse(score(row, item, replay_9435f7f=True)["proof"])

    def test_prompt_and_receipt_digests(self):
        from transcript import RecordTurns, ReplayTurns, check_turns, fingerprint

        class Stub:
            def run(self, messages):
                return "invalid-json", {"input": 1, "output": 1, "model_ms": 1}

        prompt = [{"role": "user", "content": "original"}]
        reply, turn = RecordTurns(Stub()).run(prompt)
        with self.assertRaises(AssertionError):
            ReplayTurns([turn]).run([])
        saved = dict(input=1, output=1, turns=[turn], answer=None, wall_ms=3, model_ms=1, tool_ms=1)
        action = dict(mode="--hint", query=None, route="inline", ms=1)
        evidence = dict(route="inline", complete=True, text="source")
        saved["actions"] = [dict(action, evidence_sha256=fingerprint(evidence))]
        rebuilt = dict(saved, actions=[dict(action, result=evidence)])
        transcript = ReplayTurns([turn])
        self.assertEqual(transcript.run(prompt)[0], reply)
        check_turns(saved, rebuilt, transcript)
        rebuilt["actions"][0]["result"] = dict(evidence, text="changed")
        with self.assertRaises(AssertionError):
            check_turns(saved, rebuilt, transcript)

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.entries = [
            row("a", "manual", True, 60, 10),
            row("a", "auto", True, 20, 5),
            row("b", "auto", True, 70, 5),
            row("b", "manual", False, 40, 10),
        ]

    def file(self, entries, label="scores"):
        p = self.base / label
        p.write_text("".join(json.dumps(x) + "\n" for x in entries))
        return p

    def test_failed_attempts_and_prefix_accounting(self):
        m = summarize(read_rows(self.file(self.entries)))
        v = m["metrics"]["manual"]
        self.assertEqual([v[k] for k in ("passed", "tokens", "cached", "fresh")], [1, 120, 40, 80])
        v = m["compared_to"]["manual"]
        self.assertEqual(v["all"]["completion_pp"], 50)
        self.assertEqual(v["all"]["latency_drop"], 10)
        self.assertEqual(v["all"]["fresh_drop"], 12.5)
        self.assertEqual(v["both_pass"]["n"], 1)
        self.assertEqual(v["both_pass"]["latency_drop"], 66.67)

    def test_integral_row_totals_remain_compatible_with_legacy_logs(self):
        row = dict(self.entries[0], input=5, output=2, turns=[dict(input=5, output=2)])
        for field in ("input", "output"):
            with self.subTest(field=field):
                old = dict(row, **{field: float(row[field])})
                result, = read_rows(self.file([old]))
                self.assertEqual((result["tokens"], result["cached"], result["fresh"]), (7, 0, 7))
                for value in (row[field] + 0.5, str(row[field]), None):
                    with self.assertRaises(AssertionError):
                        read_rows(self.file([dict(row, **{field: value})]))
                turn = dict(row["turns"][0], **{field: float(row[field])})
                with self.assertRaises(AssertionError):
                    read_rows(self.file([dict(row, turns=[turn])]))

    def test_boolean_totals_cannot_impersonate_one_token(self):
        record = dict(self.entries[0], input=1, output=1, turns=[dict(input=1, output=1)])
        for side in ("input", "output"):
            with self.subTest(side=side), self.assertRaises(AssertionError):
                read_rows(self.file([dict(record, **{side: True})]))

    def test_failed_proof_and_missing_clocks(self):
        failed = dict(self.entries[-1], proof=False)
        failed.pop("correct", None)
        self.assertFalse(read_rows(self.file([failed]))[0]["passed"])
        for clock in ("wall_ms", "model_ms", "tool_ms"):
            broken = failed.copy()
            del broken[clock]
            with self.subTest(clock=clock), self.assertRaises(AssertionError):
                read_rows(self.file([broken]))

    def test_mandatory_measurements_fail_with_an_assertion(self):
        for field in ("passed", "turns", "input", "output"):
            row = dict(self.entries[0])
            row.pop(field)
            with self.subTest(field=field), self.assertRaises(AssertionError):
                read_rows(self.file([row]))
        for field in ("input", "output"):
            row = dict(self.entries[0], turns=[dict(t) for t in self.entries[0]["turns"]])
            row["turns"][0].pop(field)
            with self.subTest(turn=field), self.assertRaises(AssertionError):
                read_rows(self.file([row]))

    def test_true_proof_still_needs_a_correctness_verdict(self):
        row = dict(self.entries[0], passed=True, proof=True)
        del row["correct"]
        with self.assertRaises(AssertionError):
            read_rows(self.file([row]))

    def test_invalid_turn_type_rejected_before_cache_accounting(self):
        for turns in ([None], [self.entries[0]["turns"][0], None]):
            with self.subTest(turns=turns), self.assertRaises(AssertionError):
                read_rows(self.file([dict(self.entries[0], turns=turns)]))

    def test_nonnegative_integer_clocks_need_no_float_conversion(self):
        large = 10**309
        row = dict(self.entries[0], wall_ms=large, model_ms=large, tool_ms=0)
        self.assertEqual(read_rows(self.file([row]))[0]["model_ms"], large)

    def test_reject_unpaired_and_inconsistent_runs(self):
        for data in [
            self.entries[:-1],
            self.entries + self.entries[:1],
            [dict(self.entries[0], passed=2, correct=2), *self.entries[1:]],
            [dict(self.entries[0], wall_ms=float("inf")), *self.entries[1:]],
            [dict(self.entries[0], tool_ms=float("nan")), *self.entries[1:]],
            [dict(self.entries[0], sha256="changed"), *self.entries[1:]],
            [dict(self.entries[0], proof=False), *self.entries[1:]],
            [dict(self.entries[0], input=42), *self.entries[1:]],
        ]:
            with self.assertRaises(AssertionError):
                summarize(read_rows(self.file(data)))
        self.entries[1]["turns"][1]["reused"] = 19
        with self.assertRaises(AssertionError):
            read_rows(self.file(self.entries))

    def test_reversal_is_not_a_new_task(self):
        a = self.file(self.entries)
        b = self.file(list(reversed(self.entries)), "other")
        m = combine([a, b])
        self.assertEqual((m["repetitions"], m["unique_tasks"]), (2, 2))
        self.assertEqual(m["arms"]["auto"]["always_pass"], 2)
        self.assertEqual(m["vs"]["manual"]["faster_median"], 1)
        with self.assertRaises(AssertionError):
            combine([a, a])
        with self.assertRaises(AssertionError):
            combine([a, self.file([dict(e, sha256="drift") for e in self.entries], "new")])

    def test_labeled_orders_must_balance_positions_and_match_the_study(self):
        first = [dict(r, suite="study", order=1, mirror=False) for r in self.entries]
        second = [dict(r, order=2) for r in first[::-1]]
        a = self.file(first)
        paired = combine([a, self.file(second, "b")])
        self.assertEqual(paired["repetitions"], 2)
        time = paired["vs"]["manual"]["timing_sensitivity"]
        self.assertEqual(time["candidate_first_saved_pct"], 10)
        self.assertEqual(time["candidate_second_saved_pct"], 10)
        self.assertEqual(time["median_question_saved_pct"], -4.17)
        self.assertIsNone(time["remaining_time_saved_pct"])
        for bad in (
            first,
            second[::-1],
            [dict(r, mirror=True) for r in second],
            [dict(r, suite="other") for r in second],
            [dict(r, order=3) for r in second],
            [dict(second[0], order=1), *second[1:]],
        ):
            with self.assertRaises(AssertionError):
                combine([a, self.file(bad, "b")])

    def test_timing_diagnostics_keep_both_sides_and_failures(self):
        first = []
        for i in range(20):
            first.append(dict(row(str(i), "manual", False, 10, 5), order=1, mirror=False))
            first.append(dict(row(str(i), "auto", True, 5, 5), order=1, mirror=False))
        second = [dict(r, order=2) for r in reversed(first)]
        second[0].update(wall_ms=205, model_ms=204)
        result = combine([self.file(first), self.file(second, "second")])["vs"]["manual"]
        self.assertEqual(result["all"]["latency_drop"], 0)
        self.assertEqual(result["timing_sensitivity"], {
            "median_question_saved_pct": 50,
            "slow_questions_omitted": 1,
            "remaining_time_saved_pct": 50,
            "candidate_first_saved_pct": -50,
            "candidate_second_saved_pct": 50,
        })

    def test_median_is_taken_before_weighting_files(self):
        groups = []
        for i, ms in enumerate(((1000, 10), (10, 1000), (10, 10))):
            rows = [
                dict(r, wall_ms=ms[0 if r["kind"] == "a" else 1] if r["arm"] == "auto" else 40)
                for r in self.entries
            ]
            groups.append(self.file(rows, str(i)))
        d = combine(groups)["vs"]["manual"]
        self.assertEqual(d["content_sensitivity"]["equal_input_weight"]["median_wall_drop"], 75)
        self.assertLess(d["all"]["latency_drop"], 0)

    def test_duplicate_files_and_repetitions_are_distinct(self):
        # Two equivalent questions on the first file. The second file has one gain.
        rows = self.entries + [dict(r, kind="again") for r in self.entries[:2]]
        inputs = [self.file(rows), self.file(rows[::-1], "other")]
        d = combine(inputs)["vs"]["manual"]
        self.assertEqual(d["all"]["completion_pp"], 33.33)
        s = d["content_sensitivity"]
        self.assertEqual(s["distinct_inputs"], 2)
        self.assertEqual(s["equal_input_weight"]["completion_pp"], 50)
        self.assertEqual(s["equal_input_weight"]["median_wall_drop"], 10)
        self.assertEqual(s["omit_one_input_question_weight"]["completion_pp"], [0, 100])
        self.assertEqual(s["omit_one_input_equal_input_weight"]["median_wall_drop"], [-75, 66.67])
        single = combine([self.file(rows[:2])])["vs"]["manual"]["content_sensitivity"]
        self.assertEqual(single["omit_one_input_question_weight"], {})
        for r in rows:
            del r["sha256"]
        self.assertIsNone(combine([self.file(rows)])["vs"]["manual"]["content_sensitivity"])

    def test_cached_counts_cannot_hide_negative_or_fractional_work(self):
        turn = self.entries[0]["turns"][1]
        for reused in (-1, 29, 31, True, 0.5):
            turn.update(reused=reused, prefilled=turn["input"] - reused)
            with self.assertRaises(AssertionError):
                read_rows(self.file(self.entries))

    def test_different_weightings_can_reverse_the_conclusion(self):
        rows = []
        for i, name in enumerate("aaaabcd"):
            for label, passed in (("auto", name == "a"), ("manual", name != "a")):
                r = row(str(i), label, passed, 100, 50)
                r["sha256"] = "mock-" + name
                rows.append(r)
        s = combine([self.file(rows)])["vs"]["manual"]["content_sensitivity"]
        self.assertEqual(s["omit_one_input_question_weight"]["completion_pp"], [-100, 33.33])
        self.assertEqual(s["omit_one_input_equal_input_weight"]["completion_pp"], [-100, -33.33])

    def test_reject_missing_cache_counts_on_one_arm_or_order(self):
        tracked = self.file(self.entries)
        for r in self.entries:
            for t in r["turns"]:
                del t["reused"], t["prefilled"]
            if r is self.entries[0]:
                with self.assertRaises(AssertionError):
                    read_rows(self.file(self.entries, "mixed"))
        legacy = self.file(self.entries, "legacy")
        self.assertTrue(all(r["cached"] == 0 for r in read_rows(legacy)))
        with self.assertRaises(AssertionError):
            combine([tracked, legacy])


if __name__ == "__main__":
    unittest.main()
