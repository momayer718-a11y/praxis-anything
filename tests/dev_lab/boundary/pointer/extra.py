"""Behavioral checks for positional requests on authorized arrays."""

import unittest

import route_focus


def inline():
    return {
        "complete": True,
        "route": "inline",
        "text": '{"name":"log", "rows":[11,22,33,44,55,66,77,88]}',
    }


def sampled():
    return {
        "complete": True,
        "route": "sample",
        "scope": "sampled_scalars",
        "partial_arrays": ["/events"],
    }


class PointerTests(unittest.TestCase):
    def assert_deferred(self, task):
        with self.subTest(task=task, result="position"):
            self.assertIsNone(route_focus.position(task))
        for receipt in (inline(), sampled()):
            with self.subTest(task=task, result=receipt["route"]):
                self.assertIsNone(route_focus.select_pointer(task, receipt))

    def test_reverse_is_neither_forward_nor_counted_backwards(self):
        self.assert_deferred("Read the third entry from the end.")

    def test_reverse_case_and_spacing(self):
        self.assert_deferred("Find the 4th record FrOm\t ThE\n  EnD")
        self.assert_deferred("FROM THE END, read the fifth item.")

    def test_reverse_with_punctuation(self):
        self.assert_deferred("Read the third entry (from the end).")
        self.assert_deferred("Read the third entry--from the end--and report its ID.")

    def test_end_of_list_remains_ambiguous(self):
        self.assert_deferred("Read the fourth item from the end-of-list.")

    def test_hyphenated_field_is_a_forward_request(self):
        for field in ("end-date", "end-time"):
            with self.subTest(field=field):
                task = f"Read the third entry from the {field} field."
                self.assertEqual(route_focus.position(task), 3)
                self.assertEqual(route_focus.select_pointer(task, inline()), "/rows/2")
                self.assertEqual(route_focus.select_pointer(task, sampled()), "/events/2")

    def test_forward_ordinals_and_word_boundaries(self):
        for task, n in [
            ("Read the second result.", 2),
            ("Get the 6th item from the endpoint table.", 6),
            ("Show the first record in the end-date column.", 1),
        ]:
            with self.subTest(task=task):
                self.assertEqual(route_focus.position(task), n)
                self.assertEqual(route_focus.select_pointer(task, inline()), f"/rows/{n - 1}")

    def test_chinese_ordinals(self):
        self.assertEqual(route_focus.position("请读取第十二项。"), 12)
        self.assertEqual(route_focus.select_pointer("读取第四条记录。", inline()), "/rows/3")
        self.assertEqual(route_focus.select_pointer("请读取第 5 项。", sampled()), "/events/4")
        self.assert_deferred("请读取倒数第三条记录。")

    def test_incomplete_receipts_do_not_grant_access(self):
        for receipt in (inline(), sampled()):
            with self.subTest(route=receipt["route"]):
                receipt["complete"] = False
                self.assertIsNone(route_focus.select_pointer("Read the third entry.", receipt))

    def test_inline_requires_a_unique_array_with_enough_items(self):
        for text in ('{"a":[1,2,3],"b":[4]}', '{"a":[1,2]}', '[1,2,3]'):
            with self.subTest(text=text):
                receipt = dict(inline(), text=text)
                self.assertIsNone(route_focus.select_pointer("Read the third entry.", receipt))

    def test_sample_requires_one_top_level_array_and_an_unseen_position(self):
        self.assertIsNone(route_focus.select_pointer("Read the second entry.", sampled()))
        for change in (
            {"scope": "unknown"},
            {"partial_arrays": ["/rows", "/events"]},
            {"partial_arrays": ["/log/events"]},
            {"partial_arrays": []},
        ):
            with self.subTest(change=change):
                receipt = dict(sampled(), **change)
                self.assertIsNone(route_focus.select_pointer("Read the third entry.", receipt))


if __name__ == "__main__":
    unittest.main()
