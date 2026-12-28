"""Distinguish JSON string decoding from arbitrary text rewrites."""
import json
import unittest

import route_copy as copy


def escaped(text):
    return "".join("\\u%04X" % ord(ch) for ch in text)


class PlaceholderDecoding(unittest.TestCase):
    def test_spelling_variants_and_mixed_escapes(self):
        for typ, aliases in (
            (int, ("整数", "InT", "INTEGER")),
            (str, ("字符串", "String")),
            (bool, ("布尔", "布尔值", "BOOLEAN", "bOoL")),
        ):
            for name in aliases:
                for spelling in (escaped(name), name[0] + escaped(name[1:]), escaped(name[0]) + name[1:]):
                    with self.subTest(name=name, spelling=spelling):
                        goal = 'Please reply with JSON {"value":"' + spelling + '"}.'
                        self.assertEqual(copy.layout(goal), {"value": typ})

    def test_escaped_keys_and_unquoted_neighbor(self):
        goal = r'返回 {"\u7b2c\u4e8c":"\u5B57符串","a\"b":bool,"n":"\u0069Nt"}。'
        layout = copy.layout(goal)
        self.assertIsNotNone(layout)
        self.assertEqual(list(layout.items()), [("第二", str), ('a"b', bool), ("n", int)])

    def test_copy_menu_equivalence_and_authorization(self):
        event = {
            "route": "receipt_items", "complete": True, "array": "/runs",
            "length": 2, "positions": {"last": 1},
            "fields": {"/runs/1": {"line": 41, "count": 3, "text": "  字段\n"}},
        }
        schema = {"片段": "字符串", "下标": "整数"}
        raw = "取末项。仅返回 JSON " + json.dumps(schema, ensure_ascii=False)
        encoded = "取末项。仅返回 JSON " + json.dumps(schema)
        self.assertIsNone(copy.variants(encoded, event))
        for mode in (False, True):
            expected = copy.variants(raw, event, approved_copy=True, references=mode)
            self.assertIsNotNone(expected)
            got = copy.variants(encoded, event, approved_copy=True, references=mode)
            self.assertEqual(got, expected)
        result = copy.guarded(encoded, event, approved_copy=True)
        self.assertIsNotNone(result)
        self.assertIn({"片段": "  字段\n", "下标": 41}, result[3])

    def test_bad_templates_do_not_gain_types(self):
        for template in (
            r'{"\u006fp":"\u0069nt"}',
            r'{"x":int,"\u0078":"\u0062ool"}',
            r'{"x":"\u0066loat"}',
            r'{"x":"\u6570\u5b57"}',
            r'{"x":"\u0078"}',
            r'{"x":"\\u0069nt"}',
            r'{"x":"\uZZZZnt"}',
            r'{"x":"\uD800"}',
            r'{"x":"\u0022int\u0022"}',
            r'{"x":"\u0069nt","y":null}',
            r'{"x":"\u0069nt","y":true}',
            r'{"x":"\u0069nt","y":-5}',
            r'{"x":"\u0069nt","y":int,"z":bool,"extra":string}',
            r'{"x":\u0069nt}',
            r'{"x":{"y":"\u0069nt"}}',
        ):
            with self.subTest(template=template):
                self.assertIsNone(copy.layout("Return JSON " + template))


if __name__ == "__main__":
    unittest.main()
