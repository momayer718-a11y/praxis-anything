"""The planner can use the same legal operation without changing authorization."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import fair_host
import guidance
from test_fair import ASK, FULL, GOAL, ITEM, RAW


class Guided(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "input.json"
        self.path.write_text(RAW)

    def test_schedules_and_names(self):
        work = [{"kind": j} for j in range(24)]
        self.assertIs(guidance.comparison("plain"), fair_host)
        names = set()
        for independent in (False, True):
            for mode in guidance.MODES:
                suite = guidance.comparison(mode, independent)
                names.add(suite.__name__)
                self.assertIs(suite.schedule, fair_host.schedule)
                self.assertIs(suite.ARMS, fair_host.ARMS)
                for mirror in (True, False):
                    for order in (1, 2):
                        self.assertEqual(
                            list(suite.schedule(work, order, mirror)),
                            list(fair_host.schedule(work, order, mirror)),
                        )
        self.assertEqual(len(names), 6)
        with self.assertRaises(ValueError):
            guidance.comparison("unknown")

    def test_request_example_only_when_planning_is_needed(self):
        expected = fair_host.Comparison("manual")
        menu = expected.menu(self.path, GOAL)
        messages = []
        expected.start(messages, False, self.path)
        for independent in (False, True):
            for mode in guidance.MODES:
                for arm in fair_host.ARMS:
                    h = guidance.comparison(mode, independent).Comparison(arm)
                    self.assertEqual(h.menu(self.path, GOAL), menu)
                    calls = []
                    h.start(calls, True, self.path)
                    self.assertEqual(calls, [])
                    h.start(calls, False, self.path)
                    suffix = guidance.EXAMPLE if mode != "plain" else ""
                    self.assertEqual(calls[0]["content"], messages[0]["content"] + suffix)
                    self.assertEqual(len(calls), 1)
        self.assertIn(ASK, guidance.EXAMPLE)

    def test_same_tools_and_strict_result(self):
        for mode in guidance.MODES:
            cls = guidance.comparison(mode, independent=True).Comparison
            auto, model = cls("auto"), cls("manual")
            for h in (auto, model):
                h.menu(self.path, GOAL)
            with patch("route_host.Host.invoke", side_effect=[FULL, ITEM, FULL, ITEM]):
                automatic = auto.invoke(None, self.path, "--hint", GOAL)
                requested = model.invoke(None, self.path, "--query", ASK)
            self.assertEqual(automatic, requested)
            self.assertEqual(auto.meter.calls, model.meter.calls)
            self.assertEqual(auto.present(automatic), model.present(requested))
            for h in (auto, model):
                self.assertEqual(h.meter.remaining, 0)
                self.assertEqual(guidance.REMINDER in h.present(ITEM), mode == "reminder")
                self.assertNotIn(guidance.REMINDER, h.present({"error": "bad_query"}))
                self.assertEqual(h.invoke(None, self.path, "--query", ASK)["error"], "budget_exhausted")
                msgs = []
                h.start(msgs, False, self.path)
                self.assertNotIn(guidance.EXAMPLE, msgs[0]["content"])


if __name__ == "__main__":
    unittest.main()
