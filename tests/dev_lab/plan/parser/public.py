import json
import unittest

from bench import parse


class ResponseParsing(unittest.TestCase):
    def test_reject_nonfinite_numbers(self):
        for reply in ('{"value":1e999}', '{"values":[NaN]}'):
            with self.subTest(reply=reply):
                self.assertIsNone(parse(reply))

    def test_unicode(self):
        self.assertEqual(parse(r'{"value":"\ud83c\udf43"}'), {"value": "🍃"})
        self.assertIsNone(parse(r'{"value":"\ud800"}'))

    def test_request_too_large_in_utf8(self):
        reply = json.dumps({"op": "first", "literal": "字" * 6000}, ensure_ascii=False)
        self.assertTrue(parse(reply) is None, "over-limit operation was accepted")


if __name__ == "__main__":
    unittest.main()
