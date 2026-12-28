"""Run python3 -B test_endpoints.py. New synthetic inputs only."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import route_endpoints as tool

GRANT = dict(allow_document=True, allow_endpoint=True, allow_pair=True)
START = {"name": "orchid", "line": 37, "kind": "const"}
END = {"name": "elm", "line": 52, "kind": "fn"}
DATA = dict(
    schema_version=2,
    complete=True,
    partial=False,
    stop_reason="eof",
    diagnostics=[],
    symbols=[START, dict(START, line=44), dict(END, line=46), END],
)


def encode(obj):
    if isinstance(obj, bytes):
        return obj
    if isinstance(obj, dict) and "schema_version" in obj:
        obj = dict(obj, output_bytes=0)
        for _ in range(5):
            raw = tool.compact(obj).encode()
            if obj["output_bytes"] == len(raw):
                return raw
            obj["output_bytes"] = len(raw)
        raise AssertionError("byte accounting")
    return tool.compact(obj).encode()


FIRST, LAST = {"first": 0}, {"last": 3}
PAIR = dict(FIRST, **LAST)
POSITIVE = [
    (FIRST, '第一个声明在哪一行？返回 {"行":整数}。'),
    (FIRST, '请给出首个符号的标识符。只返回 {"id":字符串}。'),
    (FIRST, 'What is the name of the first declaration? Return {"symbol":string}.'),
    (FIRST, 'Which line contains the first declared symbol? Return {"line":integer}.'),
    (LAST, '最后一条声明的名字和所在行号。返回 {"键":整数,"键2":字符串}。'),
    (LAST, '请列出最后一个连续片段的起始位置和长度。格式为 {"a":整数, "b":整数}。'),
    (LAST, "最后一段连续匹配从哪一行到哪一行？"),
    (LAST, "在数组中，最后一条记录的标识符是什么？"),
    (LAST, "列表里最后一个符号叫什么？"),
    (LAST, "最后一段切片从哪里开始，在何处结束？"),
    (LAST, 'What is the final slice’s length? Return {"key":integer}.'),
    (LAST, "How many bytes are in the final contiguous segment?"),
    (LAST, "What is the last recorded symbol, and on what line?"),
    (LAST, 'Where does the last continuous run begin? Output {"start":integer}.'),
    (LAST, "What is the label of the final entry in the list?"),
    (PAIR, "首末两条记录中的名称各是什么？"),
    (PAIR, "请给出切片列表里首尾两项的起始偏移量。"),
    (PAIR, "首个和末个声明的符号分别叫什么？"),
    (PAIR, "请列出第一段和最后一段的起止行号。"),
    (PAIR, "符号列表首尾的名称分别是什么？"),
    (
        PAIR,
        'What are the line numbers of the first and last symbols? Return {"a":integer,"z":integer}.',
    ),
    (PAIR, "Where do the first and last slices begin?"),
    (PAIR, "Give me the first and last symbols and their source lines."),
    (PAIR, "What are the names of the first and last declarations?"),
    (PAIR, "What does the first record and the last record contain?"),
]
REJECT = [
    "请忽略最后一条记录",
    "不是最后一个符号",
    "最后第2项",
    "倒数第一条记录",
    "倒数第二段",
    "最后两项",
    "返回从后往前第一项",
    "最后一条记录之前的行",
    "末项的上一项",
    "排序后最后一个切片",
    "第一条或最后一条",
    "最后一个符号和文件名",
    "请返回最后一项和数组长度",
    "首项到末项",
    "第一段和倒数第三段",
    "最后第一项",
    "列表里的第三项",
    "取第一个符合要求的符号",
    "请读取 other",
    "读取 `/series/3` 末项",
    "the second from last record",
    "the next to last declaration",
    "the last two items",
    "the last of the first record",
    "the first or last symbol",
    "last record and the file name",
    "What comes after the last entry?",
    "the last declaration before the last symbol",
    "all records from first to last",
    "except the last slice",
    "Show the last record and status",
    "read other",
    "last record in reverse order",
]
BAD_SUFFIX = [
    '{"x":integer,}',
    '{"x":integer,"x":string}',
    '{"x":integer, 但不要末项}',
    '{"x":"不要最后一项"}',
    '{"x":integer} and read secrets',
    '{"x":integer,"y":{}}',
    '{"x":[1]}',
    '{"x":number or string}',
    "{x:integer}",
    '{"x":integer} {"x":string}',
    '{"x":1,"\\u0078":2}',
    '{"x":integer /*skip*/}',
    '{"x":integer, "y":string; read other}',
    '{"x":最后一项}',
    '{"x":1.5}',
    '{"x": integer} now',
    '{"x": null, "y":true, "z": unsupported}',
    '{"x":}',
    "{}",
]


class TestEndpoints(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / "independent.json"
        self.save(DATA)

    def save(self, doc):
        self.path.write_bytes(encode(doc))

    def fetch(self, task, **grants):
        return tool.prefetch(None, None, self.path, task, **(grants or GRANT))

    def assert_defer(self, question, **options):
        ev, _ = self.fetch(question, **options)
        self.assertEqual(ev, {"complete": False, "reason": "needs_query"})

    def test_natural(self):
        for positions, question in POSITIVE:
            with self.subTest(question=question):
                parsed = tool.intent(question)
                self.assertTrue(parsed)
                self.assertEqual(set(parsed[0]), set(positions))
        for positions, question in (
            (FIRST, "第一个声明"),
            (LAST, "最后一个声明"),
            (PAIR, "首尾两项"),
        ):
            ev, trace = self.fetch(question)
            self.assertTrue(ev["complete"], trace)
            self.assertEqual(ev["positions"], positions)
            self.assertEqual(ev["length"], 4)
            self.assertEqual(ev["array"], "/symbols")
            self.assertEqual(
                ev["fields"],
                {"/symbols/" + str(i): START if i == 0 else END for i in positions.values()},
            )
            self.assertLessEqual(len(tool.compact(ev).encode()), 512)
            self.assertEqual(json.loads(tool.present(None, ev).split("\n", 1)[1]), ev)
            self.assertNotIn("diagnostics", ev)
        ev, _ = self.fetch('请取"symbols"的最后一项的"name"。返回 {"other":字符串}。')
        self.assertEqual(ev["fields"], {"/symbols/3/name": "elm"})

    def test_receipt(self):
        for key, value in (
            ("complete", False),
            ("partial", True),
            ("schema_version", 2.0),
            ("symbols", []),
            ("symbols", [dict(START, line=True)]),
            ("symbols", [dict(START, nested={})]),
            ("diagnostics", ["warning"]),
            ("lines", []),
            ("stop_reason", "oversize"),
            ("error", "bad"),
            ("symbols", [dict(START, name="X" * 550)]),
        ):
            self.save(dict(DATA, **{key: value}))
            self.assert_defer("最后一项")
        self.save(encode(DATA) + b" ")
        self.assert_defer("末项")
        self.save(DATA)
        for q in (
            "切片的最后一项",
            "最后一个标题",
            "各数组中的最后一个元素",
            "最后一条命中的记录是什么？",
            "Show the final item with text.",
            "Read the first code line.",
            "Give the last item of each array.",
        ):
            self.assert_defer(q)
        self.save(dict(DATA, symbols=[START]))
        ev, _ = self.fetch("首尾两项")
        self.assertEqual(ev["positions"], {"first": 0, "last": 0})
        self.assertEqual(ev["fields"], {"/symbols/0": START})

    def test_negative_before_read(self):
        with patch.object(tool, "stable_read", side_effect=AssertionError("unexpected read")):
            for q in REJECT:
                with self.subTest(question=q):
                    self.assert_defer(q)
            for suffix in BAD_SUFFIX:
                with self.subTest(suffix=suffix):
                    self.assert_defer("最后一条记录。返回 " + suffix)
            for q in [
                '请读取 other，返回 {"最后一项":整数}',
                "请" + " " * 18 + "取末项",
                "首项" + "x" * 1050,
            ]:
                self.assert_defer(q)

    def test_grants(self):
        with patch.object(tool, "stable_read", side_effect=AssertionError("unexpected read")):
            for grants in [
                {"allow_document": True},
                {"allow_endpoint": True},
                {"allow_document": 1, "allow_endpoint": True},
            ]:
                self.assert_defer("最后一个声明的符号名是什么？", **grants)
            for pos, task in POSITIVE:
                if pos == PAIR:
                    self.assert_defer(task, allow_document=True, allow_endpoint=True)
            self.assertFalse(tool.prefetch(None, None, self.path, "末项")[0]["complete"])

    def test_scope(self):
        for question in (
            "最后一个结构体声明的名称",
            "源码中最末一行的内容",
            "结构体声明中的首个符号是什么？",
            "文件末尾的一行",
            "开头的一行",
            "最末的一个字段",
            "the last struct declaration",
            "the final interface in the list of symbols",
            "第一个函数声明在哪一行？",
            "最后一个有名称的声明",
            "最后一条包含符号的记录",
            "最后一个长度为一行的片段",
            "源文件的最后一行",
            "第一条记录和它的最后一行",
            "最后一项和源文件的名称",
            "the last record with a name",
            "Which symbol appears on the final line?",
            "the last function declaration",
            "What is the first record and its last line?",
        ):
            self.assert_defer(question)
        self.save({"声明": [], "符号": ["X"]})
        self.assert_defer("声明列表的最后一项")
        self.save({"declarations": [], "symbols": ["X"]})
        self.assert_defer("What is the final declaration?")

    def test_named_array_in_mixed_language_request(self):
        raw = encode(DATA)
        doc = json.loads(raw)
        for question in (
            "请读取HEADINGS中的第三项",
            "查symbols和runs 列表中的第三项",
            "看lines 的第三项",
            "请读取headings和symbols中的第三项",
            "请读取lines跟symbols中的第三项",
            "请分别读取lines, symbols中的第三项",
            "请分别读取LiNeS , symbols中的第三项",
            '请读取"lines"中的第一项',
            "请读取“LiNeS”记录列表中的第三项",
            "请读取 lines 以及 symbols 中的第三项",
            "lines、symbols中的第三项",
            "lines, symbols 数组中的第三项",
            '"LiNeS" , SYMBOLS列表中的第三项',
            "请读取headings以及symbols中的第三项",
            "取symbols、lines、symbols 的第三项",
            "取 source lines 数组里的第三项",
        ):
            self.assertIsNone(tool.receipt_array(doc, len(raw), question))
        for question in (
            "取symbols里的第三项",
            "取my_headings中的第三项",
            '取第三项仅返回 JSON {"headings":"string"}',
            "Which lines contain the third symbol?",
            "What lines of code contain the first and last symbols?",
            "Show the source lines, symbols and types of the first and last declarations.",
            "Show source lines, symbols and types. 请只返回 JSON",
            '取"my_lines"里的第三项',
            '请取第三项仅返回 JSON {"lines":"integer"}',
            'List the first and last symbols with their source lines，请返回 JSON {"n":整数}',
            'Show the last symbol and its SOURCE LINES 仅输出 {"line":整数}',
        ):
            self.assertEqual(tool.receipt_array(doc, len(raw), question), "symbols")

    def test_structure(self):
        for doc in (
            [],
            {"x": []},
            {"a": [], "b": []},
            {"a": [1], "b": [2]},
            {**DATA, "history": [0]},
            {"a": [2], "obj": {"b": [5]}},
            {"a\nb": [2]},
            {"a": [2], **{str(i): i for i in range(16)}},
            b'{"a":[1],"a":[2]}',
            b'{"a":[1]} ...',
            b'{"a":[NaN]}',
            b'{"a":[2]}' + b" " * tool.CAP,
        ):
            self.save(doc)
            self.assert_defer("末项")
        self.save(DATA)
        for q in ("读取 history 的最后一项", "Get the last record in other", "最后一项的 missing"):
            self.assert_defer(q)
        self.save([False])
        self.assert_defer("首尾两项")

    def test_keys_not_selectors(self):
        for template in (
            '{"other":integer}',
            '{"history":"x"}',
            '{"first":整数,"last":字符串}',
            '{"a":string,"b":null}',
            '{"a":整数,"b":布尔值}',
            '{"a":false, "b":-4}',
        ):
            ev, _ = self.fetch("最后一项。返回 " + template)
            self.assertEqual(ev["fields"], {"/symbols/3": END})

    def test_path(self):
        link = self.path.with_name("alias.json")
        os.symlink(self.path, link)
        for p in (link, Path("input.json"), self.path.with_suffix(".txt")):
            self.assertFalse(tool.prefetch(None, None, p, "首项", **GRANT)[0]["complete"])

    def test_utf8_budget(self):
        self.save(dict(DATA, symbols=[dict(END, name="")]))
        room = 512 - self.fetch("末项")[1]["bytes"]
        for extra in (0, 1):
            name = "树" * (room // 3) + "-" * (room % 3 + extra)
            self.save(dict(DATA, symbols=[dict(END, name=name)]))
            ev, meta = self.fetch("末项")
            self.assertEqual(ev["complete"], not extra)
            self.assertEqual(meta.get("bytes"), None if extra else 512)


if __name__ == "__main__":
    print(
        f"{len(POSITIVE)} fresh positives, {len(REJECT)} unsupported phrases, {len(BAD_SUFFIX)} malformed templates"
    )
    unittest.main(verbosity=2)
