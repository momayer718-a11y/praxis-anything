"""Synthetic evidence checks, with no dependency on a checkout or a model."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from route_source import physical_lines, prepare, select


def filler(prefix="#"):
    return "".join(f"{prefix} irrelevant row {i} and unrelated notes\n" for i in range(40))


def read(goal, files):
    picked = select(goal, files)
    assert list(picked) == list(files)
    excerpt = {}
    for path, spans in picked.items():
        rows = physical_lines(files[path])
        prev = -1
        for lo, hi in spans:
            assert prev + 1 < lo <= hi <= len(rows)
            prev = hi
        excerpt[path] = "\n".join(s for lo, hi in spans for s in rows[lo - 1 : hi])
    return excerpt


class AdapterTests(unittest.TestCase):
    def test_opening_line_can_contain_complete_statements(self):
        for path, source in (
            ("run.sh", 'copy_limit() { local n=12;\n    echo "$n"\n}\n'),
            (
                "src/lib.rs",
                "fn copy_limit(enabled: bool) -> usize { if enabled { return 9; }\n    12\n}\n",
            ),
        ):
            for mode in ("symbol", "auto"):
                observed = prepare({"goal": "Inspect copy_limit", "files": {path: source}}, mode)
                self.assertEqual(observed["ranges"][path], [(1, 3)])
                self.assertIn(source, observed["view"])

    def test_auto_uses_scope_and_bytes(self):
        code = filler() + "def find_contract(): return True\n" + filler()
        x = {"goal": "How does find_contract work?", "files": {"a.py": code}}
        self.assertEqual(prepare(x, "auto")["ranges"], prepare(x, "symbol")["ranges"])
        self.assertLess(prepare(x, "auto")["selected_lines"], 5)
        x["files"]["b.py"] = "pass\n"
        result = prepare(x, "auto")
        self.assertEqual(result["selected_lines"], result["total_lines"])
        x["files"]["b.py"] = "中\n" * 8300
        self.assertEqual(prepare(x, "auto")["ranges"], prepare(x, "task")["ranges"])
        self.assertLess(prepare(x, "auto")["selected_lines"], prepare(x, "auto")["total_lines"])

    def test_input_only(self):
        line = "def selected_value():\r\n    return 17\r\n"
        files = {"../unopened.py": filler() + line + filler(), "empty": ""}
        result = prepare({"goal": "Locate selected_value()", "files": files})
        self.assertEqual(result["ranges"], {"../unopened.py": [(41, 42)], "empty": []})
        self.assertEqual((result["selected_lines"], result["total_lines"]), (2, 82))
        self.assertIn(line, result["view"])

    def test_bad_scopes(self):
        for files in (
            {},
            {"\r\nnew.txt": "test"},
            {"test": "x\0"},
            {"name": None},
            {"\ud800": "invalid label"},
            {"big": "x" * 8193},
            {"big": ("\n" * 256 + "test") * 1024},
            {str(i): "ok" for i in range(9)},
        ):
            with self.assertRaises(ValueError):
                prepare({"goal": "find line 2", "files": files})
        for extra in ({"command": "x"}, {"goal": " "}, {"goal": "\ud800"}):
            with self.assertRaises(ValueError):
                prepare({"goal": "read", "files": {"x": "v"}, **extra})

    def test_cli(self):
        cmd = [sys.executable, "-B", str(SCRIPTS / "route_source.py"), "--policy", "adaptive"]
        payload = {"goal": "描述 test_goal", "files": {"tests/a.py": "def test_goal(): pass\n"}}
        raw = json.dumps(payload).encode()
        proc = subprocess.run(cmd, input=raw, capture_output=True, check=True, timeout=10)
        result = json.loads(proc.stdout)
        self.assertEqual(result["policy"], "adaptive")
        self.assertEqual(result["ranges"], {"tests/a.py": [[1, 1]]})
        for data in (b'{"goal":"x","files":{"k":"one","k":"two"}}', b"\xff", b"x" * 524289):
            rejected = subprocess.run(
                cmd, input=data, capture_output=True, check=False, timeout=10
            )
            self.assertEqual(rejected.returncode, 2)
            self.assertEqual(rejected.stdout, b"")


class SourceRouteTests(unittest.TestCase):
    def test_small_or_missing_anchor(self):
        blob = filler() + "def other(): return 0\n"
        files = {"a.py": blob, "empty": "", "tiny.rs": "fn one() {}\nfn two() {}"}
        self.assertEqual(
            select('解释整体行为，返回 JSON {"other": true}', files),
            {"a.py": [(1, 41)], "empty": [], "tiny.rs": [(1, 2)]},
        )
        self.assertEqual(select("What does `one` do?", files)["tiny.rs"], [(1, 2)])

    def test_rust_item_attributes_and_dependencies(self):
        gap = filler("//")
        src = (
            "pub const LIMIT: usize = 12;\n"
            + gap
            + "fn smaller(v: usize) -> usize {\n    v.min(8)\n}\n"
            + gap
            + "/// Apply a cap.\n#[inline]\npub(crate) fn cap_input(\n    size: usize,\n) -> usize {\n"
            "    smaller(size.min(LIMIT))\n}\n" + gap + "fn unrelated() {}"
        )
        got = read("说明 cap_input 的限制。", {"src/lib.rs": src})["src/lib.rs"]
        for expected in ("Apply a cap", "#[inline]", "LIMIT: usize = 12", "v.min(8)", "size.min"):
            self.assertIn(expected, got)
        self.assertNotIn("irrelevant", got)

    def test_python_nested_method_and_decorator(self):
        src = (
            filler() + "class Parser:\n    @staticmethod\n    async def run_one(path):\n"
            "        return path.suffix\n" + filler() + "def other(): pass\n"
        )
        got = read("What does `run_one` return?", {"input.py": src})["input.py"]
        self.assertIn("@staticmethod", got)
        self.assertIn("return path.suffix", got)
        self.assertNotIn("irrelevant", got)

    def test_toml_qualified_table(self):
        src = (
            "[env]\n" + filler() + "[target.x86_64]\nopt_level = 3\nfeatures = ['a']\n"
            "[other]\n" + filler()
        )
        got = read("target.x86_64的 opt_level 是多少？", {"test.toml": src})["test.toml"]
        self.assertIn("[target.x86_64]", got)
        self.assertIn("opt_level = 3", got)
        self.assertNotIn("[other]", got)

    def test_markdown_section(self):
        src = (
            "# Manual\n"
            + filler("-")
            + "## Options\nUse --keep-alive.\nTimeout is 30 s.\n## FAQ\n"
            + filler("-")
        )
        got = read("What does `--keep-alive` do?", {"guide.md": src})["guide.md"]
        self.assertIn("## Options", got)
        self.assertIn("Timeout is 30 s.", got)
        self.assertNotIn("FAQ", got)

    def test_shell(self):
        src = (
            filler()
            + 'launch_job() {\n  if test "$1" = yes; then\n    echo ok\n  fi\n}\n'
            + filler()
        )
        got = read("检查 launch_job 的参数", {"go.sh": src})["go.sh"]
        self.assertIn("echo ok", got)
        self.assertNotIn("irrelevant", got)

    def test_explicit_lines_and_bounds(self):
        src = filler() * 4
        for q in ["L1-L3, L155-L160", "lines 1 to 3 and lines 155-160", "第1至3行和第155至160行"]:
            self.assertEqual(select(q, {"notes": src}), {"notes": [(1, 6), (152, 160)]})

    def test_reference_across_files(self):
        a = filler() + "def run_one():\n    return fetch_limit()\n" + filler()
        b = (
            "def fetch_limit():\n    return 47\n"
            + filler()
            + "def test_one():\n    assert run_one() == expected\n"
            + filler()
        )
        got = read("Trace run_one() across both files.", {"a.py": a, "b.py": b})
        self.assertIn("return 47", got["b.py"])
        self.assertIn("assert run_one()", got["b.py"])
        self.assertNotIn("irrelevant", got["b.py"])

    def test_ordinal_and_json_schema_are_not_evidence(self):
        src = "fn check(ok: bool) {}\n" + filler("//")
        for goal in ["第 2 个参数怎么用？", '只返回 JSON {"ok":"bool","check":"int"}']:
            self.assertEqual(select(goal, {"a.rs": src}), {"a.rs": [(1, 41)]})

    def test_apostrophe_and_short_quoted_term(self):
        src = "## Staging\nCall go now.\n## Elsewhere\n" + filler("-")
        got = read("What's `go`?", {"a.md": src})["a.md"]
        self.assertIn("Call go now", got)
        self.assertNotIn("Elsewhere", got)

    def test_heading_keeps_descendants_and_ignores_fenced_comments(self):
        src = (
            "# Guide\n## Limits\n~~~sh\n# example\necho 5\n~~~\n### Errors\nExit 2.\n"
            "## Install\n" + filler("-")
        )
        got = read("See `Limits`", {"a.md": src})["a.md"]
        self.assertIn("Exit 2.", got)
        self.assertNotIn("Install", got)

    def test_fence_with_trailing_text_cannot_close_an_example(self):
        for fence in ("~~~", "```"):
            section = (
                f"## Options\n{fence}txt\n{fence}more\n## Example\n"
                f"{fence}\u2028\n## Still a literal example\n"
                f"{fence}{fence} \t\n### Details\nCount 10.\n"
            )
            src = "# Guide\n" + section + "## Install\n" + filler("-")
            got = read("Read `Options`", {"a.md": src})["a.md"]
            self.assertIn(f"{fence}\u2028\n## Still a literal example", got)
            self.assertIn("Count 10.", got)
            self.assertNotIn("Install", got)

    def test_legacy_fence_label_and_bare_cr_are_data(self):
        section = (
            "## Examples\n```text `label`\n## Literal\n```\r \n"
            "## Still inside\n``` \t\n### Details\nCount 10.\n"
        )
        text = section + "## Install\n" + filler("-")
        got = read("Read `Examples`", {"a.md": text})["a.md"]
        self.assertIn("## Still inside", got)
        self.assertIn("Count 10.", got)
        self.assertNotIn("Install", got)

    def test_markdown_control_data_after_fence_is_not_padding(self):
        section = "# Target\n~~~txt\n~~~\x1c\n# Literal\nbody\n~~~\n## Child\nchild\n"
        source = section + "# Next\n" + "padding\n" * 100
        result = prepare({"goal": "Read 'Target'", "files": {"x.md": source}})
        self.assertEqual(result["ranges"]["x.md"], [(1, 8)])
        self.assertIn(section, result["view"])
        self.assertNotIn("# Next", result["view"])

    def test_section_keeps_legacy_nonbreaking_heading_separator(self):
        section = "#\u00a0Target\n" + "body\n" * 19
        source = section + "# Next\n" + "padding\n" * 100
        result = prepare({"goal": "Read 'Target'", "files": {"x.md": source}})
        self.assertEqual(result["ranges"]["x.md"], [(1, 20)])
        self.assertIn(section, result["view"])
        self.assertNotIn("# Next", result["view"])

    def test_inline_backticks_do_not_hide_the_next_heading(self):
        for delimiter in ("```", "````"):
            section = f"# Target\n{delimiter}alpha{delimiter}\n\n{delimiter}beta{delimiter}  \n"
            text = section + "# Peer\n" + "filler text\n" * 90
            result = prepare({"goal": "Read 'Target'", "files": {"a.md": text}})
            self.assertEqual(result["ranges"]["a.md"], [(1, 4)])
            self.assertIn(section, result["view"])
            self.assertNotIn("# Peer", result["view"])

    def test_second_hop_constant(self):
        src = (
            "SIZE = 7\n"
            + filler()
            + "def clamp(x): return min(x, SIZE)\n"
            + filler()
            + "def parse_all(data): return clamp(len(data))\n"
            + filler()
        )
        got = read("parse_all 的返回值", {"a.py": src})["a.py"]
        self.assertIn("SIZE = 7", got)
        self.assertNotIn("irrelevant", got)

    def test_path_line_and_case_normalization(self):
        src = filler("//") + "fn dry_run() {}\n" + filler("//")
        self.assertEqual(select("src/a.rs:42", {"src/a.rs": src})["src/a.rs"], [(39, 45)])
        got = read("What handles --dry-run?", {"src/a.rs": src})["src/a.rs"]
        self.assertIn("dry_run", got)
        self.assertNotIn("irrelevant", got)

    def test_no_anchor_and_bad_syntax(self):
        src = filler() + "def unfinished(\n"
        self.assertEqual(select("What does the file do?", {"a.py": src}), {"a.py": [(1, 41)]})
        self.assertIn("unfinished", read("Find `unfinished`", {"a.py": src})["a.py"])


if __name__ == "__main__":
    unittest.main()
