"""Behavioral checks for deferring English reverse lookups."""

import unittest

import route_candidates
import route_receipt


class ReverseOrdinals(unittest.TestCase):
    def assert_deferred(self, task):
        for module in (route_candidates, route_receipt):
            with self.subTest(selector=module.__name__, task=task):
                self.assertIsNone(module.select(task))

    def test_reverse_ordinals(self):
        for task in (
            "the second item from the end",
            "Read the first entry from the end.",
            "Read the 9999th entry from the end.",
            "From the end, read the seventh entry.",
        ):
            self.assert_deferred(task)

    def test_reverse_mixed_case_and_spacing(self):
        self.assert_deferred("Show the 11th item FrOm        THE  eNd?")

    def test_reverse_with_explicit_keys(self):
        for task in (
            "Read the third item from the end of `rows`",
            "Read the 21st item FROM\tTHE\tEND of `rows`",
        ):
            with self.subTest(task=task):
                self.assertIsNone(route_candidates.select(task))

    def test_forward_ordinals(self):
        for ordinal, position in (("second", 2), ("43rd", 43)):
            task = f"Read the {ordinal} entry from records."
            with self.subTest(task=task):
                self.assertEqual(route_receipt.select(task), position)
                self.assertEqual(
                    route_candidates.select(task),
                    {"keys": ["records"], "position": position},
                )

    def test_receipt_endpoints(self):
        for task, result in (
            ("Read the first item.", "first"),
            ("Read the last item.", "last"),
            ("Read the first and last items.", "both"),
        ):
            with self.subTest(task=task):
                self.assertEqual(route_receipt.select(task), result)

    def test_field_names_are_not_reverse_directions(self):
        for key in ("endpoint", "end_time"):
            task = f"Read the third entry from the {key}."
            with self.subTest(task=task):
                self.assertEqual(route_receipt.select(task), 3)
                self.assertEqual(route_candidates.select(task), {"keys": [key], "position": 3})
        self.assertEqual(
            route_candidates.select("Read the third entry from the `end`."),
            {"keys": ["end"], "position": 3},
        )


if __name__ == "__main__":
    unittest.main()
