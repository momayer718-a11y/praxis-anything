"""Directional and compatibility examples supplied by the first blind reviews."""
import json
import unittest

import route_focus


class Direction(unittest.TestCase):
    def receipt(self, name):
        return {
            "route": "inline",
            "complete": True,
            "text": json.dumps({name: [10, 20, 30, 40]}),
        }

    def test_dash_before_aside(self):
        query = "Read the third entry from the end- please include its ID."
        self.assertIsNone(route_focus.position(query))
        self.assertIsNone(route_focus.select_pointer(query, self.receipt("items")))

    def test_explicit_field(self):
        query = "Read the third entry from the end-of-year field."
        self.assertEqual(route_focus.position(query), 3)
        self.assertEqual(route_focus.select_pointer(query, self.receipt("end-of-year")), "/end-of-year/2")

    def test_explicit_array(self):
        query = "Read the third entry from the end-of-list-markers array."
        self.assertEqual(route_focus.position(query), 3)
        proof = self.receipt("end-of-list-markers")
        self.assertEqual(route_focus.select_pointer(query, proof), "/end-of-list-markers/2")


if __name__ == "__main__":
    unittest.main()
