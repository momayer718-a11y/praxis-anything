"""Check named-array scope with valid v2 receipts and real ordinal selection."""
import unittest
from unittest.mock import patch

import route_endpoints as edge
import route_position as position


ROWS = {
    "symbols": {"name": "tree", "kind": "class"},
    "headings": {"title": "简介", "level": 2},
    "runs": {"text": "same", "count": 3},
    "lines": {"text": "text"},
}


def receipt(key):
    doc = {
        "schema_version": 2, "complete": True, "stop_reason": "eof", "output_bytes": 0,
        key: [dict(ROWS[key], line=line) for line in (2, 5, 8)],
    }
    for _ in range(5):
        raw = edge.compact(doc).encode()
        if len(raw) == doc["output_bytes"]:
            return doc, raw
        doc["output_bytes"] = len(raw)
    raise AssertionError("invalid fixture size")


def selected(key, question):
    doc, raw = receipt(key)
    return edge.receipt_array(doc, len(raw), question)


class Scope(unittest.TestCase):
    def test_adjacent_chinese_markers_and_spacing_variants(self):
        for wanted, other, question in (
            ("lines", "runs", "请取LiNeS中第二项"),
            ("runs", "headings", "读取RUNS里第二项"),
            ("headings", "lines", "请看Headings的第二项"),
            ("symbols", "runs", "读取sYmBolS数组中的第二项"),
            ("lines", "symbols", "请取lines列表里的第二项"),
            ("runs", "symbols", "获取runs第二项"),
            ("symbols", "headings", "取symbols  中的第二项"),
            ("headings", "runs", "请取  HEADINGS里的第二项"),
            ("lines", "headings", "取 LINES 数组的第二项"),
        ):
            with self.subTest(question=question):
                self.assertEqual(selected(wanted, question), wanted)
                self.assertIsNone(selected(other, question))

    def test_all_mentions_must_agree_regardless_of_order(self):
        for question in (
            "在symbols中，取lines里的第二项",
            "在LINES列表中，取symbols的第二项",
            "从回执中symbols的第1项起数，取Runs中的第2项。",
            "读取符号列表中headings的第二项",
        ):
            with self.subTest(question=question):
                self.assertIsNone(selected("symbols", question))
        self.assertEqual(selected("symbols", "在symbols中，取SyMbOlS的第二项"), "symbols")

    def test_prefetch_does_not_disclose_a_different_array(self):
        for key, request, mismatch in (
            ("headings", "请取HEADINGS列表的第二项", "请取Symbols列表的第二项"),
            ("lines", "从lines中取第二项", "从RUNS中取第二项"),
            ("runs", "请读取runs里的第二项", "请读取LiNeS里的第二项"),
            ("symbols", '请读第二项。返回 {"lines":整数}', "在symbols中，取lines的第二项"),
        ):
            doc, raw = receipt(key)
            with patch.object(edge, "stable_read", return_value=raw):
                for question, accepted in ((request, True), (mismatch, False)):
                    with self.subTest(key=key, question=question):
                        data, _ = position.prefetch(
                            "/receipt.json", question, allow_document=True, allow_item=True
                        )
                        self.assertIs(data["complete"], accepted)
                        if accepted:
                            self.assertEqual(data["fields"], {f"/{key}/1": doc[key][1]})
                        else:
                            self.assertNotIn("fields", data)

    def test_similar_identifiers_and_answer_keys_do_not_change_the_source(self):
        for identifier in ("myHeadings", "old_runs", "p3lines", "RunsV2", "headings_2", "lines7"):
            with self.subTest(identifier=identifier):
                self.assertEqual(selected("symbols", f"请取{identifier}中的第二项"), "symbols")
        for question in (
            "请取第二项",
            '请取symbols里的第二项。仅返回 JSON {"headings":字符串,"runs":整数}',
            '请取第二项。返回 {"lines列表里的第一项":整数}',
            "Which lines contain the first and last symbols?",
            "Give the names of the symbols and their source lines.",
        ):
            with self.subTest(question=question):
                self.assertEqual(selected("symbols", question), "symbols")

    def test_existing_subjects_and_counting_clauses_remain_scoped(self):
        for expected, zh, en in (
            ("symbols", "声明", "declaration"),
            ("headings", "标题", "heading"),
            ("runs", "连续片段", "segment"),
            ("lines", "切片", "slice"),
        ):
            for question in (
                f"第二个{zh}是什么？",
                f"Read the second {en}.",
                f"从回执中{expected}的第1项起数，读取第2项。",
            ):
                with self.subTest(expected=expected, question=question):
                    self.assertEqual(selected(expected, question), expected)
                    other = "lines" if expected != "lines" else "symbols"
                    self.assertIsNone(selected(other, question))


if __name__ == "__main__":
    unittest.main()
