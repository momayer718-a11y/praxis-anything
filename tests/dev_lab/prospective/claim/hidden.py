import unittest

from route_claims import conflicts


class EvidenceScope(unittest.TestCase):
    def test_root_is_not_empty_property(self):
        for pointer, actual, wrong in (("", False, 0), ("/", 11, 10)):
            proof = {"complete": True, "fields": {pointer: actual}}
            self.assertEqual(conflicts(proof, {"x": wrong}, {"x": pointer}), ["x"])
            self.assertIsNone(conflicts(proof, {}, {"x": "/" if not pointer else ""}))

    def test_non_scalars_and_incomplete_receipts(self):
        for value in (2.5, [False], {}):
            receipt = {"complete": True, "fields": {"": value}}
            self.assertIsNone(conflicts(receipt, {"v": value}, {"v": ""}))
        self.assertIsNone(conflicts({"complete": False, "fields": {"": 9}}, {}, {"v": ""}))

    def test_absent_and_unverified_bindings(self):
        proof = {"complete": True, "fields": {"": None, "oops": None, "count": 7}}
        self.assertEqual(conflicts(proof, {}, {"z": "", "a": ""}), ["z", "a"])
        for pointer in ("oops", "count", "/missing"):
            self.assertIsNone(conflicts(proof, {}, {"z": "", "a": pointer}))

    def test_terminal_control(self):
        proof = {"terminal": True, "complete": True, "error": "bad", "fields": {"": 9}}
        self.assertEqual(conflicts(proof, {"k": "bad"}, {"k": "error"}), [])
        self.assertIsNone(conflicts(proof, {}, {"k": ""}))


if __name__ == "__main__":
    unittest.main()
