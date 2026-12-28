"""Offline regression checks for physical line numbers and their Git evidence."""

import unittest
from unittest.mock import Mock, patch

from review_reader import ReviewReader, diff_ranges
from route_source import prepare
from snapshot_bank import Case, ReceiptBank, SourceBank, git_read
from source_study import coverage
from source_view import Reader, physical_lines

DATA = "first\u2028second\u2029third\fmore\vtext\x85next\rbare"


class PhysicalLines(unittest.TestCase):
    def test_terminators_and_lossless_render(self):
        for text, expected in (
            ("", []),
            ("\n", [""]),
            ("a\n\n", ["a", ""]),
            ("\r\nb\r\n", ["", "b"]),
            (DATA + "\r\nfinal\r", [DATA, "final\r"]),
            (DATA + "\n\nlast", [DATA, "", "last"]),
        ):
            with self.subTest(text=text):
                self.assertEqual(physical_lines(text), expected)
                raw = physical_lines(text, keepends=True)
                self.assertEqual(len(raw), len(expected))
                self.assertEqual("".join(raw), text)
                result = prepare({"goal": "read", "files": {"notes": text}})
                self.assertEqual(result["total_lines"], len(expected))
                self.assertEqual(result["selected_lines"], len(expected))
                self.assertTrue(result["view"].endswith(text))

    def test_non_lf_separators_do_not_reset_the_line_budget(self):
        long_line = "a" * 4096 + "\f" + "b" * 4096
        with self.assertRaises(ValueError):
            prepare({"goal": "read", "files": {"notes": long_line}})

    def test_python_anchors_keep_physical_coordinates(self):
        preface = ("# " + DATA + "\r\n") * 35
        body = "def target_function():\r\n    return 17"
        for policy in ("task", "adaptive", "symbol"):
            with self.subTest(policy=policy):
                request = {"goal": "Inspect target_function", "files": {"app.py": preface + body}}
                result = prepare(request, policy)
                self.assertEqual(result["ranges"], {"app.py": [(36, 37)]})
                self.assertEqual(result["view"], "--- app.py lines 36-37 of 37 ---\n" + body)

    def test_range_find_and_whole_share_one_numbering(self):
        text = "padding\r\n" * 30 + DATA + "\r\n" + "tail\n" * 15 + "end"
        reader = Reader("read", {"notes": text})
        queries = [
            ({"view": "range", "start": 31, "end": 31}, (31, 31), DATA + "\r\n"),
            ({"view": "find", "literal": "first\u2028second"}, (21, 41), DATA + "\r\n"),
            ({"view": "whole"}, (1, 47), text),
            ({"view": "range", "start": 47, "end": 99}, (47, 47), "end"),
        ]
        for args, span, fragment in queries:
            ok, data = reader.tool("read_source", args)
            self.assertTrue(ok)
            self.assertEqual(reader.calls[-1]["spans"], {"notes": [span]})
            self.assertIn(fragment, data)

    def test_unified_diff_with_crlf_and_unterminated_tail(self):
        files = {"before": DATA + "\r\nold\fend", "after": DATA + "\r\nnew\u2028end"}
        marker = "\n\\ No newline at end of file\n"
        patch_text = (
            "diff --git a/before b/after\nindex ab..cd 100644\n--- a/before\n+++ b/after\n"
            "@@ -1,2 +1,2 @@\n " + DATA + "\r\n-old\fend" + marker + "+new\u2028end" + marker
        )
        self.assertEqual(diff_ranges(patch_text, files), {k: [(1, 2)] for k in files})
        with self.assertRaises(ValueError):
            diff_ranges(patch_text.replace("\r\n", "\n"), files)
        reader = ReviewReader(None, None, "read", {**files, "before": ""})
        with patch("review_reader.command", return_value="\n--- after ---\n" + files["after"]):
            ok, view = reader.tool("read_versions", {"view": "both"})
        self.assertTrue(ok)
        self.assertTrue(view.endswith(files["after"]))
        self.assertEqual(reader.calls[0]["spans"], {"before": [], "after": [(1, 2)]})


class EvidenceBindings(unittest.TestCase):
    def bank(self, other, *, path="b.py", blobs=None):
        evidence = {"a.py": {1: "alpha"}, path: other}
        case = ("test", f"read a.py and {path}, return value", {"value": 1}, evidence)
        return SourceBank((case,), "unused", blobs)

    def test_partial_or_empty_evidence_fails_before_read(self):
        bad = ({}, {1: ()}, {1: []}, {1: " "}, {1: ("ok", "")}, {0: "bad"}, {True: "bad"})
        invalid = [self.bank(citations) for citations in bad]
        invalid.extend(
            [
                self.bank({1: "ok"}, path="z/../bad"),
                self.bank({1: "ok"}, blobs={"a.py": "digest"}),
            ]
        )
        for bank in invalid:
            with self.subTest(bank=bank), patch("snapshot_bank.git_read") as git:
                with self.assertRaises(ValueError):
                    bank.sources("unused")
                git.assert_not_called()
                data = Mock()
                with self.assertRaises(ValueError):
                    bank.checked_cases({"a.py": data, "b.py": data})
                data.decode.assert_not_called()

    def test_missing_or_surplus_source_rejected(self):
        bank = self.bank({1: "ok"})
        for files in ({"a.py": b"alpha"}, {"a.py": b"alpha", "b.py": b"ok", "extra": b"x"}):
            with self.assertRaises(ValueError):
                bank.checked_cases(files)

    def test_quote_order_and_coverage_use_physical_lines(self):
        bank = self.bank({1: ("second", "more"), 2: "last"})
        files = {"a.py": "alpha\r\n", "b.py": DATA + "\r\nlast"}
        (case,) = bank.checked_cases({p: text.encode() for p, text in files.items()})
        self.assertEqual([r["quote"] for r in case["proof"]], ["alpha", "second", "more", "last"])
        calls = [{"ok": True, "spans": {"a.py": [(1, 1)], "b.py": [(1, 1)]}}]
        self.assertEqual(coverage(case, files, calls), [3])
        calls.append({"ok": True, "spans": {"b.py": [(2, 2)]}})
        self.assertEqual(coverage(case, files, calls), [])

    def test_receipt_paths_are_checked_before_git(self):
        case = Case("tag", "ok.rs", "outline", "en", "goal", "name:name")
        bank = ReceiptBank("bank", (case, case._replace(source="../bad.rs")), "unused")
        with patch("snapshot_bank.git_read") as git:
            with self.assertRaises(ValueError):
                bank._capture(None, "unused")
            git.assert_not_called()

    def test_git_reads_are_local_and_bounded(self):
        with patch("snapshot_bank.subprocess.check_output", return_value=b"value") as call:
            self.assertEqual(git_read("repo", "cat-file", "blob", "id"), b"value")
        options = call.call_args.kwargs
        self.assertGreater(options["timeout"], 0)
        self.assertEqual(options["env"]["GIT_NO_LAZY_FETCH"], "1")
        self.assertEqual(options["env"]["GIT_ALLOW_PROTOCOL"], "")


if __name__ == "__main__":
    unittest.main()
