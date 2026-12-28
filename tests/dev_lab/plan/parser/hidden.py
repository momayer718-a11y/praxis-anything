import json
import unittest

from bench import parse


class ReplyContract(unittest.TestCase):
    def test_invalid_nested_values_and_keys(self):
        for text in (
            '{"x":[{"a":-Infinity}]}', '{"x":Infinity}', '{"x":-9.1e400}',
            r'{"root":[{"\udfff":"ok"}]}', r'{"nested":{"str":"x\udbffy"}}',
            r'{"x":[{"key":1,"k\u0065y":2}]}', '{"z":2,"z":3}',
            'null', '42', '[]', '"ok"', '{"a":1}{}', '{"x":}',
        ):
            with self.subTest(text=text):
                self.assertIsNone(parse(text))

    def test_finite_values_and_literal_text(self):
        obj = {"🐚": [{"ok": True, "n": None, "text": "NaN Infinity 1e999", "f": -0.125}], "x": 1e300}
        self.assertEqual(parse(json.dumps(obj)), obj)
        self.assertEqual(parse("  {} \n"), {})

    def test_exact_compact_utf8_boundary(self):
        # Use whitespace and escaped Unicode in the transport representation.
        obj = {"op": None, "text": "海" * 1500 + '\n"\\'}
        initial_size = len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())
        obj["text"] += "a" * (16384 - initial_size)
        wire = json.dumps(obj, indent=4, ensure_ascii=True)
        self.assertGreater(len(wire), 16384)
        self.assertTrue(parse(wire) == obj, "request at the byte limit was dropped")
        obj["text"] += "b"
        self.assertTrue(parse(json.dumps(obj)) is None, "request above the byte limit was accepted")

    def test_limit_applies_only_to_top_level_operations(self):
        long_answer = {"items": [{"op": "text", "value": "α" * 16000}], "operation": "read"}
        self.assertTrue(parse(json.dumps(long_answer)) == long_answer)
        request = {"text": "x" * 18000, "op": False}
        self.assertTrue(parse(json.dumps(request)) is None)


if __name__ == "__main__":
    unittest.main()
