"""A wrong array can occur on either side of a conjunction."""

import unittest
from unittest.mock import patch

import route_endpoints as edge
import route_position as position


def document():
    doc = {
        "schema_version": 2,
        "complete": True,
        "stop_reason": "eof",
        "output_bytes": 0,
        "symbols": [{"line": i, "name": "s" + str(i), "kind": "fn"} for i in range(1, 5)],
    }
    for _ in range(4):
        doc["output_bytes"] = len(edge.compact(doc).encode())
    return doc, edge.compact(doc).encode()


class Conflicts(unittest.TestCase):
    def test_conflict_in_any_position(self):
        doc, raw = document()
        for q in (
            "请读取headings和symbols中的第三项",
            "请读取lines跟symbols中的第三项",
            "从headings　第三项起数",
            "请读取headings以及symbols中的第三项",
            "请读取symbols和headings中的第三项",
            "查RUNS与symbols里的第三项",
            "取symbols、lines、symbols 的第三项",
        ):
            with self.subTest(q=q):
                self.assertIsNone(edge.receipt_array(doc, len(raw), q))
                with patch.object(edge, "stable_read", return_value=raw):
                    answer, _ = position.prefetch(
                        "/tmp/input.json", q, allow_document=True, allow_item=True
                    )
                self.assertFalse(answer["complete"])
                self.assertNotIn("fields", answer)

    def test_labels_inside_identifiers_and_schema_are_not_selectors(self):
        doc, raw = document()
        for q in (
            "从my_headings和symbols中取第三项",
            '请读symbols中的第三项，只返回 JSON {"lines":"整数"}',
            "Which source lines contain the third symbol?",
            "What are the first symbol's name, lines of code and type?",
            'Show the last symbol and its source lines，请仅返回 JSON {"line":"integer"}',
            'What source lines contain the third symbol? 请仅返回 JSON {"line":"integer"}',
        ):
            with self.subTest(q=q):
                self.assertEqual(edge.receipt_array(doc, len(raw), q), "symbols")


if __name__ == "__main__":
    unittest.main()
