"""Type tokens are interpreted once as JSON strings, in request order."""
import json
import unittest

import route_copy as copy


def evidence():
    return {
        "route": "receipt_metadata",
        "complete": True,
        "fields": {"/bytes_scanned": 45, "/stop_reason": "eof", "/output_bytes": 60, "/partial": False},
    }


class TypeTemplates(unittest.TestCase):
    def test_every_existing_alias_survives_partial_or_full_escaping(self):
        for names, expected in (
            (("整数", "int", "integer"), int),
            (("字符串", "string"), str),
            (("布尔", "布尔值", "bool", "boolean"), bool),
        ):
            for name in names:
                text = name.upper()
                escaped = [f"\\u{ord(ch):04X}" for ch in text]
                for spelling in ("".join(escaped), text[:-1] + escaped[-1]):
                    with self.subTest(spelling=spelling):
                        self.assertEqual(copy.layout('输出 {"x":"' + spelling + '"}'), {"x": expected})

    def test_mixed_quoted_and_bare_types_preserve_decoded_key_order(self):
        goal = r'请返回 JSON {"\u884c号":"i\u004ET", "a":布尔, "T\\u0061":"字\u7b26串"}。'
        result = copy.layout(goal)
        self.assertIsNotNone(result)
        self.assertEqual(list(result.items()), [("行号", int), ("a", bool), (r"T\u0061", str)])

    def test_copy_choices_and_sources_equal_the_literal_version(self):
        fields = {"标志": "布尔值", "原因": "字符串", "大小": "整数"}
        literal = "仅返回 JSON " + json.dumps(fields, ensure_ascii=False)
        encoded = "仅返回 JSON " + json.dumps(fields)
        for refs in (False, True):
            with self.subTest(references=refs):
                expected = copy.variants(literal, evidence(), approved_copy=True, references=refs)
                self.assertIsNotNone(expected)
                self.assertEqual(len(expected[-1]), 3)  # abstain or use either integer
                result = copy.variants(encoded, evidence(), approved_copy=True, references=refs)
                self.assertEqual(result, expected)
                for choice in result[-1][1:]:
                    self.assertEqual(list(choice), list(fields))

    def test_explicit_copy_authorization_is_still_required(self):
        goal = r'Return JSON {"z":"S\u0074RiNg"}'
        for operation in (copy.variants, copy.guarded):
            with self.subTest(operation=operation.__name__):
                self.assertIsNone(operation(goal, evidence()))
                for flag in (False, 1, "yes"):
                    self.assertIsNone(operation(goal, evidence(), approved_copy=flag))
                result = operation(goal, evidence(), approved_copy=True)
                self.assertIsNotNone(result)
                self.assertEqual(result[-1], [{}, {"z": "eof"}])

    def test_no_second_decode_or_type_expansion(self):
        for value in (
            r'"\\u0069nt"', r'"\x69nt"', r'"\u0Z69nt"', r'"int\u"', r'"\uD800"',
            r'"int\u0020"', r'"\u0066loat"', r'"\u6570字"', '"number"', '"x"',
            'true', 'null', '42', '""', '"123"', r'\u0069nt',
        ):
            with self.subTest(value=value):
                self.assertIsNone(copy.layout('Return JSON {"field":' + value + '}'))

    def test_key_and_template_restrictions_still_apply(self):
        for template in (
            r'{"\u006fp":"\u0069nt"}',
            r'{"x":"\u0069nt","\u0078":"string"}',
            r'{"\q":"int"}',
            r'{"a":"int","b":"bool","c":"string","d":"\u0069nt"}',
            r'{"outer":{"inner":"\u0069nt"}}',
            r'{"x":"\u0069nt",}',
            r'{"x":"\u0069nt"} more',
        ):
            with self.subTest(template=template):
                self.assertIsNone(copy.layout("Return JSON " + template))
        self.assertIsNone(copy.layout(r'{"x":"\u0069nt"}'))


if __name__ == "__main__":
    unittest.main()
