"""Check the data contract across all four supported receipt families."""
import unittest
from unittest.mock import patch

import route_endpoints as edge
import route_receipt as receipt


ROWS = {
    "lines": {"line": 7, "text": "line"},
    "headings": {"line": 9, "title": "guide", "level": 2},
    "runs": {"line": 11, "text": "abc", "count": 4},
    "symbols": {"line": 15, "kind": "fn", "name": "act"},
}


def make(key):
    doc = {
        "complete": True, "schema_version": 2, "stop_reason": "eof", "output_bytes": 0,
        key: [dict(ROWS[key]), dict(ROWS[key], line=22)],
    }
    for _ in range(4):
        doc["output_bytes"] = len(edge.compact(doc).encode("utf-8"))
    return doc, edge.compact(doc).encode("utf-8")


class ReceiptScopes(unittest.TestCase):
    def test_array_names_in_chinese(self):
        for actual in ROWS:
            doc, raw = make(actual)
            for requested in ROWS:
                for pattern in ("读取{}中的第2项", "请查{}里的第2项", "取{}的第二项",
                                "看看{}数组的第2项", "读取{}列表里第2项", "请取{}第2项",
                                "请查 {} 里的第二项", "取{} 中的第2项", "读取 {}的第2项"):
                    q = pattern.format(requested.swapcase() if "读取" in pattern else requested.title())
                    with self.subTest(key=actual, question=q):
                        expected = actual if requested == actual else None
                        self.assertEqual(edge.receipt_array(doc, len(raw), q), expected)

    def test_multiple_names_must_agree(self):
        doc, raw = make("runs")
        for q in ("按runs列表，取symbols的第2项", "取lines中和runs里第二项",
                  "从回执中headings的第1项起数，取runs里第二项"):
            with self.subTest(q=q):
                self.assertIsNone(edge.receipt_array(doc, len(raw), q))
        for q in ("从回执中runs的第1项起数，取runs里第二项", "从 runs 第 1 项起数，请取第 2 项"):
            self.assertEqual(edge.receipt_array(doc, len(raw), q), "runs")

    def test_ordinary_words_identifiers_and_format_are_not_array_requests(self):
        doc, raw = make("symbols")
        for q in (
            "请读取第二项", "Which lines contain the first and last symbols?",
            "请读取第二项。返回 " + '{"headings":整数,"runs":字符串,"lines":整数}',
            "请读取第2项。返回 " + '{"lines中的第2项":整数}',
            "查看myheadings中的第二项", "查找archive_runs的第2项", "查看2lines列表里的第二项",
            "取headings_v2里的第二项", "读取runs2数组中的第二项",
            "读取第二个声明", "Get the second symbol",
        ):
            with self.subTest(q=q):
                self.assertEqual(edge.receipt_array(doc, len(raw), q), "symbols")
        for q in ("取第二个标题", "Get the second heading", "取切片的第一项", "get the last segment"):
            self.assertIsNone(edge.receipt_array(doc, len(raw), q))

    def test_wrong_subject_never_returns_selected_data(self):
        for actual, requested in (("symbols", "runs"), ("runs", "lines"),
                                  ("lines", "headings"), ("headings", "symbols")):
            doc, raw = make(actual)
            with self.subTest(key=actual), patch.object(edge, "stable_read", return_value=raw):
                def read(name):
                    return receipt.fetch(
                        "/memory.json", 2, subject=f"提取{name}里的第二项",
                        allow_item=True, allow_document=True,
                    )[0]

                miss = read(requested)
                self.assertFalse(miss["complete"])
                self.assertNotIn("fields", miss)
                self.assertEqual(read(actual)["fields"], {f"/{actual}/1": doc[actual][1]})

    def test_shape_and_size_are_still_checked(self):
        doc, raw = make("headings")
        q = "请取headings中的第二项"
        self.assertIsNone(edge.receipt_array(doc, len(raw) + 1, q))
        self.assertIsNone(edge.receipt_array(dict(doc, complete=False), len(raw), q))
        self.assertIsNone(edge.receipt_array(dict(doc, runs=[]), len(raw), q))


if __name__ == "__main__":
    unittest.main()
