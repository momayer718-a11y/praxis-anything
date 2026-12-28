"""Synthetic, model-free tests for source_focus."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import route_source as source_route
import route_symbols as source_focus


def gap(label="filler", n=22, prefix="    #"):
    return "".join(f"{prefix} {label} {i} in this unrelated example\n" for i in range(n))


class NamedFunctionTests(unittest.TestCase):
    def test_closing_brace_inside_a_statement(self):
        for path, head, next_line in (
            ("a.rs", 'fn copy_limit() -> usize { let _ = "}";', "    12"),
            ("a.rs", "fn copy_limit() -> usize { let _ = /* } */ 1;", "    12"),
            ("a.sh", "copy_limit() { local n='}';", '    echo "$n"'),
        ):
            text = head + "\n" + next_line + "\n}\n" + gap(prefix="#")
            for policy in ("symbol", "auto"):
                with self.subTest(head=head, policy=policy):
                    request = {"files": {path: text}, "goal": "Inspect copy_limit"}
                    self.assertEqual(
                        source_route.prepare(request, policy)["ranges"][path], [(1, 3)]
                    )

    def test_private_constant_is_a_direct_dependency(self):
        for name in ("_DEFAULT", "__Max2"):
            source = (
                f"{name}: int = 33\n\n\n"
                "_arg = 7\n\n\n"
                "DEFAULT = 9\n\n\n"
                f"def check_status(_arg):\n    return {name} + _arg\n"
            )
            question = {"goal": "What does check_status() return?", "files": {"a.py": source}}
            for policy in ("symbol", "auto"):
                with self.subTest(name=name, policy=policy):
                    result = source_route.prepare(question, policy)
                    self.assertEqual(result["ranges"]["a.py"], [(1, 1), (10, 11)])

    def test_unicode_identifier_is_not_a_private_constant(self):
        for name in ("π_DEFAULT", "cafe\u0301_DEFAULT", "cafe\u00b7_DEFAULT", "_DEFAULT\u0301"):
            self.assertTrue(name.isidentifier())
            source = "_DEFAULT = 4\n" + "\n" * 20 + f"def read_value({name}):\n    return {name}\n"
            question = {"goal": "What does read_value() return?", "files": {"a.py": source}}
            for policy in ("symbol", "auto"):
                with self.subTest(name=name, policy=policy):
                    result = source_route.prepare(question, policy)
                    self.assertEqual(result["ranges"]["a.py"], [(22, 23)])
            self.assertEqual(source_focus.select(question["goal"], question["files"])["a.py"],
                             [(22, 23)])

    def test_shared_terms_are_not_locators(self):
        many = "    # result, status, exit_code and stderr are ordinary properties\n" * 140
        source = (
            "DEFAULT = 4\n"
            + gap(prefix="#")
            + "def helper(n):\n    return n+1\n"
            + gap(prefix="#")
            + "def noise():\n"
            + many
            + "    return 0\n"
            + gap(prefix="#")
            + "def check_status():\n    return helper(DEFAULT)\n"
        )
        files = {"signals.py": source}
        goal = "What is check_status testing? Include exit_code, status, stderr and result."
        ranges = source_focus.symbol(goal, files)
        from route_source import render

        body = render(files, ranges)
        for name in ("def check_status()", "def helper(n)", "DEFAULT = 4"):
            self.assertIn(name, body)
        self.assertNotIn("def noise()", body)
        self.assertNotIn("ordinary properties", body)

    def test_keep_second_short_name(self):
        text = (
            "fn act() -> usize {\n    5\n}\n"
            + gap(prefix="//")
            + "fn check_contract() {\n    assert!(true);\n}\n"
            + gap(prefix="//")
        )
        files = {"flow.rs": text}
        selected = source_focus.symbol("对比 act 和 check_contract 的行为", files)
        self.assertEqual(selected["flow.rs"], [(1, 3), (26, 28)])

    def test_path_line_survives_an_explicit_function_name(self):
        text = "def useful_task(): return 42\n" + gap(n=100, prefix="#")
        files = {"src/app.py": text}
        self.assertEqual(source_focus.symbol("Inspect useful_task", files)["src/app.py"], [(1, 1)])
        for at in ("app.py:75", "src/app.py:75-76", "L75", "line 75", "第75行"):
            with self.subTest(at=at):
                goal = f"Inspect useful_task at {at}"
                ranges = source_focus.symbol(goal, files)
                self.assertEqual(ranges, source_focus.select(goal, files))
                self.assertIn("# filler 73 ", source_route.render(files, ranges))

    def test_ambiguous_names_and_explicit_lines(self):
        src = "def useful_task(): pass\n" + gap(prefix="#") + "def useful_task(): return 42\n"
        one = {"dup.py": src}
        for goal, files in [
            ("Inspect useful_task", one),
            ("Inspect useful_task at line 12", one),
            ("Inspect useful_task", {**one, "support.py": "def helper(): return 1"}),
            ("Review the variable name", one),
        ]:
            self.assertEqual(source_focus.symbol(goal, files), source_focus.adaptive(goal, files))


class FocusTests(unittest.TestCase):
    def excerpts(self, goal, files, shorter=True):
        initial = source_route.select(goal, files)
        actual = source_focus.select(goal, files)
        if shorter:

            def size(result):
                return sum(b - a + 1 for spans in result.values() for a, b in spans)

            self.assertLess(size(actual), size(initial))
        self.assertEqual(files.keys(), actual.keys())
        out = {}
        for p, spans in actual.items():
            rows = source_route.physical_lines(files[p])
            prev = -1
            for a, b in spans:
                self.assertTrue(prev + 1 < a <= b <= len(rows))
                prev = b
            out[p] = "\n".join(line for a, b in spans for line in rows[a - 1 : b])
        return out

    def test_rust_literal_and_condition(self):
        gap_rs = gap(prefix="    //")
        src = (
            "pub fn check(input: u32) -> Result<(), String> {\n"
            + gap_rs
            + "    if input == 0 {\n"
            + gap("comment", 8, "        //")
            + '        return Err("cannot process empty input".into());\n    }\n'
            + gap_rs
            + "    Ok(())\n}\n"
        )
        got = self.excerpts(
            'Why does `check` report "cannot process empty input"?', {"a.rs": src}
        )["a.rs"]
        self.assertIn("pub fn check", got)
        self.assertIn("if input == 0", got)
        self.assertIn("cannot process empty input", got)
        self.assertNotIn("filler 12", got)

    def test_toml_array_and_table(self):
        src = (
            "[client]\n"
            + gap(prefix="#")
            + "allowed_hosts = [\n"
            + "\n".join(f'  "server{i}",' for i in range(10))
            + "\n]\n"
            + gap(prefix="#")
            + "[other]\nlevel = 1"
        )
        got = self.excerpts("列出 `client.allowed_hosts` 的值", {"app.toml": src})["app.toml"]
        self.assertIn("[client]", got)
        self.assertIn('"server9"', got)
        self.assertIn("]", got)
        self.assertNotIn("[other]", got)

    def test_cross_file_called_helper_and_limit(self):
        src = "def run_job(x):\n    return cap(x)\n"
        support = (
            "LIMIT = 133\n"
            + gap(prefix="#")
            + "def cap(x):\n    return min(x, LIMIT)\n"
            + gap(prefix="#")
            + "def other(): return 8\n"
        )
        got = self.excerpts("解释 run_job 的行为", {"entry.py": src, "support.py": support})
        self.assertIn("return cap(x)", got["entry.py"])
        self.assertIn("LIMIT = 133", got["support.py"])
        self.assertIn("return min(x, LIMIT)", got["support.py"])
        self.assertNotIn("def other", got["support.py"])

    def test_markdown_duplicate_anchors(self):
        src = (
            "# Options\n"
            + gap(prefix="-")
            + "Use `--fast-mode` on Linux.\n"
            + gap(prefix="-")
            + "## Windows\n"
            + gap(prefix="-")
            + "No `--fast-mode` on Windows.\n"
        )
        got = self.excerpts("Where is --fast-mode supported?", {"cli.md": src})["cli.md"]
        for text in ("# Options", "Linux.", "## Windows", "on Windows."):
            self.assertIn(text, got)

    def test_named_symbol_without_narrower_anchor_keeps_body(self):
        src = "def parse_entries():\n" + gap() + "    return 37\n" + gap(prefix="#")
        got = self.excerpts("Explain parse_entries().", {"x.py": src}, False)["x.py"]
        self.assertIn("filler 10", got)
        self.assertIn("return 37", got)

    def test_unknown_goal_or_explicit_lines_preserve_baseline(self):
        files = {"empty": "", "a.py": "def run_once():\n" + gap() + "    pass\n"}
        for goal in ("只回答 JSON", "第1至11行", "Inspect a.py:9", "L12-L15", "Explain `absent`."):
            self.assertEqual(source_focus.select(goal, files), source_route.select(goal, files))

    def test_no_clue_cannot_seed_a_cross_file_cut(self):
        files = {"a.py": "send()\n", "b.py": "def send(): pass\n" + gap(prefix="#")}
        for q in ("两个文件的职责", '返回 JSON {"label":"unrelated example"}'):
            self.assertEqual(source_focus.select(q, files), source_route.select(q, files))

    def test_unrelated_second_file_falls_back(self):
        files = {"a.py": "def run_job(): pass\n", "b.toml": "[other]\n" + gap(prefix="#")}
        got = source_focus.select("说明 run_job", files)
        self.assertEqual(got["b.toml"], source_route.select("说明 run_job", files)["b.toml"])

    def test_rust_attributes_and_match_arm_with_schema(self):
        src = (
            "/// First line.\n/// Second.\n/// Third.\n#[inline]\nfn parse(mode: &str) -> u32 {\n"
            "    match mode {\n"
            + gap(prefix="        //")
            + '        "quick_mode" => {\n            14\n        }\n'
            + gap(prefix="        //")
            + "        _ => 5,\n    }\n}\n"
        )
        q = 'What does `quick_mode` return? JSON {"value":0}'
        got = self.excerpts(q, {"a.rs": src})["a.rs"]
        self.assertIn("fn parse", got)
        self.assertIn("14", got)
        self.assertIn("quick_mode", got)

    def test_chinese_phrase(self):
        src = gap(prefix="#") + "echo '用户输入为空'\n" + gap(prefix="#")
        got = self.excerpts("什么时候显示“用户输入为空”？", {"a.sh": src})["a.sh"]
        self.assertIn("用户输入为空", got)


if __name__ == "__main__":
    unittest.main()
