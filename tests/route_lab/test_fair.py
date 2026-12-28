"""No model required. Exercise both paths and charge all native invocations."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fair_host import Comparison, evaluate
from fixtures import compact

GOAL = "第二个条目是什么？"
DOC = {"rows": [1, 7, 9]}
RAW = compact(DOC)
FULL = dict(complete=True, route="inline", text=RAW)
ITEM = dict(complete=True, route="project", fields={"/rows/1": 7})
ASK = compact({"op": "focus"})


class EqualBudget(unittest.TestCase):
    def test_unrelated_first_match_on_the_same_line(self):
        item = dict(raw="blue flag\n", proof={"first": "blue"}, expected={"line": 1})
        action = dict(
            mode="--query",
            query=compact({"op": "first", "literal": "blue flag"}),
            result=dict(complete=True, route="first", match={"line": 1, "text": "blue flag\n"}),
        )
        row = dict(answer={"line": 1}, turns=[{"unwrapped": False}], actions=[action])
        self.assertFalse(evaluate(item, row)["passed"])
        action["query"] = compact({"op": "first", "literal": "blue"})
        self.assertTrue(evaluate(item, row)["passed"])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / "input.json"
        self.path.write_text(RAW)

    def create(self, arm, goal=GOAL):
        host = Comparison(arm)
        menu = host.menu(self.path, goal)
        self.assertIn(ASK, menu)
        return host

    def test_equal_ordinal(self):
        auto, manual = self.create("auto"), self.create("manual")
        self.assertEqual(auto.menu(self.path, GOAL), manual.menu(self.path, GOAL))
        with patch("route_host.Host.invoke", side_effect=[FULL, ITEM, FULL, ITEM]) as run:
            self.assertEqual(auto.invoke(None, self.path, "--hint", GOAL), ITEM)
            self.assertEqual(manual.invoke(None, self.path, "--query", ASK), ITEM)
            for host in auto, manual:
                self.assertEqual(host.meter.remaining, 0)
                self.assertEqual(host.events[0]["charged"], 2)
                self.assertEqual(host.meter.calls[-1]["cap"], 512)
                self.assertEqual(
                    host.invoke(None, self.path, "--query", ASK), {"error": "budget_exhausted"}
                )
                self.assertEqual(host.events[-1]["charged"], 0)
            self.assertEqual(run.call_count, 4)
            self.assertEqual(auto.meter.calls, manual.meter.calls)
            self.assertEqual(auto.present(ITEM), manual.present(ITEM))

    def test_never_overspend(self):
        host = self.create("manual")
        with patch("route_host.Host.invoke", side_effect=[{"error": "bad_query"}, FULL]) as run:
            self.assertIn("error", host.invoke(None, self.path, "--query", '{"op":"unavailable"}'))
            self.assertEqual(host.invoke(None, self.path, "--query", ASK), FULL)
            self.assertEqual(run.call_count, 2)
            self.assertEqual([c["charged"] for c in host.events], [1, 1])
            self.assertEqual(run.call_args.args[-1], GOAL)
            self.assertEqual(host.meter.remaining, 0)

    def test_exhausted_read_is_not_an_invitation_to_query_again(self):
        host = self.create("auto")
        with patch("route_host.Host.invoke", side_effect=[FULL, {"error": "failed"}]):
            host.invoke(None, self.path, "--hint", GOAL)
        self.assertEqual(host.meter.remaining, 0)
        messages = []
        host.start(messages, False, self.path)
        self.assertIn("不能继续查询", messages[0]["content"])
        self.assertNotIn("工具请求", messages[0]["content"])

    def test_defer_and_typed_count(self):
        host = self.create("auto")
        with patch(
            "route_host.Host.invoke", return_value={"complete": False, "reason": "needs_query"}
        ):
            self.assertIsNone(host.present(host.invoke(None, self.path, "--hint", GOAL)))
        self.path.write_bytes(b"x" * 5634)
        msgs = []
        host.start(msgs, False, self.path)
        self.assertNotIn("5634", msgs[0]["content"])
        self.assertIn("1次", msgs[0]["content"])
        row = dict(
            answer={"n": 1},
            turns=[{"unwrapped": False}],
            actions=[
                dict(mode="--query", query=ASK, result=dict(complete=True, route="stream", count=1))
            ],
        )
        item = dict(raw='{"p":1}\n', proof={"eq": ["/p", 1]}, expected={"n": 1})
        self.assertTrue(evaluate(item, row)["passed"])
        row["actions"][0]["query"] = json.dumps({"op": "jsonl_count", "pointer": "/q", "equals": 1})
        self.assertFalse(evaluate(item, row)["passed"])


if __name__ == "__main__":
    unittest.main()
