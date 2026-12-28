import unittest

from route_claims import conflicts


class RootClaimTests(unittest.TestCase):
    def test_root_string_is_verbatim(self):
        receipt = {"complete": True, "fields": {"": "007"}, "route": "project"}
        self.assertEqual(conflicts(receipt, {"id": "7"}, {"id": ""}), ["id"])
        self.assertEqual(conflicts(receipt, {"id": "007"}, {"id": ""}), [])

    def test_false_and_zero_are_distinct(self):
        for value, other in ((False, 0), (0, False)):
            with self.subTest(value=value):
                receipt = {"complete": True, "fields": {"": value}}
                self.assertEqual(conflicts(receipt, {"x": value}, {"x": ""}), [])
                self.assertEqual(conflicts(receipt, {"x": other}, {"x": ""}), ["x"])

    def test_null_proof_requires_a_present_answer(self):
        receipt = {"complete": True, "fields": {"": None}}
        self.assertEqual(conflicts(receipt, {"x": None}, {"x": ""}), [])
        self.assertEqual(conflicts(receipt, {}, {"x": ""}), ["x"])

    def test_conflicts_follow_binding_order(self):
        receipt = {"complete": True, "fields": {"": 5}}
        candidate = {"a": 6, "b": 5, "z": 4}
        bindings = {"z": "", "b": "", "a": ""}
        self.assertEqual(conflicts(receipt, candidate, bindings), ["z", "a"])

    def test_unavailable_or_non_scalar_root_abstains(self):
        for fields in ({}, {"/": "child"}, {"": []}, {"": {"id": 1}}):
            with self.subTest(fields=fields):
                receipt = {"complete": True, "fields": fields}
                self.assertIsNone(conflicts(receipt, {"id": 1}, {"id": ""}))
        incomplete = {"complete": False, "fields": {"": 1}}
        self.assertIsNone(conflicts(incomplete, {"id": 2}, {"id": ""}))

    def test_bare_name_is_not_proof(self):
        receipt = {"complete": True, "fields": {"/id": "007", "id": "007"}}
        self.assertEqual(conflicts(receipt, {"id": "7"}, {"id": "/id"}), ["id"])
        self.assertIsNone(conflicts(receipt, {"id": "7"}, {"id": "id"}))

    def test_count_and_terminal_error_remain_separate_from_root(self):
        for receipt, key, answer in (
            ({"complete": True, "count": 0}, "count", 0),
            ({"terminal": True, "error": "bad_input"}, "error", "bad_input"),
        ):
            with self.subTest(key=key):
                self.assertEqual(conflicts(receipt, {"x": answer}, {"x": key}), [])
                self.assertIsNone(conflicts(receipt, {"x": answer}, {"x": ""}))


if __name__ == "__main__":
    unittest.main()
