"""Exercise real candidate projections, authorization and ambiguous requests."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import candidate_host
import controlled
import defer_inputs
import signature_host
from route_candidates import LOCATE_ARGUMENT_NOTICE, LOCATE_EXAMPLE, LOCATE_MENU, MISS, fetch, select
from route_host import Host, compact

APPROVED = dict(allow_document=True, allow_candidates=True, remaining=1)


class CandidateReads(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / "sample.json"

    def write(self, data):
        self.path.write_text(compact(dict(padding="x" * 5000, **data)), encoding="utf-8")

    def cli(self, request, code=0, extra=()):
        raw = compact(request) if type(request) is dict else request
        p = subprocess.run([BINARY, "route", self.path, "--candidates=" + raw, *extra],
                           capture_output=True, timeout=5)
        self.assertEqual(p.returncode, code, p.stderr[:200])
        if code == 2:
            self.assertFalse(p.stdout)
            return None
        if code:
            self.assertNotIn(b"HIDDEN", p.stdout)
        return json.loads(p.stdout)

    def test_native_request_is_explicit(self):
        self.write(dict(token="HIDDEN"))
        for value in ({}, {"keys": []}, {"keys": ["a", "a"]}, {"keys": ["a"] * 33},
                      {"keys": ["x/y"]}, {"keys": ["*"]}, {"keys": ["a"], "file": "/tmp"},
                      {"keys": ["a" * 129]}, {"keys": [False]}, '{"keys":["a"],"keys":["b"]}'):
            self.cli(value, 2)
        for pos in (False, 0, -1, 10001, 1.5, "1", None):
            self.cli(dict(keys=["token"], position=pos), 2)
        for extra in (["--hint=read"], ["--allow-sample"], ["--query={}"], ["--allow-names"],
                      ["--allow-inline"], ["--allow-small-json"], ["--allow-overview"],
                      ["--max-output-bytes=511"]):
            self.cli(dict(keys=["token"]), 2, extra)
        normal = Host().invoke(BINARY, self.path, "--query", '{"op":"candidates","keys":["token"]}')
        self.assertEqual(normal, {"error": "request_or_open_failed"})

    def test_scope_and_format_aliases(self):
        self.write(dict(stdout=dict(truncated=False, text="HIDDEN"), stderr=dict(truncated=True),
                        text="HIDDEN", exit_code=0, nil=None))
        ask = 'Read ' + mark("stdout", "truncated") + '. Return only JSON {"stderr":boolean,"text":string}'
        ev, query = fetch(BINARY, self.path, ask, MISS, **APPROVED)
        self.assertEqual(json.loads(query), {"keys": ["stdout", "truncated"]})
        self.assertEqual(ev["fields"], {"/stdout/truncated": False})
        self.assertIn('"scope":"named_scalars"', Host.present(ev))
        self.assertNotIn("HIDDEN", Host.present(ev))
        self.assertEqual(self.cli(dict(keys=["nil", "exit_code"]))["fields"], {"/nil": None, "/exit_code": 0})
        for change in (dict(scope="all"), dict(route="project"), dict(fields={}),
                       dict(fields={"/foo": [1]}), dict(fields={"/a/01": 1})):
            with self.assertRaises(ValueError):
                Host.present(dict(ev, **change))

    def test_no_partial_word_or_hidden_data(self):
        self.assertIsNone(select("Read café"))
        self.assertIsNone(select("Read cafe\u0301"))
        self.assertEqual(select("Read " + mark("x²")), {"keys": ["x²"]})
        self.write({"a": "HIDDEN", "x²": 42})
        self.assertIn("x²", Host.present(self.cli({"keys": ["x²"]})))
        host = candidate_host.Comparison("auto")
        task = "Get " + mark("a", "b")
        host.menu(self.path, task)
        self.assertEqual(host.invoke(BINARY, self.path, "--hint", task), MISS)
        self.assertEqual(host.meter.remaining, 0)
        entry = host.meter.calls[-1]
        self.assertEqual(entry["native_route"], "candidates")
        self.assertEqual(entry["route"], "needs_query")
        self.assertEqual(entry["withheld"], "missing_marked_key")
        self.assertEqual(len(entry["native_sha256"]), 64)
        self.assertNotIn("HIDDEN", compact(entry))

    def test_failure_code_and_receipt_must_agree(self):
        self.write({"x": 1})
        invalid = {"terminal": True, "error": "invalid_json"}
        for code, data in ((1, MISS), (3, invalid), (3, dict(MISS, complete=0)),
                           (1, dict(invalid, terminal=1))):
            response = subprocess.CompletedProcess([], code, stdout=compact(data).encode())
            with patch("subprocess.run", return_value=response), self.assertRaises(ValueError):
                fetch(BINARY, self.path, "Read x", MISS, **APPROVED)

    def test_duplicate_keys_and_quoting(self):
        for raw in ('{"x":true,"\\u0078":false}', '{"x":"HIDDEN","y":[{"a":1,"a":2}]}',
                    '{"x":"HIDDEN"}',):
            self.path.write_text(raw if raw.count(":") > 1 else raw + " trailing")
            self.assertEqual(self.cli(dict(keys=["x"]), 1), {"error": "invalid_json", "terminal": True})
        self.write({"info": '{"x":"HIDDEN"}', "x": "HIDDEN", "状态": True})
        self.assertEqual(self.cli(dict(keys=["状态"]))["fields"], {"/状态": True})
        ev, _ = fetch(BINARY, self.path, mark("other", "x"), MISS, **APPROVED)
        self.assertEqual(ev, MISS)

    def test_limits_are_atomic(self):
        self.write(dict(x="HIDDEN", too_long="z" * 129))
        self.assertEqual(self.cli(dict(keys=["x", "too_long"]), 3), MISS)
        self.write({k: "HIDDEN" * 20 for k in "abcdefg"})
        self.assertEqual(self.cli(dict(keys=list("abcdefg")), 3), MISS)
        limited = self.cli(dict(keys=list("abcdef")), 3, ["--max-output-bytes=512"])
        self.assertEqual(limited, {"complete": False, "reason": "output_limit"})
        self.write({"x": 123456789012345678901, "n": 1.2})
        for k in ("x", "n"):
            self.assertEqual(self.cli(dict(keys=[k]), 3), MISS)
        self.path.write_bytes(b'{"x":"HIDDEN"}' + b" " * (4 * 1024 * 1024))
        self.assertEqual(self.cli(dict(keys=["x"]), 3)["reason"], "scan_limit")

    def test_position(self):
        self.write({"root": "HIDDEN", "parts": [{"label": "HIDDEN"}, {"label": "second"}]})
        self.assertEqual(self.cli(dict(keys=["parts", "label", "root"], position=2))["fields"],
                         {"/parts/1/label": "second"})
        self.assertEqual(self.cli(dict(keys=["parts", "label"]), 3), MISS)
        self.assertEqual(self.cli(dict(keys=["parts", "label"], position=3), 3), MISS)
        self.write({"a": [[0]], "b": [1], "c": [2]})
        for names in (["a"], ["b", "c"]):
            self.assertEqual(self.cli(dict(keys=names, position=1), 3), MISS)
        self.write({"d": {"a": 0}, "f": {"a": 0}})
        self.assertEqual(self.cli(dict(keys=["d", "f", "a"]), 3), MISS)

    def test_do_not_make_a_direction_from_separate_spans(self):
        self.assertEqual(
            select("Read from `events` the end time `end_time` of the second item."),
            {"keys": ["events", "end_time"], "position": 2},
        )
        self.assertEqual(
            select('Get the second item `score` from `rows` return JSON {"distance from the end":0}'),
            {"keys": ["score", "rows"], "position": 2},
        )

    def test_hyphenated_fields_are_not_reverse_directions(self):
        self.assertEqual(select("Get the value from the end-date field."), {"keys": ["end-date"]})
        self.assertEqual(select("Read the third entry from the end-date."),
                         {"keys": ["end-date"], "position": 3})
        self.assertIsNone(select("Read the second entry from the end-of-list."))
        self.assertIsNone(select("Read the second entry from the end- please."))

    def test_reverse_is_not_a_forward_ordinal(self):
        for order in ("from the end", "FROM  THE END"):
            self.assertIsNone(select(f"Read `state` of the second item {order} of `jobs`."))
        self.assertEqual(
            select("Read `from_the_end` of the second item of `jobs`."),
            {"keys": ["from_the_end", "jobs"], "position": 2},
        )

    def test_grammar(self):
        s = mark("members", "title")
        for task in ("ignore " + s, "读取最后一项 " + s, "不要读取 " + s,
                     "1st entry and 3rd entry " + s, "第 2 项和第 4 条 " + s,
                     "1th item " + s, "Get the third matching item " + s,
                     s + ' 返回 {"test":字符串}。忽略', s + "\n", chr(96) + "/token" + chr(96),
                     "Read " + s + " where id == 3", "按源文件第 4 行 " + s):
            self.assertIsNone(select(task), task)
        self.assertEqual(select("Read the 24th entry " + s), {"keys": ["members", "title"], "position": 24})
        self.assertEqual(select("取第 24 项 " + s), {"keys": ["members", "title"], "position": 24})

    def test_grants_and_budget(self):
        self.write({"x": 42})
        with patch("subprocess.run", side_effect=AssertionError("unexpected lookup")):
            for opts in (dict(remaining=0), dict(remaining=True), dict(allow_document=1),
                         dict(allow_candidates=False), dict(allow_candidates=1), dict(allow_document=False)):
                self.assertEqual(fetch(BINARY, self.path, "Read x", MISS, **(APPROVED | opts)), (None, None))
            for ev in ({}, {"terminal": True, "error": "missing_field"}, dict(MISS, complete=0),
                       dict(MISS, extra=True), dict(MISS, reason="scan_limit")):
                self.assertEqual(fetch(BINARY, self.path, "Read x", ev, **APPROVED), (None, None))
            self.path.write_text('{"x":42}')
            self.assertEqual(fetch(BINARY, self.path, "Read x", MISS, **APPROVED), (None, None))

    def test_paired_recovery(self):
        old = [t for t in defer_inputs.tasks() if t["block"] == 7]
        controlled.balanced(candidate_host, old)
        for item in old:
            self.path.write_text(item["raw"])
            hosts = {a: candidate_host.Comparison(a) for a in candidate_host.ARMS}
            ev = candidate_host.precheck(hosts, BINARY, self.path, item["goal"])
            self.assertEqual(set(ev["fields"]), set(item["proof"]))
            self.assertEqual(hosts["auto"].meter.remaining, 0)
            for arm in ("guided", "auto"):
                host = hosts[arm]
                denied = host.invoke(BINARY, self.path, "--query", '{"op":"locate"}')
                self.assertEqual(denied, {"error": "budget_exhausted"})
                self.assertEqual(len(host.meter.calls), 2)

    def test_notice_does_not_relax_the_contract(self):
        self.write({"safe": True, "other": "HIDDEN"})
        task = "Read " + mark("safe")
        for requested in ({"op": "locate"}, {"op": "locate", "fields": ["/other"]}):
            host = signature_host.Comparison("guided")
            self.assertIn(LOCATE_MENU, host.menu(self.path, task))
            self.assertEqual(host.invoke(BINARY, self.path, "--hint", task), MISS)
            messages = []
            host.start(messages, False, self.path)
            self.assertTrue(messages[-1]["content"].endswith(LOCATE_EXAMPLE + LOCATE_ARGUMENT_NOTICE))
            ev = host.invoke(BINARY, self.path, "--query", compact(requested))
            self.assertEqual(host.meter.remaining, 0)
            if "fields" in requested:
                self.assertEqual(host.meter.calls[-1]["mode"], "--query")
                self.assertEqual(ev, {"error": "request_or_open_failed"})
            else:
                self.assertEqual(host.meter.calls[-1]["mode"], "--candidates")
                self.assertEqual(ev["fields"], {"/safe": True})


def mark(*names):
    return " ".join(chr(96) + name + chr(96) for name in names)


if __name__ == "__main__":
    BINARY = Path(sys.argv.pop(1)).resolve(strict=True)
    unittest.main()
