"""A late automatic read must not exceed the two-read budget."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import window_host


class LatePrefetch(unittest.TestCase):
    def test_no_third_read(self):
        with TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "input.json"
            path.write_bytes(
                b'{"schema_version":2,"complete":true,"partial":false,"stop_reason":"eof",'
                b'"diagnostics":[],"symbols":[{"name":"fir","line":1,"kind":"fn"},'
                b'{"name":"ash","line":2,"kind":"const"}],"output_bytes":195}'
            )
            host = window_host.Comparison("auto")
            for _ in range(2):
                result = host.invoke(None, path, "--query", '{"op":"window"}')
                self.assertTrue(result["complete"])
            self.assertEqual(
                host.invoke(None, path, "--hint", "the last symbol"),
                {"error": "budget_exhausted"},
            )


if __name__ == "__main__":
    unittest.main()
