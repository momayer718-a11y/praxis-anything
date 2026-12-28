"""Fence width, indentation, spacing and marker compatibility."""

import unittest

from route_source import prepare


class SectionFences(unittest.TestCase):
    def check_example(self, opener, body, closer):
        section = "\r\n".join([
            "## Limits", opener, body, "# This is literal", closer,
            "### Details", "Exit 2.", "",
        ])
        source = "# Manual\r\n" + section + "## Other\r\n" + "Further notes.\r\n" * 60
        result = prepare({"goal": "Show `Limits`", "files": {"guide.MARKDOWN": source}})
        self.assertEqual(result["ranges"], {"guide.MARKDOWN": [(2, 8)]})
        self.assertEqual((result["selected_lines"], result["total_lines"]), (7, 69))
        self.assertEqual(result["view"], "--- guide.MARKDOWN lines 2-8 of 69 ---\n" + section)

    def test_marker_with_text_is_content(self):
        for example in (
            ("```markdown", "```python", "```"),
            ("   ````", "  ``````  example", "   ````` \t"),
            ("~~~~ sh", "~~~~\t# comment", "~~~~~~  "),
            ("~~~", "   ~~~~~!\t", "~~~\t"),
        ):
            with self.subTest(example=example):
                self.check_example(*example)

    def test_existing_closer_rules_still_apply(self):
        for example in (
            ("````", "```", "````"),
            ("~~~markdown", "````", "  ~~~~~\t"),
            ("```", "    ```", "```   "),
            ("~~~~", "ordinary content", "   ~~~~"),
        ):
            with self.subTest(example=example):
                self.check_example(*example)


if __name__ == "__main__":
    unittest.main()
