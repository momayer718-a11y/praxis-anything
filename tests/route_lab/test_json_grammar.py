"""Grammar tests run without the optional MLX stack."""

import json
import random
import unittest

from bench import parse
from strict_decode import State, advance


def accepts(blob):
    result = advance(State(), blob)
    return result is not None and result.mode == "done"


class Grammar(unittest.TestCase):
    def test_bytes(self):
        for obj in [
            {},
            {"text": "ع 🚀\n中\u0301\u2028", "items": [True, False, None, [], {}]},
            {"nest": {"b": -2.5e30, "quoted": '\t\\"'}},
        ]:
            for ascii_only in [True, False]:
                blob = json.dumps(obj, ensure_ascii=ascii_only).encode()
                self.assertTrue(accepts(blob))
                for cut in range(len(blob) + 1):
                    midway = advance(State(), blob[:cut])
                    self.assertIsNotNone(midway)
                    self.assertEqual(advance(midway, blob[cut:]), State("done"))
                state = State()
                for byte in blob:
                    state = advance(state, bytes([byte]))
                self.assertEqual(state, State("done"))

    def test_prefixes(self):
        for bad in [
            b"{}\0",
            b"[1]",
            b"true",
            b" {}",
            b"{} {}",
            b"{} //",
            b"{}\nabc",
            b'{"n":01}',
            b'{"n":.3}',
            b'{"n":+1}',
            b'{"n":1.}',
            b'{"n":2e-}',
            b'{"n":NaN}',
            b'{"a":[1,]}',
            b'{"a":1,}',
            b'{"a":"\x01"}',
            b'{"a":"\\x"}',
            b'{"a":"\\u0xyf"}',
            b'{"a":"\xc4"}',
            b'{"a":\xc4',
            b'{"a": "\xf0\x80\x80\x81"}',
            b'{"a": 1',
            b'{"x":"unfinished\\',
        ]:
            self.assertFalse(accepts(bad), bad)
        self.assertTrue(accepts(b'{"n":-0.71E+23}\r\n'))

    def test_strict_grader_still_needed(self):
        for text in ['{"a":1,"a":2}', '{"a":"\\uD900"}', '{"n":1e9999}']:
            self.assertTrue(accepts(text.encode()))
            self.assertIsNone(parse(text))
        self.assertIsNone(parse('{"broken":'))
        self.assertIsNone(parse("Answer\n{}"))

    def test_mutations(self):
        gen = random.Random(1321)
        base = b'{"a":[null,12e-3,true,{},{"b":"str"}]}'
        for _ in range(1800):
            i = gen.randrange(len(base))
            blob = base[:i] + bytes([gen.randrange(128)]) + base[i + 1 :]
            try:
                valid = type(json.loads(blob)) is dict
            except ValueError:
                valid = False
            self.assertEqual(accepts(blob), valid, blob)


if __name__ == "__main__":
    unittest.main()
