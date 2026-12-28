"""Check what a caller can retrieve after examples and at end of input."""

import unittest

from route_source import prepare


class FollowingSections(unittest.TestCase):
    def test_following_section_is_independently_selectable(self):
        before = (
            "# Manual\n## Basic\n```text\n```js\n## Example only\n```\n"
        )
        selected = "## Reference\nValid syntax.\n### Notes\nKeep this.\n"
        after = "# Appendix\n" + "Irrelevant notes.\n" * 55
        source = before + selected + after
        result = prepare({"goal": "Read `Reference`", "files": {"a.md": source}})
        self.assertEqual(result["ranges"]["a.md"], [(7, 10)])
        self.assertIn(selected, result["view"])
        self.assertNotIn("Example only", result["view"])
        self.assertNotIn("# Appendix", result["view"])

    def test_open_example_keeps_unterminated_tail(self):
        before = "# Intro\n" + "General background.\n" * 50
        section = "## Syntax\n~~~\n~~~ example\n## Literal\nTail without newline"
        result = prepare({"goal": "Read `Syntax`", "files": {"b.md": before + section}})
        self.assertEqual(result["ranges"]["b.md"], [(52, 56)])
        self.assertTrue(result["view"].endswith(section))
        self.assertEqual(result["selected_lines"], 5)

    def test_plain_section_followed_by_an_ancestor(self):
        before = "# Intro\n" + "General background.\n" * 50
        source = before + "## Usage\nText.\n### Examples\nOne.\n# Next\nUnrelated."
        result = prepare({"goal": "Read `Usage`", "files": {"c.md": source}})
        self.assertEqual(result["ranges"]["c.md"], [(52, 55)])
        self.assertNotIn("# Next", result["view"])


if __name__ == "__main__":
    unittest.main()
