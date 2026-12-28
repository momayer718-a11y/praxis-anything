"""Check the one-charge boundary and the distinction between rejection and failure."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import position_host
import window_host


FIRST = '{"op":"pick","take":"first"}'
LAST = '{"op":"pick","take":"last"}'
GOAL = "Give the first and last symbols."


class PlannerOrder(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name).resolve() / "input.json"
        self.path.write_bytes(
            b'{"schema_version":2,"complete":true,"partial":false,"stop_reason":"eof",'
            b'"diagnostics":[],"symbols":[{"name":"oak","line":3,"kind":"fn"},'
            b'{"name":"elm","line":4,"kind":"const"}],"output_bytes":195}'
        )

    def test_prefetch_after_a_charged_operation_preserves_the_last_read(self):
        for module in (position_host, window_host):
            for arm in module.ARMS:
                for first in (FIRST, '{"op":"pick","take":11}'):
                    with self.subTest(host=module.__name__, arm=arm, query=first):
                        session = module.Comparison(arm)
                        result = session.invoke(None, self.path, "--query", first)
                        if first == FIRST:
                            self.assertEqual(result["positions"], {"first": 0})
                        else:
                            self.assertEqual(result, {"error": "out_of_range"})
                        self.assertEqual(session.left, 1)
                        before = deepcopy((session.operations, session.selection))
                        with patch.object(Path, "stat", side_effect=AssertionError("late stat")), \
                             patch("os.open", side_effect=AssertionError("late open")):
                            with self.assertRaises(ValueError):
                                session.invoke(None, self.path, "--hint", GOAL)
                        self.assertEqual((session.operations, session.selection), before)
                        self.assertEqual(session.left, 1)
                        final = session.invoke(None, self.path, "--query", LAST)
                        self.assertEqual(final["positions"], {"last": 1})
                        self.assertEqual(session.left, 0)

    def test_rejected_selector_does_not_spend_the_initial_opportunity(self):
        for module in (position_host, window_host):
            with self.subTest(host=module.__name__):
                session = module.Comparison("auto")
                result = session.invoke(None, self.path, "--query", '{"op":"pick","take":0}')
                self.assertEqual(result, {"error": "invalid_selector"})
                self.assertEqual(session.left, 2)
                self.assertTrue(session.invoke(None, self.path, "--hint", GOAL)["complete"])
                self.assertEqual(session.left, 1)
                with self.assertRaises(ValueError):
                    session.invoke(None, self.path, "--hint", GOAL)
                self.assertEqual(session.left, 1)

    def test_uncharged_grammar_miss_is_still_a_prefetch_attempt(self):
        session = position_host.Comparison("auto")
        self.assertFalse(session.invoke(None, self.path, "--hint", "unknown")["complete"])
        self.assertEqual(session.left, 2)
        with self.assertRaises(ValueError):
            session.invoke(None, self.path, "--hint", GOAL)
        for request in (FIRST, LAST):
            self.assertTrue(session.invoke(None, self.path, "--query", request)["complete"])
        self.assertEqual(session.left, 0)


if __name__ == "__main__":
    unittest.main()
