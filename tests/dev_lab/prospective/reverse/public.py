import unittest

import route_candidates
import route_receipt


class ReverseOrder(unittest.TestCase):
    def test_symbol_from_end(self):
        self.assertIsNone(route_receipt.select("Get the second symbol from the end."))

    def test_requested_field_from_end(self):
        task = "Read `state` of the second item from the end of `jobs`."
        self.assertIsNone(route_candidates.select(task))


if __name__ == "__main__":
    unittest.main()
