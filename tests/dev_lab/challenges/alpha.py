"""Run existing source-reader cases plus equivalent CLI assertions in the process sandbox."""

import io
import json
import sys
import unittest
from unittest.mock import patch

import route_source
import test_source_route as established


class ReaderCrosscheck(unittest.TestCase):
    def test_existing_source_reader_tests(self):
        # The CLI case starts a child process, which the test sandbox denies.
        # Check its success and rejection conditions via main() below.
        loader = unittest.defaultTestLoader
        checks = unittest.TestSuite()
        for cls in (established.AdapterTests, established.SourceRouteTests):
            for name in loader.getTestCaseNames(cls):
                if name != "test_cli":
                    checks.addTest(cls(name))
        result = checks.run(unittest.TestResult())
        self.assertEqual(result.testsRun, 18)
        self.assertFalse(result.skipped)
        self.assertEqual(result.failures + result.errors, [])

    def test_entry_point_and_invalid_snapshots(self):
        def cli(data):
            inp = io.TextIOWrapper(io.BytesIO(data))
            out = io.TextIOWrapper(io.BytesIO())
            argv = ["route_source.py", "--policy", "adaptive"]
            with (
                patch.object(sys, "argv", argv),
                patch.object(sys, "stdin", inp),
                patch.object(sys, "stdout", out),
                patch.object(sys, "stderr", io.StringIO()),
            ):
                try:
                    route_source.main()
                    return 0, out.buffer.getvalue()
                except SystemExit as exc:
                    return exc.code, out.buffer.getvalue()

        payload = {"goal": "描述 test_goal", "files": {"tests/a.py": "def test_goal(): pass\n"}}
        code, reply = cli(json.dumps(payload).encode())
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(reply)["policy"], "adaptive")
        self.assertEqual(json.loads(reply)["ranges"], {"tests/a.py": [[1, 1]]})
        for data in (b'{"goal":"x","files":{"a":0,"a":1}}', b"\xff", b"x" * 524289):
            self.assertEqual(cli(data), (2, b""))


if __name__ == "__main__":
    unittest.main()
