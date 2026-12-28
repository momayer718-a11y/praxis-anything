"""Exercise the public paired measurements without running Git or a model."""

from copy import deepcopy
import json
import unittest

from check_results import DEFAULT, overview
from public_summary import FIELDS, aggregate, check


def study(name):
    return json.loads(DEFAULT.with_name(name + "-routing.json").read_text(encoding="utf-8"))


class RepositoryReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = study("repository")

    def test_count_and_overview(self):
        self.assertEqual(check(self.doc), 192)
        n, rows = overview(
            study("standalone"), study("deferred"), study("candidate"),
            study("signature"), self.doc,
        )
        self.assertEqual((n, len(rows)), (9740, 16))
        self.assertEqual({x[1] for x in rows if x[0] == "repository"}, set(self.doc["models"]))
        follow_up = study("counting")
        self.assertEqual(check(follow_up, counting=True), 32)
        n, all_rows = overview(
            study("standalone"), study("deferred"), study("candidate"),
            study("signature"), self.doc, follow_up,
        )
        self.assertEqual((n, len(all_rows)), (9772, 18))
        self.assertEqual(rows, all_rows[:-2])
        follow_up["results"]["qwen3_4b"]["paired"]["gains"] += 1
        with self.assertRaises(AssertionError):
            check(follow_up, counting=True)

    def test_corrupt_measurement(self):
        for key, value in (
            ("proof", True), ("correct", 3), ("passed", -1), ("strict", 2),
            ("reads", 3), ("turns", 0), ("input", 0), ("output", 999),
            ("wall_us", 0), ("cached", 100000),
        ):
            data = deepcopy(self.doc)
            items = data["results"]["qwen3_4b"]["items"]
            first = next(iter(items.values()))
            first["static"][0][FIELDS.index(key)] = value
            with self.subTest(key=key), self.assertRaises(AssertionError):
                aggregate(items)

    def test_pairs_and_aggregates(self):
        for key in ("question", "order", "operation", "prompt", "pair", "total", "manifest"):
            data = deepcopy(self.doc)
            result = data["results"]["qwen25_15b"]
            items = result["items"]
            first = next(iter(items.values()))
            if key == "question":
                items.pop(next(iter(items)))
            elif key == "order":
                first["auto"].pop()
            elif key == "operation":
                first["static_op"] = "pick"
            elif key == "prompt":
                first["same_prompt"] = not first["same_prompt"]
            elif key == "pair":
                result["paired"]["gains"] += 1
            elif key == "total":
                result["arms"]["auto"]["orders"][0]["fresh"] += 1
            else:
                data["manifest_sha256"] = "0" * 64
            with self.subTest(key=key), self.assertRaises(AssertionError):
                check(data)


if __name__ == "__main__":
    unittest.main()
