"""Preserve physical-line data and the original recognition of opening labels."""

import unittest

from route_source import prepare


class PhysicalFenceLines(unittest.TestCase):
    def test_a_suffix_must_contain_only_spaces_and_tabs(self):
        for mark in ("~~~", "```"):
            with self.subTest(mark=mark):
                section = (
                    f"## Examples\n{mark}text\n{mark}\u2028\n"
                    f"## Literal\nImportant.\n{mark} \t\n### Settings\nDefaults.\n"
                )
                source = section + "## Next\n" + "not selected\n" * 80
                report = prepare({"goal": "Read `Examples`", "files": {"guide.md": source}})
                self.assertEqual(report["ranges"]["guide.md"], [(1, 8)])
                self.assertIn(section, report["view"])
                self.assertNotIn("## Next", report["view"])

    def test_a_bare_cr_is_data_and_does_not_close_a_fence(self):
        section = (
            "## Examples\n~~~sh\n~~~\r \n## Literal\n~~~\n### Settings\nDefaults.\n"
        )
        source = section + "## Next\n" + "not selected\n" * 80
        report = prepare({"goal": "Read `Examples`", "files": {"guide.md": source}})
        self.assertEqual(report["ranges"]["guide.md"], [(1, 7)])
        self.assertIn(section, report["view"])

    def test_existing_backtick_label_remains_an_opener(self):
        section = (
            "## Examples\n```text `label`\n## Literal\n```\n### Settings\nDefaults.\n"
        )
        source = section + "## Next\n" + "not selected\n" * 80
        report = prepare({"goal": "Read `Examples`", "files": {"guide.md": source}})
        self.assertEqual(report["ranges"]["guide.md"], [(1, 6)])
        self.assertIn(section, report["view"])

    def test_two_inline_spans_leave_the_next_section_visible(self):
        section = "# Target\n```alpha```\n\n```beta```\n"
        text = section + "# Peer\n" + "filler text\n" * 90
        result = prepare({"goal": "Read 'Target'", "files": {"a.md": text}})
        self.assertEqual(result["ranges"]["a.md"], [(1, 4)])
        self.assertIn(section, result["view"])


if __name__ == "__main__":
    unittest.main()
