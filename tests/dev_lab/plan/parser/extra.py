"""Independent acceptance cases for the JSON reply boundary."""
import json
import math
import unittest

from bench import parse


class ReplyBoundary(unittest.TestCase):
    def test_one_object_and_unique_decoded_names(self):
        for text in (
            "", "null", "[{}]", "{} {}", '{"x":1}after',
            r'{"op":true,"\u006fp":false}',
            r'{"a":[{"z":{"b":1,"\u0062":2}}]}',
            '{"a":' + "[" * 3000 + "}",
        ):
            with self.subTest(prefix=text[:60]):
                self.assertIsNone(parse(text))

    def test_finite_data_and_valid_unicode_survive(self):
        text = (r' {"\ud83d\ude80":[null,false,true,-0.0,1.75e308,12345678901234567890,'
                r'{"a":"\u0000\n\ud83d\udca1","b":"\\ud800"},{"a":"é"}]} ')
        result = parse(text)
        self.assertIs(type(result), dict)
        self.assertEqual(result, json.loads(text))
        values = result["🚀"]
        self.assertIs(values[1], False)
        self.assertIs(values[2], True)
        self.assertEqual(math.copysign(1, values[3]), -1)
        self.assertIs(type(values[5]), int)

    def test_nonfinite_in_non_request_nested_arrays(self):
        for number in ("-Infinity", "Infinity", "NaN", "-1.8e308", "1.8e308"):
            with self.subTest(number=number):
                self.assertIsNone(parse('{"a":[{"b":[0,' + number + ']}]}'))

    def test_invalid_utf8_in_keys_and_values(self):
        for text in (
            r'{"\udc00":0}',
            r'{"a":[{"b":{"bad\ud800key":1}}]}',
            r'{"op":null,"a":[0,["\ud801\ud802"]]}',
            r'{"a":[{"b":["\udc00\ud800"]}]}',
            '{"x":"before\udfffafter"}',
        ):
            with self.subTest(text=ascii(text)):
                self.assertIsNone(parse(text))

    def test_exact_compact_utf8_limit_after_decoding(self):
        for op in (None, False, 0, "", [], {}, "read"):
            with self.subTest(op=op):
                obj = {"op": op, "量": ["🚀" * 800, '"\n\\', {"x": 1.5}], "pad": ""}
                size = len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf8"))
                obj["pad"] = "z" * (16384 - size)
                # Escape the member name too, and keep all the indentation on the wire.
                wire = json.dumps(obj, indent=4).replace('"op"', r'"\u006fp"')
                self.assertGreater(len(wire.encode("utf8")), 16384)
                self.assertTrue(parse(wire) == obj, "exactly 16384 decoded bytes should fit")
                obj["pad"] += "z"
                oversize = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
                self.assertEqual(len(oversize.encode("utf8")), 16385)
                self.assertTrue(parse(oversize) is None, "one byte over the limit was accepted")
                escaped = oversize.replace('"op"', r'"\u006fp"')
                self.assertTrue(parse(escaped) is None, "escaped op name bypassed the limit")

    def test_nested_op_and_similar_names_do_not_limit_answers(self):
        obj = {"OP": None, "operation": [{"op": "tool", "value": "語" * 9000}]}
        self.assertTrue(parse(json.dumps(obj)) == obj)


if __name__ == "__main__":
    unittest.main()
