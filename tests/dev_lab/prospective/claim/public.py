import unittest

from route_claims import conflicts


class ProjectedRoot(unittest.TestCase):
    def test_exact_text(self):
        proof = {"complete": True, "fields": {"": "007"}, "route": "project"}
        self.assertEqual(conflicts(proof, {"id": "7"}, {"id": ""}), ["id"])
        self.assertEqual(conflicts(proof, {"id": "007"}, {"id": ""}), [])


if __name__ == "__main__":
    unittest.main()
