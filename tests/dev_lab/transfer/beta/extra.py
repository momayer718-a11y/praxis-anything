"""Exercise exhaustion precedence, delegated reads and the size-only policy."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import position_host
import window_host


GOAL = "Give the first and last symbols."
PICK = '{"op":"pick","take":"last"}'
WINDOW = '{"op":"window"}'


class SessionBoundaries(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name).resolve() / "report.json"
        report = dict(schema_version=2, complete=True, partial=False, stop_reason="eof",
                      diagnostics=[], symbols=[dict(name=f"f{i}", kind="fn", line=i)
                                               for i in range(1, 24)], output_bytes=0)
        for _ in range(4):
            raw = json.dumps(report, separators=(",", ":")).encode()
            if len(raw) == report["output_bytes"]:
                break
            report["output_bytes"] = len(raw)
        self.assertEqual(len(raw), report["output_bytes"])
        self.assertGreater(len(raw), 512)
        self.path.write_bytes(raw)

    def test_exhaustion_precedes_policy_validation_and_input_access(self):
        for module in (position_host, window_host):
            for arm in module.ARMS:
                for initial in (False, True):
                    if initial and arm == "manual":
                        continue
                    with self.subTest(host=module.__name__, arm=arm, initial=initial):
                        session = module.Comparison(arm)
                        if initial:
                            receipt = session.invoke(None, self.path, "--hint", GOAL)
                            self.assertTrue(receipt["complete"])
                        else:
                            self.assertTrue(session.invoke(None, self.path, "--query", PICK)["complete"])
                        self.assertEqual(session.left, 1)
                        query = WINDOW if module is window_host else PICK
                        self.assertTrue(session.invoke(None, self.path, "--query", query)["complete"])
                        self.assertEqual(session.left, 0)
                        before = deepcopy((session.operations, session.selection))
                        with patch.object(Path, "stat", side_effect=AssertionError("stat after limit")), \
                             patch("os.open", side_effect=AssertionError("open after limit")):
                            for mode, text in (("--query", "not JSON"), ("--hint", GOAL), ("--query", PICK)):
                                try:
                                    result = session.invoke(None, self.path, mode, text)
                                except ValueError as exc:
                                    self.fail(f"Expected an exhausted-budget response, got {exc!r}")
                                self.assertEqual(result, {"error": "budget_exhausted"})
                        self.assertEqual((session.operations, session.selection), before)
                        self.assertEqual(session.left, 0)

    def test_a_delegated_read_failure_is_charged_and_does_not_reset_the_session(self):
        for module in (position_host, window_host):
            with self.subTest(host=module.__name__):
                session = module.Comparison("auto")
                failure = {"error": "failed"}
                with patch.object(type(session.base), "invoke", return_value=failure) as read:
                    self.assertEqual(session.invoke(None, self.path, "--query", '{"op":"read"}'), failure)
                    self.assertEqual(session.left, 1)
                    with self.assertRaises(ValueError):
                        session.invoke(None, self.path, "--hint", "the last symbol")
                    self.assertEqual(session.left, 1)
                    self.assertIsNone(session.selection)
                    self.assertTrue(session.invoke(None, self.path, "--query", PICK)["complete"])
                    read.assert_called_once()
                self.assertEqual(session.left, 0)

    def test_manual_rejection_and_normal_size_only_prefetch(self):
        for module in (position_host, window_host):
            session = module.Comparison("manual")
            with self.assertRaises(ValueError):
                session.invoke(None, self.path, "--hint", GOAL)
            self.assertEqual(session.left, 2)
            self.assertIsNone(session.selection)
        session = window_host.Comparison("static")
        result = session.invoke(None, self.path, "--hint", "the last symbol")
        self.assertTrue(result["complete"])
        self.assertEqual(result["length"], 23)
        self.assertIn("/symbols/0", result["fields"])
        self.assertIn("/symbols/22", result["fields"])
        self.assertEqual(session.left, 1)
        self.assertEqual(session.invoke(None, self.path, "--query", PICK)["positions"], {"last": 22})


if __name__ == "__main__":
    unittest.main()
