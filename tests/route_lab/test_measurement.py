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

    def test_reject_unpaired_and_inconsistent_runs(self):
        for data in [
            self.entries[:-1],
            self.entries + self.entries[:1],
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


if __name__ == "__main__":
    unittest.main()
