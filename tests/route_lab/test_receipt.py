"""Synthetic contract and counterbalance checks for mixed receipt selection."""

import itertools
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mixed_host import ARMS, Comparison, GRANTS, receipts, schedule
from test_endpoints import DATA, encode
from route_claims import conflicts


class ScalarEvidence(unittest.TestCase):
    def test_root_scalar_is_typed_and_distinct_from_the_empty_key(self):
        for expected, wrong in (("007", "7"), (None, "null"), (0, False), (True, 1)):
            receipt = dict(route="project", complete=True, fields={"": expected})
            with self.subTest(expected=expected):
                self.assertEqual(conflicts(receipt, {"id": expected}, {"id": ""}), [])
                self.assertEqual(conflicts(receipt, {"id": wrong}, {"id": ""}), ["id"])
                self.assertEqual(conflicts(receipt, {}, {"id": ""}), ["id"])
                self.assertIsNone(conflicts(receipt, {}, {"id": "/"}))

    def test_unavailable_or_non_scalar_proof(self):
        for fields in ({"": []}, {"": {}}, {"/": 3}, {"count": 4}):
            proof = dict(route="project", complete=True, fields=fields)
            self.assertIsNone(conflicts(proof, {}, {"value": ""}))
            self.assertIsNone(conflicts(proof, {}, {"size": "count"}))
        self.assertIsNone(conflicts(dict(complete=False, fields={"": 7}), {}, {"id": ""}))


