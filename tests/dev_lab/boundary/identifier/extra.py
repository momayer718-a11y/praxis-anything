import unittest

import route_symbols


def packet_source(expression, helper_body="value"):
    return "\n\n\n".join([
        "_DEFAULT = 8",
        "MAX = 90",
        "def decode(value):\n    return value",
        "def collect(value):\n    return " + helper_body,
        "def examine_packet(value):\n    return " + expression,
        "def idle():\n    return 0",
    ])


class IdentifierReferences(unittest.TestCase):
    def check_ranges(self, source, expected):
        files = {"packet.py": source}
        selections = {
            "symbol": route_symbols.symbol("examine_packet()", files),
            "select": route_symbols.select("examine_packet()", files),
        }
        self.assertEqual(files, {"packet.py": source})
        self.assertEqual(selections, {
            "symbol": {"packet.py": expected},
            "select": {"packet.py": expected},
        })

    def test_decomposed_name_does_not_reference_private_suffix(self):
        self.check_ranges(packet_source("cafe\u0301_DEFAULT"), [(15, 16)])

    def test_precomposed_name_and_extended_callee_stay_whole(self):
        self.check_ranges(packet_source("caf\u00e9_DEFAULT + decode\u0301(value)"), [(15, 16)])

    def test_constant_is_only_a_prefix_before_a_combining_mark(self):
        self.check_ranges(packet_source("MAX\u0301tail"), [(15, 16)])

    def test_call_suffix_after_combining_mark_is_unrelated(self):
        self.check_ranges(packet_source("cafe\u0301decode(value)"), [(15, 16)])

    def test_connector_and_middle_dot_continue_identifiers(self):
        expression = "hdr\u203fdecode(value) + MAX\u00b7count + data\u00b7_DEFAULT"
        self.check_ranges(packet_source(expression), [(15, 16)])

    def test_real_private_constant_and_nested_calls(self):
        expression = "collect (decode(value)) + _DEFAULT + MAX"
        self.check_ranges(packet_source(expression), [(1, 1), (4, 4), (7, 8), (11, 12), (15, 16)])

    def test_real_references_after_misleading_fragments(self):
        expression = "part\u203f_DEFAULT + _DEFAULT + slot\u00b7decode(value) + decode(value)"
        self.check_ranges(packet_source(expression), [(1, 1), (7, 8), (15, 16)])

    def test_select_checks_identifiers_in_a_direct_helper(self):
        code = packet_source("collect(value)", "value + cafe\u0301_DEFAULT + MAX")
        self.assertEqual(route_symbols.select("examine_packet()", {"packet.py": code}),
                         {"packet.py": [(4, 4), (11, 12), (15, 16)]})

    def test_ranges_use_physical_lines_and_preserve_original_text(self):
        code = "# cafe\u0301\u2028notes\fcontinued\r\n" + packet_source(
            "collect(value) + _DEFAULT"
        ).replace("\n", "\r\n")
        self.check_ranges(code, [(2, 2), (12, 13), (16, 17)])

    def test_symbol_respects_helper_line_and_character_budgets(self):
        code = "\n\n\n".join([
            "def short():\n    return 0",
            "def long_body():\n" + "    pass\n" * 39 + "    return 1",
            "def long_text():\n    return '" + "x" * 2500 + "'",
            "def examine_packet():\n    return short(), long_body(), long_text()",
        ])
        self.assertEqual(route_symbols.symbol("examine_packet()", {"packet.py": code}),
                         {"packet.py": [(1, 2), (52, 53)]})


if __name__ == "__main__":
    unittest.main()
