"""Protect forward requests with marked names, hyphenated keys or a format template."""
import unittest

import route_candidates
import route_receipt


class HyphenatedField(unittest.TestCase):
    def test_plain_key(self):
        query = "Get the value from the end-date field."
        self.assertEqual(route_candidates.select(query), {"keys": ["end-date"]})

    def test_forward_entry(self):
        query = "Read the third entry from the end-date."
        self.assertEqual(route_candidates.select(query), {"keys": ["end-date"], "position": 3})
        self.assertEqual(route_receipt.select(query), 3)

    def test_keys_separate_words(self):
        query = "Read from `events` the end time `end_time` of the second item."
        self.assertEqual(route_candidates.select(query), {"keys": ["events", "end_time"], "position": 2})

    def test_output_key_is_not_an_instruction(self):
        query = 'Get the second item `score` from `rows` return JSON {"distance from the end":0}'
        self.assertEqual(route_candidates.select(query), {"keys": ["score", "rows"], "position": 2})


class ReversePunctuation(unittest.TestCase):
    def test_dash_before_polite_suffix(self):
        query = "Get the second item `id` from the end--please."
        self.assertIsNone(route_candidates.select(query))


if __name__ == "__main__":
    unittest.main()