class Mixed(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / "input.json"
        self.path.write_bytes(encode(DATA))

    def test_selection(self):
        for take, text in [
            ("first", "请取第一项"),
            ("last", "最后一个声明在哪一行？"),
            ("both", "Which lines contain the first and last symbols?"),
            (2, '第二条记录的名称是什么？返回 {"last":字符串}。'),
            (3, 'What is the name of the third declaration? Return {"first":string}.'),
            (12, "Where does the 12th item appear?"),
            (3, "Read the third entry from the end-date."),
            ("meta", '报告扫描了多少字节？返回 {"最后一个":整数}。'),
            ("meta", "What is the stop reason?"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(receipts.select(text), take)
        for text in [
            "第二个函数是什么",
            "the 2nd function declaration",
            "最后一个结构体声明的名称",
            "源码中最末一行的内容",
            "倒数第三个片段",
            "第一个和最后一个变量",
            "各组首项",
            "第三个片段和停止原因",
            "最后一条匹配到的记录",
            "请取第三个非空条目",
            "最后一个包含符号的记录",
            "第3条或第4条",
            "Show the 3rd entry and last symbol.",
            "first function",
            "the third symbol with a name",
            "second to last record",
            "Get the second symbol from the end.",
            "Read the second entry from the end-of-list.",
            "Read the second entry from the end- please.",
            "Get the 3rd symbol FROM  THE END.",
            "the last source line",
            "first byte",
            "the 11st item",
            "the first item of each group",
            '返回 {"最后一项":整数}',
            '末项。返回 {"\\xx":整数}',
            "x" * 1050,
            None,
            1,
        ]:
            with self.subTest(text=text):
                self.assertIsNone(receipts.select(text))

    def test_grants_and_selectors(self):
        with patch.object(
            receipts.edge, "stable_read", side_effect=AssertionError("unexpected read")
        ):
            for t in [True, 1.0, -1, 0, 10000, None, {}, ["last"], "all", "../"]:
                self.assertFalse(receipts.fetch(self.path, t, **GRANTS)[0]["complete"])
            for take, grant in [
                ("first", "allow_item"),
                (1, "allow_document"),
                ("both", "allow_pair"),
                ("meta", "allow_metadata"),
            ]:
                for value in (False, 1, None):
                    self.assertFalse(
                        receipts.fetch(self.path, take, **{**GRANTS, grant: value})[0]["complete"]
                    )
            self.assertFalse(receipts.prefetch(self.path, "末项")[0]["complete"])
            self.assertFalse(
                receipts.prefetch(self.path, "最后一个结构体声明的名称", **GRANTS)[0]["complete"]
            )
            self.assertFalse(
                receipts.prefetch(self.path, "源码中最末一行的内容", **GRANTS)[0]["complete"]
            )

    def test_selected_data(self):
        for t, pos in [
            ("first", {"first": 0}),
            ("last", {"last": 3}),
            ("both", {"first": 0, "last": 3}),
            (2, {"index": 1}),
        ]:
            ev, trace = receipts.fetch(self.path, t, **GRANTS)
            self.assertEqual(ev["positions"], pos)
            self.assertEqual(ev["length"], 4)
            self.assertEqual(ev["array"], "/symbols")
            self.assertEqual(
                ev["fields"], {f"/symbols/{i}": DATA["symbols"][i] for i in pos.values()}
            )
            self.assertEqual(json.loads(receipts.present(None, ev).split("\n", 1)[1]), ev)
            self.assertLessEqual(trace["bytes"], 512)
            self.assertEqual(trace["scanned"], self.path.stat().st_size)
        ev, trace = receipts.fetch(self.path, "meta", **GRANTS)
        self.assertEqual(ev["fields"]["/stop_reason"], "eof")
        self.assertNotIn("/symbols", ev["fields"])
        self.assertNotIn("/diagnostics", ev["fields"])
        self.assertEqual(receipts.fetch(self.path, 5, **GRANTS)[1]["status"], "out_of_range")
        self.assertFalse(receipts.prefetch(self.path, "切片最后一项", **GRANTS)[0]["complete"])
        self.path.write_bytes(
            encode(dict(DATA, symbols=[dict(DATA["symbols"][0], name="星" * 200)]))
        )
        self.assertEqual(receipts.fetch(self.path, "both", **GRANTS)[1]["status"], "output_limit")

    def test_invalid_receipts(self):
        for bad in [
            dict(DATA, partial=True),
            dict(DATA, complete=False),
            dict(DATA, diagnostics=["e"]),
            dict(DATA, lines=[]),
            dict(DATA, symbols=[]),
            dict(DATA, error="failure"),
            dict(DATA, symbols=[dict(DATA["symbols"][0], line=True)]),
            b'{"a":1,"a":2}',
            b"{",
            b"\xff",
        ]:
            self.path.write_bytes(encode(bad))
            for take in ("meta", "both", 1):
                ev, _ = receipts.fetch(self.path, take, **GRANTS)
                self.assertEqual(ev, dict(complete=False, reason="needs_query"))

    def test_equal_access(self):
        agents = [Comparison(a) for a in ARMS]
        question = "第三个声明叫什么？"
        self.assertEqual(len({a.menu(self.path, question) for a in agents}), 1)
        for take in ("first", "last", "both", 3, "meta"):
            req = json.dumps(dict(op="pick", take=take))
            expected = receipts.fetch(self.path, take, **GRANTS)[0]
            for a in agents:
                self.assertEqual(a.invoke(None, self.path, "--query", req), expected)
        for request in [
            '{"op":"pick","take":true}',
            '{"op":"pick","take":"last","file":"x"}',
            '{"op":"pick","take":["last"]}',
            '{"op":"pick"}',
        ]:
            self.assertIn("error", agents[0].invoke(None, self.path, "--query", request))
        self.assertEqual(
            agents[-1].invoke(None, self.path, "--hint", question)["positions"], {"index": 2}
        )
        self.assertEqual(
            agents[1].invoke(None, self.path, "--hint", question)["positions"],
            {"first": 0, "last": 3},
        )
        self.assertIsNone(
            agents[-1].present(agents[-1].invoke(None, self.path, "--hint", "unknown"))
        )

    def test_balanced_order(self):
        for mirror in (False, True):
            slots, adjacent = Counter(), Counter()
            for k in range(1, 5):
                plan = list(schedule(range(24), k, mirror))
                for i in range(0, 96, 4):
                    self.assertEqual(len({q for q, a in plan[i : i + 4]}), 1)
                    arms = [a for _, a in plan[i : i + 4]]
                    self.assertEqual(set(arms), set(ARMS))
                    q = plan[i][0]
                    slots.update((q, j, a) for j, a in enumerate(arms))
                    adjacent.update((q, a, b) for a, b in itertools.pairwise(arms))
            self.assertEqual(slots, Counter(itertools.product(range(24), range(4), ARMS)))
            self.assertEqual(
                adjacent,
                Counter((i, a, b) for i in range(24) for a, b in itertools.permutations(ARMS, 2)),
            )


if __name__ == "__main__":
    unittest.main()
