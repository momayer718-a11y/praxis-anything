"""Later review. An identifier can contain a letter followed by a combining mark."""
import unittest

import route_symbols


class CombiningMark(unittest.TestCase):
    def test_canonical_spellings(self):
        # Equivalent Python identifiers must not introduce the unrelated constant.
        for name in ("café_DEFAULT", "cafe\u0301_DEFAULT"):
            with self.subTest(name=name):
                self.assertTrue(name.isidentifier())
                code = (
                    "_DEFAULT = 1\n" + "\n" * 20
                    + f"def read_value():\n    {name} = 2\n    return {name}\n"
                )
                spans = route_symbols.symbol("What does read_value() return?", {"x.py": code})
                self.assertEqual(spans["x.py"], [(22, 24)])


if __name__ == "__main__":
    unittest.main()
