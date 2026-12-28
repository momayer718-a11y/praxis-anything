"""Regression checks for inline JSON ordinal reads."""
import json
import unittest
from pathlib import Path
from unittest.mock import Mock

import route_focus as focus


def inline(data):
    return {"route": "inline", "complete": True, "text": json.dumps(data)}


class InlineArrays(unittest.TestCase):
    def test_short_requested_array_does_not_redirect_the_query(self):
        receipt = inline({"a": [1], "b": [2, 3, 4]})
        self.assertIsNone(focus.select_pointer("取 a 的第三项", receipt))

    def test_ambiguous_receipt_needs_no_followup(self):
        first = inline({"a": [1], "b": [2, 3, 4]})
        host = Mock()
        host.invoke.return_value = first
        result = focus.prefetch(host, None, Path("sample.json"), "取 a 的第三项")
        self.assertEqual(host.invoke.call_count, 1)
        self.assertEqual(result, (first, None))

    def test_single_array_and_a_scalar(self):
        receipt = inline({"name": "report", "rows": ["x", "y", "z"]})
        self.assertEqual(focus.select_pointer("the third item", receipt), "/rows/2")
        self.assertIsNone(focus.select_pointer("the fourth item", receipt))


if __name__ == "__main__":
    unittest.main()
