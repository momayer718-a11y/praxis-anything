import unittest

import route_candidates as items
import route_receipt as receipts


class ReverseVariants(unittest.TestCase):
    def test_existing_candidate_grammar(self):
        # This selector-only case needs no external binary or live directory.
        from test_candidates import CandidateReads

        CandidateReads("test_grammar").test_grammar()

    def test_other_ordinals(self):
        for phrase in ("FROM THE END", "from  the   end", "From The End"):
            for n in ("third", "2nd"):
                with self.subTest(phrase=phrase, n=n):
                    self.assertIsNone(receipts.select(f"Get the {n} heading {phrase}."))
                    self.assertIsNone(items.select(f"Show `id` of the {n} record {phrase}."))

    def test_forward_endpoints(self):
        self.assertEqual(receipts.select("Get the last heading."), "last")
        self.assertEqual(receipts.select("Get the second symbol."), 2)
        self.assertEqual(
            items.select("Read `state` of the second item of `jobs`."),
            {"keys": ["state", "jobs"], "position": 2},
        )

    def test_legitimate_fields(self):
        self.assertEqual(
            items.select("Read `from_the_end` of the second item of `jobs`."),
            {"keys": ["from_the_end", "jobs"], "position": 2},
        )


if __name__ == "__main__":
    unittest.main()
