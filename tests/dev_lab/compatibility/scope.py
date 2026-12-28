"""An ASCII comma can separate explicit array names in a Chinese request."""

import unittest

import route_endpoints as edge


class CommaSeparatedSelectors(unittest.TestCase):
    def test_disagreeing_selector_before_a_comma(self):
        doc = {
            "schema_version": 2,
            "complete": True,
            "stop_reason": "eof",
            "output_bytes": 0,
            "symbols": [{"line": i, "name": "sym" + str(i), "kind": "fn"} for i in range(1, 5)],
        }
        for _ in range(4):
            doc["output_bytes"] = len(edge.compact(doc).encode())
        size = len(edge.compact(doc).encode())
        for q in (
            "请分别读取lines, symbols中的第三项",
            "请分别读取LiNeS , symbols中的第三项",
            "请分别读取headings, symbols中的第三项",
            "请读取headings记录列表中的第三项",
            "lines记录列表中的第三项",
            "请读取lines记录列表中的第三项",
            "lines、symbols中的第三项",
            "请读取 lines 以及 symbols 中的第三项",
            '请读取"lines"中的第一项',
            "请读取　lines　中的第三项",
            "lines, symbols 数组中的第三项",
            "请从headings和symbols这两个数组中读取第三项",
        ):
            with self.subTest(q=q):
                self.assertIsNone(edge.receipt_array(doc, size, q))
        for q in (
            "请读取symbols中的第三项",
            "What are the name, lines of code and kind of the third symbol?",
            "What lines of code contain the first and last symbols?",
            "Show the source lines, symbols and types of the first and last declarations.",
            'Show the first and last symbols\' source lines 请返回 JSON {"x":"int","y":"int"}',
        ):
            with self.subTest(q=q):
                self.assertEqual(edge.receipt_array(doc, size, q), "symbols")


if __name__ == "__main__":
    unittest.main()
