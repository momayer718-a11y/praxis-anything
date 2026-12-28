"""Check the opt-in one-based clause, including grants and scope."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_endpoints import DATA, END, encode
from route_position import counted_ordinal
from route_window import decision, prefetch

POSITIVES = [
    (4, '从第 1 项起数，取第 4 项。'),
    (5, '从 symbols 第 1 项起数，请取第 5 项的 name。'),
    (6, '按摘录顺序，从回执中 lines 的第 1 项起数，请原样抄录第 6 项的 text。仅返回 JSON {"text":字符串}。'),
    (4, '我想定位符号列表里的第 4 个声明。从第 1 项起数，它的行号是多少？仅返回 JSON {"row":整数}。'),
    (12, '从第 1 项起数，读取第 12 项的 text。返回 {"item2":字符串}。'),
    (1, '从第 1 项起数，取第 1 项。'),
]

NEGATIVES = [
    '请取第 4 项的行号。',
    '从第 1 项起数。',
    '请分别列出第 1 项和第 4 项。',
    '从第 0 项起数，取第 4 项。',
    '从第 2 项起数，取第 4 项。',
    '按零基下标，从第 1 项起数，取第 4 项。',
    '从第 1 项起数，取第 0 项。',
    '从第 1 项起数，列出第 4 项和第 6 项。',
    '从第 1 项起数，取第 4 项至第 6 项。',
    '从第 1 项起数，取第 4 项或最后一项。',
    '从第 1 项起数，取倒数第 4 项。',
    '将列表逆序后，从第 1 项起数，取第 4 项。',
    '只保留有效记录，从第 1 项起数，取第 4 项。',
    '从 symbols 第 1 项起数，取第 4 个函数的 name。',
    '从 symbols 第 1 项起数，返回 lines 第 4 项的 text。',
    '从回执中 lines 的第 1 项起数，取源文件第 4 行。',
    '从第 1 项起数，不要展示第 4 项。',
    '从第 1 项起数。仅返回 JSON {"第 4 项":字符串}。',
    '从第 1 项起数，取第 4 项。返回 {"text":字符串}。请不要展示第 4 项。',
    '请解释“从第 1 项起数，取第 4 项”这句话。',
    '从第 1 项起数，取第 4 项。按名字选出结果。',
    '从第 1 项起数，取第 4 项的前一项。',
    '从第 1 项起数，请取第 4 项，第 1 项起数。',
    '从第 1 项起数，请取第 4 项。保留匹配的记录。',
]


class CountingOrigin(unittest.TestCase):
    def test_one_target_only(self):
        for take, goal in POSITIVES:
            with self.subTest(goal=goal):
                self.assertEqual(counted_ordinal(goal), take)
                plan = decision(goal, 3000, count_from_one=True)
                self.assertEqual(plan, {"op": "pick", "take": take})
        for goal in NEGATIVES:
            with self.subTest(goal=goal):
                self.assertIsNone(counted_ordinal(goal))
                if "起数" in goal:
                    self.assertEqual(decision(goal, 3000, count_from_one=True), {"op": "window"})

    def test_host_controls_selection_and_access(self):
        goal = '从 symbols 第 1 项起数，请取第 4 项的 name。'
        self.assertEqual(decision(goal, 3000), {"op": "window"})
        self.assertEqual(decision(goal, 3000, count_from_one=1), {"op": "window"})
        with TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "source.json"
            path.write_bytes(encode(DATA))

            def read(task=goal, **options):
                grants = dict(allow_document=True, allow_item=True, count_from_one=True)
                return prefetch(None, None, path, task, **(grants | options))

            ev, trace = read()
            self.assertTrue(ev["complete"])
            self.assertEqual(ev["positions"], {"index": 3})
            self.assertEqual(ev["fields"], {"/symbols/3": END})
            self.assertEqual(trace["status"], "receipt_items")
            for opts in (dict(allow_document=False), dict(allow_item=False), dict(policy="size")):
                self.assertFalse(read(**opts)[0]["complete"])
            self.assertFalse(read(goal.replace("symbols", "lines"))[0]["complete"])
            self.assertFalse(read(goal.replace("4", "99"))[0]["complete"])


if __name__ == "__main__":
    unittest.main()
