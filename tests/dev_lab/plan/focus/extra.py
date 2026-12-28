"""Contract checks for a follow-up read on an unambiguous array."""
import json
import unittest
from pathlib import Path
from unittest.mock import Mock

import route_focus as focus


def inline(value):
    return dict(route="inline", complete=True, text=json.dumps(value, ensure_ascii=False))


class Followup(unittest.TestCase):
    def test_all_arrays_count_even_if_only_one_contains_the_position(self):
        for doc, goal in (
            ({"rows": [8], "errors": []}, "取 rows 的第一项"),
            ({"empty": [], "rows": [1, 2]}, "the second record"),
            ({"rows": [1, 2, 3], "notes": [1, 2]}, "取 rows 的第三条"),
            ({"a": [], "b": [7], "c": [8, 9]}, "取 b 的第二项"),
            ({"x": [1, 2], "y": [3, 4]}, "取 y 的第二项"),
        ):
            with self.subTest(doc=doc, goal=goal):
                self.assertIsNone(focus.select_pointer(goal, inline(doc)))

    def test_prefetch_keeps_original_receipt_without_query_or_trace(self):
        for doc in (
            {"rows": [1, 2], "diagnostics": []},
            {"notes": [1], "rows": [1, 2]},
            {"rows": [1, 2], "extra": [3, 4]},
            {"rows": [1], "nested": {"extra": [3, 4]}},
        ):
            with self.subTest(doc=doc):
                first = inline(doc)
                host = Mock()
                host.invoke.return_value = first
                result, trace = focus.prefetch(host, None, Path("report.json"), "取 rows 的第二项")
                self.assertEqual(host.invoke.call_count, 1)
                self.assertEqual(result, inline(doc))
                self.assertIsNone(trace)

    def test_only_the_outer_object_supplies_arrays(self):
        for doc in ([1, 2], {"p": {"q": [1, 2]}}, {"rows": []}, {"rows": "long text"}):
            with self.subTest(doc=doc):
                self.assertIsNone(focus.select_pointer("first entry", inline(doc)))
        data = inline({"name": "tree", "metadata": {"x": [1]}, "项/~1": [[2, 3], {"z": []}]})
        self.assertEqual(focus.select_pointer("第一项", data), "/项~1~01/0")
        self.assertEqual(focus.select_pointer("second entry", data), "/项~1~01/1")
        self.assertIsNone(focus.select_pointer("第三项", data))

    def test_successful_read_uses_exactly_the_escaped_zero_based_path(self):
        path = Path("records.JSON")
        first = inline({"a~/b": list(range(11)), "note": {"ignored": []}})
        expected = "/a~0~1b/10"
        reply = {"route": "json", "complete": True, "fields": {expected: 10}}
        host = Mock()
        host.invoke.side_effect = [first, reply]
        result, trace = focus.prefetch(host, None, path, "读取第十一项")
        self.assertEqual(result, reply)
        self.assertEqual(host.invoke.call_count, 2)
        args = host.invoke.call_args.args
        query = json.loads(args[args.index("--query") + 1])
        self.assertEqual(query, {"op": "json", "fields": [expected]})
        self.assertEqual(json.loads(trace["query"]), query)

    def test_ordinal_limits_and_receipt_completeness(self):
        data = inline({"items": list(range(23))})
        self.assertEqual(focus.select_pointer("23rd item", data), "/items/22")
        for goal in ("第0项", "倒数第二项", "第一项和第二项", "11st item", "skip the third entry"):
            with self.subTest(goal=goal):
                self.assertIsNone(focus.select_pointer(goal, data))
        self.assertIsNone(focus.select_pointer("第二项", dict(data, complete=False)))

    def test_sample_keeps_its_own_path_and_lower_bound(self):
        data = dict(route="sample", scope="sampled_scalars", complete=True, partial_arrays=["/a~1b"])
        self.assertEqual(focus.select_pointer("第三项", data), "/a~1b/2")
        self.assertIsNone(focus.select_pointer("第二项", data))
        for roots in ([], ["/a", "/b"], ["a"], ["/a/b"]):
            with self.subTest(roots=roots):
                self.assertIsNone(focus.select_pointer("第三项", dict(data, partial_arrays=roots)))


if __name__ == "__main__":
    unittest.main()
