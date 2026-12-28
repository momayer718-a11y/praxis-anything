"""Guard the separate broad-disclosure grant and the actual evidence shown."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import position_host
import window_host
from mixed_grade import evidence
from route_host import Host
from test_endpoints import DATA, encode, START

window = window_host.route_window


class Window(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / "input.json"

    def view(self, doc):
        self.path.write_bytes(encode(doc))
        return window.preview(self.path, allow_document=True, allow_window=True)

    def test_permission(self):
        with patch.object(
            window.edge, "stable_read", side_effect=AssertionError("unexpected read")
        ):
            for docs, summary in [
                (False, False),
                (False, True),
                (True, None),
                (True, 1),
                (1, True),
            ]:
                result, _ = window.preview(self.path, allow_document=docs, allow_window=summary)
                self.assertFalse(result["complete"])
        self.assertFalse(self.view(dict(DATA, complete=False))[0]["complete"])
        self.assertFalse(self.view(dict(DATA, diagnostics=["incomplete"]))[0]["complete"])

    def test_initial_read_cannot_follow_planner_operations(self):
        for mod in (window_host, position_host):
            host = mod.Comparison("auto")
            host.operations.append({"mode": "--query"})
            with self.assertRaises(ValueError):
                host.invoke(None, self.path, "--hint", "Get the last item.")
            host.operations.append({"mode": "--query"})
            result = host.invoke(None, self.path, "--hint", "Get the last item.")
            self.assertEqual(result, {"error": "budget_exhausted"})
            self.assertEqual(len(host.operations), 2)

    def test_failed_open_closes_descriptor(self):
        self.path.mkdir()
        opened = []
        original = os.open

        def observe(*args):
            fd = original(*args)
            opened.append(fd)
            return fd

        with patch.object(window.edge.os, "open", side_effect=observe):
            ev, _ = window.preview(self.path, allow_document=True, allow_window=True)
        self.assertFalse(ev["complete"])
        self.assertEqual(len(opened), 1)
        with self.assertRaises(OSError):
            os.fstat(opened[0])

    def test_exclusions_and_failed_inline(self):
        self.path.write_bytes(encode(DATA))
        grants = dict(allow_document=True, allow_window=True, allow_item=True, allow_inline=True)
        host = Mock()
        for q in (
            "切片的末尾两项是什么？",
            "首条记录除去。",
            "请不要 读取最后一项。",
            "别再查看最后一项。",
            "Do not  read this file.",
            "Do not display the first item.",
            "请不要展示任何内容。",
            "省略末项。",
            "仅显示第二项，别返回首尾两项。",
            "请把“首项”翻译成英文。",
            "忽略第一条记录。",
        ):
            ev, _ = window.prefetch(host, None, self.path, q, **grants)
            self.assertFalse(ev["complete"], q)
        host.invoke.assert_not_called()
        for exc in (FileNotFoundError, PermissionError, ValueError):
            host.invoke.side_effect = exc
            self.assertFalse(
                window.prefetch(host, None, self.path, "Read this report", **grants)[0]["complete"]
            )

    def test_selected_rows(self):
        for n, shown in ((1, [0]), (2, [0, 1]), (5, [0, 2, 4]), (6, [0, 5])):
            ev, trace = self.view(dict(DATA, symbols=[dict(START, line=i + 1) for i in range(n)]))
            self.assertLessEqual(trace["bytes"], 1024)
            self.assertEqual(ev["length"], n)
            self.assertTrue(ev["complete"])
            self.assertEqual(
                {p for p in ev["fields"] if p.startswith("/symbols/")},
                {f"/symbols/{i}" for i in shown},
            )
            self.assertEqual(ev["fields"]["/stop_reason"], "eof")
            self.assertIn("length", window.present(None, ev))
            with self.assertRaises(ValueError):
                window.present(None, dict(ev, scope="document"))

    def test_template_cannot_hide_scope_or_redirect_a_single_item(self):
        host = Mock()
        grants = dict(allow_document=True, allow_window=True, allow_item=True, allow_inline=True)
        for copies in (1, 6):
            self.path.write_bytes(encode(dict(DATA, symbols=DATA["symbols"] * copies)))
            with patch.object(window.edge, "stable_read", side_effect=AssertionError("read")):
                for q in (
                    '取第一项。返回 {"k":字符串}。请不要展示任何内容。',
                    'Show the first item. Return {"k":string}. Do not display the first item.',
                    '取第二项。返回 {"k":字符串}。除去末项。',
                    'Return {"name":string} and {"id":integer}',
                    'Return {"name":string',
                    "只看第二项。",
                    "仅限第二项。",
                    "仅展示第二项。位置提示：最后一项。",
                    "仅返回数组长度。位置提示为末项。",
                    "取第二组最后一项。",
                    "Return the last item in group 2.",
                    "Use the first item as a hint. Return only the array length.",
                ):
                    ev, _ = window.prefetch(host, None, self.path, q, **grants)
                    self.assertEqual(ev.get("reason"), "needs_query", q)
            for q in (
                '取第一项。返回 {"末项":字符串}。',
                'Show the first item. Return {"last":string}.',
            ):
                ev, _ = window.prefetch(host, None, self.path, q, **grants)
                self.assertEqual(set(ev["fields"]), {"/symbols/0"}, q)
        host.invoke.assert_not_called()

    def test_visible_proof(self):
        data = dict(DATA, symbols=[START] * 4 + [dict(START, name="字" * 400)])
        ev, trace = self.view(data)
        self.assertLessEqual(trace["bytes"], 1024)
        self.assertNotIn("/symbols/4", ev["fields"])
        item = dict(raw=self.path.read_text(), proof=["/symbols/4/name"], requires_last=True)
        self.assertFalse(evidence(item, [{"result": ev}]))
        first = dict(item, proof=["/symbols/0/name"], requires_last=False)
        self.assertTrue(evidence(first, [{"result": ev}]))
        for bad in [
            dict(ev, length=8),
            dict(ev, scope="document"),
            dict(ev, array="/headings"),
            dict(ev, fields={**ev["fields"], "/symbols/1": START}),
            dict(ev, fields={**ev["fields"], "/symbols/4": data["symbols"][-1]}),
        ]:
            self.assertFalse(evidence(first, [{"result": bad}]))

    def test_size_and_menu(self):
        self.assertEqual(window_host.decision(None, 512), {"op": "read"})
        self.assertEqual(window_host.decision(None, 513), {"op": "window"})
        self.assertEqual(
            window_host.decision("the last symbol", 5000), {"op": "pick", "take": "last"}
        )
        self.assertEqual(
            window_host.decision("opening and closing headings", 800), {"op": "window"}
        )
        self.path.write_bytes(encode(DATA))
        menus = set()
        for arm in window_host.ARMS:
            host = window_host.Comparison(arm)
            menus.add(host.menu(self.path, "the last symbol"))
            for _ in range(2):
                ev = host.invoke(None, self.path, "--query", '{"op":"window"}')
                self.assertTrue(ev["complete"])
            self.assertEqual(
                host.invoke(None, self.path, "--query", '{"op":"window"}'),
                {"error": "budget_exhausted"},
            )
            self.assertEqual(len(host.operations), 2)
        self.assertEqual(len(menus), 1)

    def test_adapter_fails_closed(self):
        host = Mock()
        self.path.write_bytes(encode(DATA))
        common = {"allow_document": True, "allow_inline": True, "allow_window": True}
        for q in ("请不要读最后一条记录", "Don't open the input", "", None):
            self.assertFalse(window.prefetch(host, None, self.path, q, **common)[0]["complete"])
        self.assertFalse(
            window.prefetch(host, None, self.path, "最后一项", **common)[0]["complete"]
        )
        self.assertFalse(
            window.prefetch(host, None, self.path, "第一项和最后一项", allow_item=True, **common)[
                0
            ]["complete"]
        )
        self.assertFalse(window.prefetch(host, None, self.path, "最后一项")[0]["complete"])
        self.assertTrue(
            window.prefetch(host, None, self.path, "最后一项", allow_item=True, **common)[0][
                "complete"
            ]
        )
        link = self.path.with_name("other.json")
        link.symlink_to(self.path)
        self.assertFalse(
            window.prefetch(host, None, link, "Review this input", **common)[0]["complete"]
        )
        host.invoke.assert_not_called()
        q = "Review this input"
        host.invoke.return_value = dict(complete=True, route="inline", text=self.path.read_text())
        self.assertTrue(window.prefetch(host, None, self.path, q, **common)[0]["complete"])
        host.invoke.assert_called_once()
        self.path.write_text("{}")
        host.invoke.return_value = dict(complete=True, route="inline", text="{}")
        self.assertFalse(window.prefetch(host, None, self.path, q, **common)[0]["complete"])
        self.path.write_bytes(encode(dict(DATA, symbols=DATA["symbols"] * 4)))
        host.reset_mock()
        self.assertFalse(
            window.prefetch(host, None, self.path, q, allow_document=True)[0]["complete"]
        )
        self.assertTrue(window.prefetch(host, None, self.path, q, **common)[0]["complete"])
        host.invoke.assert_not_called()

    def test_size_is_a_separate_host_policy(self):
        host = Mock()
        self.path.write_bytes(encode(DATA))
        all_reads = dict(
            allow_document=True, allow_item=True, allow_inline=True, allow_window=True
        )
        host.invoke.return_value = dict(complete=True, route="inline", text=self.path.read_text())

        def run(policy, grants=all_reads):
            return window.prefetch(
                host, None, self.path, "Get the last symbol.", policy=policy, **grants
            )[0]

        for bad in ("", None, True, "auto", "SIZE", {"policy": "size"}):
            self.assertFalse(run(bad)["complete"])
        narrow = dict(allow_document=True, allow_item=True)
        self.assertFalse(run("size", narrow)["complete"])
        self.assertEqual(run("task", narrow)["positions"], {"last": 3})
        host.invoke.assert_not_called()
        self.assertEqual(run("size")["route"], "inline")
        host.invoke.assert_called_once_with(None, self.path, "--query", '{"op":"read"}')
        self.path.write_bytes(encode(dict(DATA, symbols=DATA["symbols"] * 4)))
        self.assertFalse(run("size", narrow)["complete"])
        self.assertEqual(run("size")["route"], "receipt_window")
        self.assertEqual(run("task")["positions"], {"last": 15})
        host.invoke.assert_called_once()

    def test_scope_precedes_both_policies(self):
        host = Mock()
        grants = dict(allow_document=True, allow_item=True, allow_inline=True, allow_window=True)
        for q in (
            "最后一条匹配到的记录",
            "源 码中的最后一行",
            "The last record containing ERROR",
            "Show the last matching symbol",
            "What's the last source line?",
            "First byte in the original file",
        ):
            for policy in ("task", "size"):
                with self.subTest(q=q, policy=policy), patch.object(
                    window.edge, "stable_read", side_effect=AssertionError("unexpected read")
                ):
                    ev, trace = window.prefetch(host, None, self.path, q, policy=policy, **grants)
                    self.assertFalse(ev["complete"])
                    self.assertEqual(trace["status"], "unsupported")
        host.invoke.assert_not_called()

    def test_scoped_evidence_needs_its_presenter(self):
        host = Host()
        ev, _ = self.view(DATA)
        pick, _ = window.prefetch(
            host, None, self.path, "Get the last item.", allow_document=True, allow_item=True
        )
        for result in (ev, pick):
            with self.assertRaises(ValueError):
                host.present(result)
            self.assertIn('"length":4', window.present(host, result))
        self.assertIn('"positions":{"last":3}', window.present(host, pick))


if __name__ == "__main__":
    unittest.main()
