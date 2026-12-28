"""Check complete identifiers on both sides, including true and false calls."""
import unittest

import route_symbols


class IdentifierContract(unittest.TestCase):
    def spans(self, definition, body):
        source = definition + "\n" * 20 + "def cost():\n    " + body + "\n"
        for choose in (route_symbols.symbol, route_symbols.select):
            with self.subTest(policy=choose.__name__):
                yield choose("Inspect cost()", {"prices.py": source})["prices.py"]

    def test_other_continuations_are_not_separators(self):
        for name in ("X\u00b7_RATE", "_RATE\u0301", "fr\u203for_RATE", "a\u0327_RATE", "i\u0307_RATE"):
            self.assertTrue(name.isidentifier())
            for spans in self.spans("_RATE = 9", f"return {name}"):
                self.assertEqual(spans, [(21, 22)])

    def test_call_suffix(self):
        for spans in self.spans("def fee(): return 4", "return rate\u0301fee()"):
            self.assertEqual(spans, [(21, 22)])

    def test_keep_complete_names(self):
        for body in ("return _RATE + (price or 1)", "return 7 * (_RATE)", "return -_RATE"):
            for spans in self.spans("_RATE = 9", body):
                self.assertEqual(spans, [(1, 1), (21, 22)])
        for spans in self.spans("def fee(): return 4", "return fee() + 1"):
            self.assertEqual(spans, [(1, 1), (21, 22)])


if __name__ == "__main__":
    unittest.main()
