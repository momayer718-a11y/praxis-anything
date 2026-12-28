"""Black-box checks for direct dependencies of explicitly named functions."""

import unittest

import route_source
import route_symbols


class PrivateConstantTests(unittest.TestCase):
    def test_python_dependencies_and_physical_ranges(self):
        for name in ("DEFAULT", "_DEFAULT", "__Scale2", "___Z"):
            source = (
                f"{name}: int = (\r\n    23\r\n)\r\n"
                "# gap\u2028still one physical line\r\n# gap\r\n"
                "BASE = 2\r\n# gap\r\n# gap\r\n"
                "def _step(n):\r\n    return n + 1\r\n# gap\r\n# gap\r\n"
                f"def read_rate():\r\n    return _step({name}) + BASE"
            )
            request = {"goal": "Explain read_rate()", "files": {"rates.py": source}}
            for policy in ("symbol", "auto"):
                with self.subTest(name=name, policy=policy):
                    result = route_source.prepare(request, policy)
                    self.assertEqual(
                        result["ranges"]["rates.py"], [(1, 3), (6, 6), (9, 10), (13, 14)]
                    )
                    self.assertEqual(result["total_lines"], 14)
                    self.assertIn(f"{name}: int = (\r\n    23\r\n)\r\n", result["view"])
                    self.assertTrue(result["view"].endswith(f"return _step({name}) + BASE"))

    def test_rust_and_shell_references(self):
        for path, definition, body in (
            ("cap.rs", "const __MAX: usize = 8;", "fn read_cap() -> usize { __MAX }"),
            ("cap.sh", "_DEFAULT=8", 'read_cap() { echo "${_DEFAULT}"; }'),
        ):
            with self.subTest(path=path):
                files = {path: definition + "\n" * 6 + body + "\n"}
                selected = route_symbols.symbol("Inspect read_cap", files)
                self.assertEqual(selected[path], [(1, 1), (7, 7)])

    def test_private_lowercase_and_identifier_fragments_are_not_dependencies(self):
        source = (
            "_cache = 1\n__private = 2\n_LIMIT = 3\nLIMIT = 4\n__RATE = 5\n"
            "\n\n"
            "def read_rate(user_LIMIT, _LIMIT_EXT, __RATE2):\n"
            "    return _cache + __private + user_LIMIT + _LIMIT_EXT + __RATE2\n"
        )
        selected = route_symbols.symbol("Inspect read_rate", {"rates.py": source})
        self.assertEqual(selected["rates.py"], [(8, 9)])

    def test_dependency_line_and_character_limits(self):
        for name in ("DATA", "_DATA"):
            for lines, chars, keep in ((40, 2400, True), (41, 2400, False), (40, 2401, False)):
                with self.subTest(name=name, lines=lines, chars=chars):
                    rows = [f"{name} = ("] + ["    #"] * (lines - 2) + [")"]
                    rows[1] += "x" * (chars - sum(map(len, rows)))
                    rows.extend([""] * 12 + [f"def load_data(): return {name}"])
                    files = {"data.py": "\n".join(rows)}
                    expected = ([(1, lines)] if keep else []) + [(len(rows), len(rows))]
                    selected = route_symbols.symbol("Inspect load_data", files)
                    self.assertEqual(selected["data.py"], expected)

    def test_explicit_lines_retain_the_requested_context(self):
        source = (
            "_DEFAULT = 8\n" + "# unrelated padding\n" * 40 + "# requested marker\n"
            + "# unrelated padding\n" * 40 + "def read_cap(): return _DEFAULT\n"
        )
        files = {"src/cap.py": source}
        for at in ("L42", "src/cap.py:42", "第42行"):
            goal = f"Inspect read_cap at {at}"
            for policy in ("symbol", "auto"):
                with self.subTest(at=at, policy=policy):
                    result = route_source.prepare({"goal": goal, "files": files}, policy)
                    self.assertIn("# requested marker", result["view"])
                    self.assertEqual(result["ranges"], route_symbols.adaptive(goal, files))

    def test_three_declarations_and_exactly_two_hundred_lines_fit(self):
        rows = []
        expected = []
        for i, length in enumerate((40, 40, 40, 40, 37)):
            expected.append((len(rows) + 1, len(rows) + length))
            rows.extend([f"_PART{i} = ("] + ["    1,"] * (length - 2) + [")", "", ""])
        rows.extend(["# unrelated padding"] * 60)
        names = ["read_first", "read_middle", "read_last"]
        for name, value in zip(names, ["_PART0, _PART1", "_PART2, _PART3", "_PART4"]):
            rows.append(f"def {name}(): return {value}")
            expected.append((len(rows), len(rows)))
            rows.extend(["", ""])
        files = {"data.py": "\n".join(rows)}
        selected = route_symbols.symbol("Inspect " + " and ".join(names), files)
        self.assertEqual(selected["data.py"], expected)

    def test_declaration_and_total_line_limits_keep_the_adaptive_fallback(self):
        names = [f"read_value_{i}" for i in range(4)]
        many = "\n\n\n".join(f"def {name}(): return _DEFAULT" for name in names)
        constants = [f"_ITEM{i}" for i in range(5)]
        large = "\n\n\n".join(f"{name} = (\n" + "    1,\n" * 38 + ")" for name in constants)
        padding = "\n" + "# unrelated padding\n" * 70
        for goal, source in (
            ("Inspect " + " and ".join(names), "# read_value_0\n_DEFAULT = 3" + padding + many),
            ("Inspect read_all", large + padding + f"def read_all(): return {', '.join(constants)}"),
        ):
            with self.subTest(goal=goal):
                files = {"data.py": source}
                self.assertEqual(route_symbols.symbol(goal, files), route_symbols.adaptive(goal, files))


if __name__ == "__main__":
    unittest.main()
