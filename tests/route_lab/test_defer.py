"""The notice describes an actual miss. It cannot spend or grant a call."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import controlled
import defer_host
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
            return notice(MISS, **(self.options | values))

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


if __name__ == "__main__":
    unittest.main()
