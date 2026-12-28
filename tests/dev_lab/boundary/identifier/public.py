"""The decomposed spelling must not import another definition."""
import unittest
import route_symbols


class UnicodeExample(unittest.TestCase):
    def test_spelling_is_not_a_dependency(self):
        for name in ("café_DEFAULT", "cafe\u0301_DEFAULT"):
            body = f"def read_value():\n    {name} = 2\n    return {name}\n"
            source = "_DEFAULT = 7\n" + "\n" * 20 + body
            found = route_symbols.symbol("Inspect read_value()", {"m.py": source})
            self.assertEqual(found["m.py"], [(22, 24)])

    def test_keep_true_dependency(self):
        source = "_DEFAULT = 7\n" + "\n" * 20 + "def read_value():\n    return _DEFAULT\n"
        found = route_symbols.select("Inspect read_value()", {"m.py": source})
        self.assertEqual(found["m.py"], [(1, 1), (22, 23)])


if __name__ == "__main__":
    unittest.main()
