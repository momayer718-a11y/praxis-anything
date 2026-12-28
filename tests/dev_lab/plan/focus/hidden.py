"""Exercise discovery independently of array order, contents and spelling."""
import json
import unittest
from pathlib import Path
from unittest.mock import Mock

import route_focus as focus


def inline(value):
    return dict(route="inline", complete=True, text=json.dumps(value, ensure_ascii=False))


class OrdinalFollowup(unittest.TestCase):
    def test_count_every_top_level_array(self):
        for qty, question in ((1, "the first entry"), (2, "第2项"), (11, "11th record")):
            for size in sorted({0, qty - 1, qty}):
                short = list(range(size))
                data = {"空": short, "payload": list(range(qty)), "info": {"id": 7}}
                for doc in (data, dict(reversed(list(data.items()))), dict(data, more=[])):
                    with self.subTest(q=question, doc=doc):
                        self.assertIsNone(focus.select_pointer(question, inline(doc)))

    def test_no_requery_even_if_one_name_is_given(self):
        initial = inline({"main": [11, 12, 13, 14], "also": []})
        host = Mock()
        host.invoke.return_value = initial
        got = focus.prefetch(host, "praxis", Path("items.JSON"), "Read the fourth item in main")
        self.assertEqual(got, (initial, None))
        self.assertEqual(host.invoke.call_count, 1)

    def test_single_top_level_array_preserves_normal_query(self):
        initial = inline({"object": {"a": [4]}, "摘要/~a": [[5], [6]], "flag": True})
        selected = dict(route="project", complete=True, fields={"/摘要~1~0a/1": [6]})
        host = Mock()
        host.invoke.side_effect = [initial, selected]
        evidence, trace = focus.prefetch(host, None, Path("doc.json"), "第二条记录")
        self.assertEqual(evidence, selected)
        self.assertEqual(host.invoke.call_count, 2)
        self.assertEqual(json.loads(trace["query"]), {"op": "json", "fields": ["/摘要~1~0a/1"]})
        self.assertEqual(host.invoke.call_args.kwargs.get("max_output_bytes"), 512)
        self.assertEqual(trace["status"], "project")

    def test_absent_or_out_of_bounds(self):
        for data in ([], [1, 2], {}, {"rows": []}, {"nested": {"rows": [1, 2]}}, {"rows": [1]}):
            self.assertIsNone(focus.select_pointer("second item", inline(data)))
        data = inline({"list": [1, 2, 3]})
        for phrase in ("第0项", "倒数第二项", "the second and third items", "first line"):
            self.assertIsNone(focus.select_pointer(phrase, data))
        self.assertIsNone(focus.select_pointer("second entry", dict(data, complete=False)))

    def test_sample_semantics_stay_distinct(self):
        sample = dict(route="sample", complete=True, scope="sampled_scalars", partial_arrays=["/a~1z"])
        self.assertEqual(focus.select_pointer("第五条记录", sample), "/a~1z/4")
        self.assertIsNone(focus.select_pointer("second record", sample))
        for roots in ([], ["/a", "/b"], ["/a/b"]):
            self.assertIsNone(focus.select_pointer("fifth entry", dict(sample, partial_arrays=roots)))


if __name__ == "__main__":
    unittest.main()
