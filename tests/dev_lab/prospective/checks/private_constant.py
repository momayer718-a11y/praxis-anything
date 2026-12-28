"""A Unicode identifier can have a suffix that looks like a private constant."""
import unittest

import route_symbols


class IdentifierBoundary(unittest.TestCase):
    def test_no_dependency_inside_parameter_name(self):
        source = "_DEFAULT = 1\n" + "\n" * 20 + "def read_value(π_DEFAULT):\n    return π_DEFAULT\n"
        result = route_symbols.symbol("What does read_value() return?", {"x.py": source})
        self.assertEqual(result["x.py"], [(22, 23)])


if __name__ == "__main__":
    unittest.main()
