"""The notice describes an actual miss. It cannot spend or grant a call."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import controlled
import defer_host
import defer_summary
import guidance
from route_recovery import notice


MISS = {"complete": False, "reason": "needs_query"}


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / "file.json"
        self.path.write_text('{"name":"sample"}')
        self.options = dict(suffix=".json", size=17, remaining=1, allowed={"read", "json"})

    def test_only_deferred_hints_with_budget(self):
        for receipt in (
            None, {}, {"error": "missing_field"}, {"reason": "needs_query"},
            dict(MISS, complete=0), dict(MISS, complete=True), dict(MISS, fields={}),
            dict(MISS, reason="output_limit"), dict(MISS, terminal=True),
        ):
            self.assertIsNone(notice(receipt, **self.options))
        for change in (
            dict(remaining=False), dict(remaining=0), dict(remaining=True), dict(allowed=set()),
            dict(allowed="read"), dict(allowed={"shell"}), dict(specific="false"), dict(size=-1),
            dict(suffix=".toml"), dict(suffix=".log"), dict(size=True),
        ):
            self.assertIsNone(notice(MISS, **(self.options | change)))

    def test_notice_follows_host_permissions(self):
        def advise(**values):
            return notice(MISS, **(self.options | {"specific": True} | values))

        self.assertEqual(notice(MISS, **self.options), advise(specific=False))
        self.assertIn('"read"', advise(size=4096))
        self.assertIn("fields", advise(size=4097))
        self.assertNotIn('"read"', advise(size=4097))
        self.assertIsNone(advise(allowed={"read"}, size=4097))
        self.assertIn("fields", advise(allowed={"json"}))
        self.assertIn('"read"', advise(suffix=".toml", allowed={"read"}))
        self.assertNotIn('"read"', advise(specific=False))
        self.assertNotIn("fields", advise(specific=False))

    def test_prompts_preserve_grants_and_meter(self):
        messages = {}
        menus = set()
        for arm in defer_host.ARMS:
            host = defer_host.Comparison(arm)
            goal = "Read the file."
            menus.add(host.menu(self.path, goal))
            with patch("route_host.Host.invoke", return_value=MISS) as native:
                self.assertEqual(host.invoke(None, self.path, "--hint", goal), MISS)
                start = []
                host.start(start, False, self.path)
                messages[arm] = start[0]["content"]
                self.assertEqual(native.call_count, 1)
                self.assertEqual(host.meter.remaining, 1)
                result = host.invoke(None, self.path, "--query", '{"op":"focus"}')
                self.assertEqual(result, MISS)
                self.assertEqual(host.meter.remaining, 0)
                exhausted = host.invoke(None, self.path, "--query", '{"op":"read"}')
                self.assertEqual(exhausted, {"error": "budget_exhausted"})
                self.assertEqual(native.call_count, 2)
        self.assertEqual(len(menus), 1)
        self.assertTrue(messages["prior"].endswith(guidance.EXAMPLE))
        self.assertNotIn('{"op":"focus"}', messages["fixed"])
        self.assertTrue(messages["auto"].startswith(messages["fixed"]))
        self.assertIn('{"op":"read"}', messages["auto"])

    def test_completed_read_keeps_the_reminder(self):
        for arm in defer_host.ARMS:
            host = defer_host.Comparison(arm)
            full = dict(route="inline", complete=True, text=self.path.read_text())
            host.menu(self.path, "Read the file.")
            with patch("route_host.Host.invoke", return_value=full):
                answer = host.invoke(None, self.path, "--hint", "Read the file.")
            start = []
            host.start(start, True, self.path)
            self.assertEqual(start, [])
            self.assertTrue(host.present(answer).endswith(guidance.REMINDER))

    def test_rotations_balance_both_sets(self):
        work = [dict(block=1, kind=str(i)) for i in range(30)]
        for items in (work, work[:6], work[6:]):
            controlled.balanced(defer_host, items)


class AfterMissResults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[2] / "docs/deferred-routing.json"
        cls.original = json.loads(path.read_text(encoding="utf-8"))

    def test_all_attempts(self):
        self.assertEqual(defer_summary.check(self.original), 540)

    def test_missing_size_tier(self):
        data = deepcopy(self.original)
        del data["results"]["qwen3_4b"]["medium8"]
        with self.assertRaises(AssertionError):
            defer_summary.check(data)

    def test_inconsistent_totals(self):
        for field, value in (
            ("passed", 25), ("wall_s", float("inf")), ("logical", 22222),
            ("fresh", 11000), ("repeated_focus", 25), ("native_calls", 23),
        ):
            data = deepcopy(self.original)
            group = data["results"]["qwen3_4b"]["new24"]
            group["arms"]["prior"]["orders"][0][field] = value
            with self.subTest(field=field), self.assertRaises(AssertionError):
                defer_summary.check(data)

    def test_invalid_pairs(self):
        for field, value in (
            ("losses", -1), ("gains", 1), ("latency_drop", 0.0),
            ("both_passed", 0), ("faster", 73), ("completion_pp", 0.0),
        ):
            data = deepcopy(self.original)
            group = data["results"]["qwen3_4b"]["new24"]
            group["comparisons"]["fixed_vs_prior"][field] = value
            with self.subTest(field=field), self.assertRaises(AssertionError):
                defer_summary.check(data)


if __name__ == "__main__":
    unittest.main()
