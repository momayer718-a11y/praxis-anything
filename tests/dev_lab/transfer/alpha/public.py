"""A heading in a literal Markdown example belongs to the selected section."""

import unittest

from route_source import prepare


class SectionExample(unittest.TestCase):
    def test_example_does_not_cut_section_short(self):
        section = (
            "## Options\n"
            "~~~text\n"
            "~~~shell\n"
            "## A literal heading\n"
            "~~~\n"
            "### Details\n"
            "The default is ten.\n"
        )
        source = "# Guide\n" + section + "## Install\n" + "Other material.\n" * 60
        result = prepare({"goal": "Read `Options`", "files": {"guide.md": source}})
        self.assertEqual(result["ranges"], {"guide.md": [(2, 8)]})
        self.assertIn(section, result["view"])
        self.assertNotIn("## Install", result["view"])


if __name__ == "__main__":
    unittest.main()
