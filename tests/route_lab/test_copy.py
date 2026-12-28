"""Contract and failure checks for literal completion and field-name handoff."""

import copy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from bench import parse
from copy_study import execute, route_copy
from fixtures import compact
from route_host import Host
from strict_study import route_brief


def items():
    return {
        "route": "receipt_items",
        "complete": True,
        "array": "/runs",
        "length": 9,
        "positions": {"last": 8},
        "fields": {"/runs/8": {"text": "  fn foo() {\n", "count": 7, "line": 7}},
    }


class CopyTests(unittest.TestCase):
    question = '抄录最后一项的行号和文本。仅返回 JSON {"row":整数,"code":字符串}。'

    def test_multi_field_window_keeps_general_reader(self):
        ev = items()
        for grant in (False, None, 1):
            self.assertIsNone(route_copy.guarded(self.question, ev, approved_copy=grant))
        self.assertIsNotNone(route_copy.guarded(self.question, ev, approved_copy=True))
        ev.update(route="receipt_window", scope="selected_rows")
        self.assertIsNotNone(route_copy.variants(self.question, ev, approved_copy=True))
        self.assertIsNone(route_copy.guarded(self.question, ev, approved_copy=True))
        question = '抄录最后一项的原文。仅返回 JSON {"code":字符串}。'
        self.assertIsNotNone(route_copy.guarded(question, ev, approved_copy=True))

    def test_explicit_approval(self):
        self.assertIsNone(route_copy.variants(self.question, items()))
        self.assertIsNone(route_copy.variants(self.question, items(), approved_copy=1))

    def test_surrogate_is_not_a_candidate(self):
        evidence = items()
        evidence["fields"]["/runs/8"]["text"] = "\ud800"
        self.assertIsNone(route_copy.visible(evidence))
        self.assertIsNone(route_copy.variants(self.question, evidence, approved_copy=True))
        self.assertIsNone(route_copy.layout(r'Only return JSON {"\ud800":string}'))
        self.assertIsNone(route_copy.layout('Only return JSON {"\ud800":string}'))

    def test_json_escaping_preserves_types_and_exclusions(self):
        fields = {"内容": "字符串", "次数": "Int", "命中": "布尔值"}
        for ascii_only in (False, True):
            request = "仅返回 JSON " + json.dumps(fields, ensure_ascii=ascii_only)
            self.assertEqual(
                list(route_copy.layout(request).items()),
                [("内容", str), ("次数", int), ("命中", bool)],
            )
            self.assertIsNone(route_copy.guarded(request, items()))
        for body in (r'{"x":"\uZZZZ"}', r'{"x":"st\u0072ing","x":"int"}', r'{"op":"\u0069nt"}'):
            self.assertIsNone(route_copy.layout("仅返回 JSON " + body))

    def test_bad_schema(self):
        for fmt in (
            '{"n":integer,"n":integer}',
            '{"x":1}',
            '{"x":"7"}',
            '{"op":string}',
            '{"a":string,"b":string,"c":string,"d":string}',
            '{"nested":{"x":int}}',
            '{"value":string} or {"x":int}',
            '{"value":int} plus explanation',
        ):
            self.assertIsNone(route_copy.layout("Only return JSON " + fmt), fmt)

    def test_all_combinations_and_abstention(self):
        goal = 'Give the values. Return JSON {"a":integer,"b":integer}.'
        ev = items()
        ev["fields"]["/runs/8"]["count"] = 3
        _, _, _, choices = route_copy.variants(goal, ev, approved_copy=True)
        self.assertEqual(choices[0], {})
        self.assertEqual(
            {tuple(v.values()) for v in choices[1:]}, {(3, 3), (3, 7), (7, 3), (7, 7)}
        )

    def test_reference_path_is_preserved(self):
        ev = items()
        _, fields, paths, choices = route_copy.variants(
            self.question, ev, approved_copy=True, references=True
        )
        self.assertEqual(paths["line"], "/runs/8/line")
        self.assertEqual(paths["count"], "/runs/8/count")
        for key in ("count", "line"):
            answer = {"row": key, "code": "text"}
            self.assertIn(answer, choices)
            self.assertEqual(route_copy.resolve(answer, fields)["code"], "  fn foo() {\n")

    def test_same_value_wrong_source_fails(self):
        class Stub:
            def run(self, messages):
                text = '{"row":"count","code":"text"}'
                return text, {"input": 1, "output": 1, "model_ms": 0, "reply": text}

        ev = items()
        doc = {"runs": [ev["fields"]["/runs/8"]] * 9}
        item = {
            "raw": compact(doc),
            "goal": self.question,
            "expected": {"row": 7, "code": "  fn foo() {\n"},
            "proof": ["/runs/8/line", "/runs/8/text"],
            "requires_last": True,
            "kind": "mock",
            "block": 1,
            "sha256": "unused",
        }
        opts = SimpleNamespace(bank="mock", order=1, mirror=False, binary=Path("/unused"))
        with (
            TemporaryDirectory() as tmp,
            patch("copy_study.strict_study.Comparison.invoke", return_value=ev),
        ):
            path = Path(tmp) / "receipt.json"
            path.write_text(item["raw"])
            row = execute(item, path, "reference", opts, None, Stub())
        self.assertTrue(row["value_only"])
        self.assertFalse(row["source_correct"])
        self.assertFalse(row["strict_passed"])

    def test_evidence_is_not_modified(self):
        ev = items()
        saved = copy.deepcopy(ev)
        text = route_brief.present(Host(), ev)
        self.assertIn(compact(ev["fields"]["/runs/8"]), text)
        self.assertIn("第9项", text)
        self.assertEqual(ev, saved)

    def test_reject_corrupt_scope(self):
        for changes in (
            {"complete": False},
            {"length": True},
            {"length": 8},
            {"array": "/bad"},
            {"positions": {"last": 7}},
            {"positions": {"index": -1}},
            {"fields": {"/runs/8": {"text": "", "count": False, "line": 7}}},
            {"fields": {"/runs/8": {"text": "", "count": 5}}},
        ):
            self.assertIsNone(
                route_copy.variants(self.question, dict(items(), **changes), approved_copy=True)
            )
        ev = dict(items(), route="receipt_window", scope="unknown")
        self.assertIsNone(route_copy.variants(self.question, ev, approved_copy=True))
        with self.assertRaises(ValueError):
            route_brief.present(Host(), ev)

    def test_window_has_positions_and_metadata(self):
        ev = dict(items(), route="receipt_window", scope="selected_rows")
        del ev["positions"]
        ev["fields"]["/bytes_scanned"] = 56
        ev["fields"]["/runs/4"] = {"text": " x", "count": 1, "line": 6}
        label, values, paths = route_copy.visible(ev)
        self.assertIn("middle=5", label)
        self.assertIn("last=9", label)
        self.assertEqual(paths["middle.line"], "/runs/4/line")
        self.assertEqual(values["last.text"], "  fn foo() {\n")
        self.assertEqual(values["bytes_scanned"], 56)
        self.assertIn(compact(ev["fields"]["/runs/4"]), route_brief.present(Host(), ev))

    def test_only_actual_fields_are_candidates(self):
        ev = {"route": "receipt_metadata", "complete": True, "fields": {"/bytes_scanned": 21}}
        self.assertIsNone(route_copy.variants(self.question, ev, approved_copy=True))
        ev["fields"]["/stop_reason"] = "eof"
        _, _, paths, options = route_copy.variants(self.question, ev, approved_copy=True)
        self.assertEqual(options, [{}, {"row": 21, "code": "eof"}])
        self.assertEqual(paths["bytes_scanned"], "/bytes_scanned")
        ev["fields"]["/unknown"] = 5
        self.assertIsNone(route_copy.variants(self.question, ev, approved_copy=True))

    def test_outline_with_empty_diagnostics(self):
        doc = {
            "schema_version": 2,
            "stop_reason": "eof",
            "complete": True,
            "symbols": [{"kind": "function", "name": "hello", "line": 7}],
            "diagnostics": [],
            "output_bytes": 0,
        }

        def receipt():
            for _ in range(4):
                doc["output_bytes"] = len(compact(doc).encode())
            return {"route": "inline", "complete": True, "text": compact(doc)}

        ev = receipt()
        _, fields, paths, choices = route_copy.variants(self.question, ev, approved_copy=True)
        self.assertNotIn("diagnostics", fields)
        self.assertEqual(paths["first.name"], "/symbols/0/name")
        self.assertIn({"row": 7, "code": "hello"}, choices)
        self.assertIsNone(
            route_copy.variants(
                self.question, ev, approved_copy=True, allow_empty_diagnostics=False
            )
        )
        for bad in (["partial"], {}, None, 0):
            doc["diagnostics"] = bad
            self.assertIsNone(route_copy.variants(self.question, receipt(), approved_copy=True))
        doc["diagnostics"] = []
        doc["headings"] = doc.pop("symbols")
        doc["headings"][0] = {"line": 1, "level": 1, "text": "intro"}
        self.assertIsNone(route_copy.variants(self.question, receipt(), approved_copy=True))

    def test_strict_wire(self):
        for text in ('{"k":1,"k":2}', '{"k":"\\ud800"}', '{"n":1e999}', "[1]", "{}[]", "{} ok"):
            self.assertIsNone(parse(text))
        self.assertEqual(json.loads('{"k":true}'), parse('{"k":true}'))


if __name__ == "__main__":
    unittest.main()
