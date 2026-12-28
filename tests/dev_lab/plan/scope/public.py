"""An array named in the question must match the actual receipt."""
import unittest
from unittest.mock import patch

import route_endpoints as edge
import route_position as position


def symbols():
    doc = {
        "schema_version": 2, "complete": True, "stop_reason": "eof", "output_bytes": 0,
        "symbols": [{"line": i, "name": "s" + str(i), "kind": "fn"} for i in range(1, 5)],
    }
    for _ in range(4):
        doc["output_bytes"] = len(edge.compact(doc).encode())
    return doc, edge.compact(doc).encode()


class ChineseQuestions(unittest.TestCase):
    def test_spaces_do_not_change_the_scope(self):
        doc, raw = symbols()
        for q in ("请读取 headings 中的第三项", "请读取headings中的第三项"):
            with self.subTest(question=q):
                self.assertIsNone(edge.receipt_array(doc, len(raw), q))

    def test_wrong_array_cannot_be_prefetched(self):
        _, raw = symbols()
        with patch.object(edge, "stable_read", return_value=raw):
            data, _ = position.prefetch(
                "/mock.json", "请读取headings中的第三项", allow_document=True, allow_item=True
            )
        self.assertFalse(data["complete"])
        self.assertNotIn("fields", data)

    def test_actual_array_is_still_available(self):
        doc, raw = symbols()
        question = "请读取symbols中的第三项"
        self.assertEqual(edge.receipt_array(doc, len(raw), question), "symbols")
        with patch.object(edge, "stable_read", return_value=raw):
            data, _ = position.prefetch("/mock.json", question, allow_document=True, allow_item=True)
        self.assertEqual(data["fields"], {"/symbols/2": doc["symbols"][2]})


if __name__ == "__main__":
    unittest.main()
