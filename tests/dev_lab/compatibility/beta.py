"""Reject a late hint before evaluating it, even if the file is never opened."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import position_host


class RejectBeforeSelection(unittest.TestCase):
    def test_rejected_hint_is_not_evaluated(self):
        with TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "source.json"
            path.write_bytes(
                b'{"schema_version":2,"complete":true,"partial":false,"stop_reason":"eof",'
                b'"diagnostics":[],"symbols":[{"name":"oak","line":3,"kind":"fn"},'
                b'{"name":"elm","line":4,"kind":"const"}],"output_bytes":195}'
            )
            for arm in ("prior", "auto"):
                with self.subTest(arm=arm):
                    host = position_host.Comparison(arm)
                    first = host.invoke(None, path, "--query", '{"op":"pick","take":"first"}')
                    self.assertTrue(first["complete"])
                    self.assertEqual(host.left, 1)
                    with (
                        patch.object(position_host.selector, "select") as current,
                        patch.object(position_host.selector.receipt, "select") as previous,
                        self.assertRaises(ValueError),
                    ):
                        host.invoke(None, path, "--hint", "Give the last symbol.")
                    current.assert_not_called()
                    previous.assert_not_called()
                    self.assertEqual(host.left, 1)
                    self.assertIsNone(host.selection)


if __name__ == "__main__":
    unittest.main()
