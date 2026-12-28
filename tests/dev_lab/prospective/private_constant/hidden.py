import unittest

from route_symbols import symbol
from test_source_route import SourceRouteTests  # Exercise existing non-CLI range checks.


class PrivateNameBoundaries(unittest.TestCase):
    def test_exact_name_and_annotation(self):
        text = (
            "_Key = 0\n\n___Key: int = 5\n\n_local = 0\n\n"
            "def check_status(_local):\n    return ___Key + _local\n"
        )
        result = symbol("Explain check_status()", {"app.py": text})
        self.assertEqual(result["app.py"], [(3, 3), (7, 8)])

    def test_unchanged_private_helper(self):
        text = "def _calc():\n    return 6\n\n\n\ndef get_result():\n    return _calc()\n"
        result = symbol("What does get_result() return?", {"a.py": text})
        self.assertEqual(result["a.py"], [(1, 2), (6, 7)])

    def test_old_size_ceiling_applies(self):
        text = "_BIG = '" + "x" * 2500 + "'\n\n\ndef read_value():\n    return _BIG\n"
        result = symbol("Explain read_value()", {"app.py": text})
        self.assertEqual(result["app.py"], [(4, 5)])


if __name__ == "__main__":
    unittest.main()
