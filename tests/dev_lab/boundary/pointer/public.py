"""A reverse request must never trigger a forward array read."""
import unittest
import route_focus


class PointerExample(unittest.TestCase):
    def test_direction(self):
        source = {"route": "inline", "complete": True, "text": '{"rows":[10,20,30,40]}'}
        reverse = "Read the third entry from the end."
        self.assertIsNone(route_focus.position(reverse))
        self.assertIsNone(route_focus.select_pointer(reverse, source))

    def test_hyphenated_key_is_a_forward_request(self):
        query = "Read the third entry from the end-date field."
        self.assertEqual(route_focus.position(query), 3)


if __name__ == "__main__":
    unittest.main()
