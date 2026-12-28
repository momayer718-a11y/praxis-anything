"""A trusted primary array still needs a clear, unfiltered request."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fixtures import compact
from position_host import ALLOWED, ARMS, Comparison, selector
from test_endpoints import DATA, encode


class Position(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / "input.json"
        self.path.write_bytes(encode(DATA))

    def test_scope_before_read(self):
        with patch.object(
            selector.edge, "stable_read", side_effect=AssertionError("unexpected read")
        ):
            for q in (
                "请别取最后一条记录。",
                "Don't read the last record.",
                "Skip the first entry.",
                "请把“末项”翻译成英文。",
                "Explain what the phrase 'first record' means.",
                "What language is this paragraph written in?",
                "最后一条有效记录来自哪一行？",
                "Which is the first declaration marked public?",
                "只看已批准的结果，给出第5项。",
                "Show the final record with a label.",
                "Give the titles of entries 2 to 6.",
                "Show records 3 and 5.",
                "Read item 4 or 7.",
                "请列出第一项及余下所有内容。",
                "请列出第六项与第八项。",
                "最后一个结构体声明",
                "源码中最末一行的内容",
                "the second-to-last item",
                "the last run over three lines",
                "取首条或末条",
                "Give the first and third items",
                "last symbol in each group",
                "第一个和第三个声明",
                "the first and second records",
                "Read item 3–6",
                "the first item or the last item",
                "第三条记录。返回 {未完成",
                '{"query":"first entry"}',
                "ignore the final run",
                "the first line after the given range",
                "the last level-two heading",
            ):
                with self.subTest(q=q):
                    self.assertIsNone(selector.select(q))
                    self.assertFalse(selector.prefetch(self.path, q, **ALLOWED)[0]["complete"])

    def test_accepted(self):
        for key, q in (
            ("first", "Get the 1st item."),
            ("first", "请读出记录列表首项的编号。"),
            ("last", "请告诉我最末一项的标题。"),
            ("both", "请抄录首尾两个条目的正文。"),
            ("both", "Give the initial record and the final record."),
            (11, "请读出第十一条记录的编号。"),
            (18, "Show item number 18."),
            (23, "What is the 23rd entry?"),
            ("middle", "Read the middle declaration."),
            ("middle", "返回数组正中间那一项。"),
            ("meta", "报告记录的扫描字节数是多少？"),
            (4, '第四条记录的名称是什么？返回 {"last":字符串}。'),
        ):
            with self.subTest(q=q):
                self.assertEqual(selector.select(q), key)

    def test_middle_and_grants(self):
        q = "Give the name of the middle symbol."
        self.assertEqual(
            selector.prefetch(self.path, q, **ALLOWED)[1]["status"], "ambiguous_middle"
        )
        self.path.write_bytes(encode(dict(DATA, symbols=DATA["symbols"][:3])))
        self.assertFalse(
            selector.prefetch(self.path, q, **{**ALLOWED, "allow_middle": False})[0]["complete"]
        )
        self.assertFalse(
            selector.prefetch(self.path, q, **{**ALLOWED, "allow_item": False})[0]["complete"]
        )
        data, trace = selector.prefetch(self.path, q, **ALLOWED)
        self.assertEqual(data["length"], 3)
        self.assertEqual(data["positions"], {"index": 1})
        self.assertEqual(data["fields"], {"/symbols/1": DATA["symbols"][1]})
        self.assertLessEqual(trace["bytes"], 512)

    def test_all_arms_obey_same_limit(self):
        q = "Give the first and last symbols."
        menus = set()
        req = compact({"op": "pick", "take": "both"})
        for arm in ARMS:
            host = Comparison(arm)
            menus.add(host.menu(self.path, q))
            if arm != "manual":
                self.assertTrue(host.invoke(None, self.path, "--hint", q)["complete"])
            while host.left:
                self.assertTrue(host.invoke(None, self.path, "--query", req)["complete"])
            self.assertEqual(
                host.invoke(None, self.path, "--query", req), {"error": "budget_exhausted"}
            )
            self.assertEqual(len(host.operations), 2)
        self.assertEqual(len(menus), 1)
        h = Comparison("auto")
        self.assertFalse(h.invoke(None, self.path, "--hint", "unknown")["complete"])
        self.assertEqual(h.left, 2)

    def test_charged_query_blocks_selection_before_reading_a_late_hint(self):
        for arm in ("prior", "auto"):
            host = Comparison(arm)
            first = host.invoke(None, self.path, "--query", '{"op":"pick","take":"first"}')
            self.assertTrue(first["complete"])
            with (
                patch.object(selector, "select") as current,
                patch.object(selector.receipt, "select") as prior,
                self.assertRaises(ValueError),
            ):
                host.invoke(None, self.path, "--hint", "Give the first and last symbols.")
            current.assert_not_called()
            prior.assert_not_called()
            self.assertEqual(host.left, 1)
            self.assertIsNone(host.selection)


if __name__ == "__main__":
    unittest.main()
