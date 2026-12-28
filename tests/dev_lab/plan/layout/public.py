"""Escaped and literal strings in answer templates must be interchangeable."""
import json
import unittest

import route_copy as copy


class EscapedLayout(unittest.TestCase):
    def test_default_json_encoder(self):
        fields = {"姓名": "字符串", "行号": "整数", "命中": "布尔值"}
        expected = [("姓名", str), ("行号", int), ("命中", bool)]
        for ascii_only in (False, True):
            with self.subTest(ascii_only=ascii_only):
                question = "仅返回 JSON " + json.dumps(fields, ensure_ascii=ascii_only)
                result = copy.layout(question)
                self.assertIsNotNone(result)
                self.assertEqual(list(result.items()), expected)

    def test_existing_unquoted_types(self):
        self.assertEqual(copy.layout('Return JSON {"n":int,"s":字符串}'), {"n": int, "s": str})

    def test_unsupported_format_is_still_rejected(self):
        self.assertIsNone(copy.layout('Return JSON {"n":"123"}'))


if __name__ == "__main__":
    unittest.main()
