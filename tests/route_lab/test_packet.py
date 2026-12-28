"""Per-receipt budgets and validated selector boundaries."""

import json
import unittest

from receipt_packets import Report


class PacketTests(unittest.TestCase):
    def report(self):
        return Report([("question", "receipt")] * 3, allow_shared=True)

    def test_keep_multiline_fields_and_ids_distinct(self):
        self.assertNotEqual(Report([("Q\nB", "C")]).prompt, Report([("Q", "B\nC")]).prompt)
        jobs = [("Q1", "data\n\nr2\nmore"), ("Q2", "ok"), ("Q3\n", "tail")]
        report = Report(jobs, allow_shared=True)
        entries = json.loads(report.prompt.split("\n\n", 1)[1])
        self.assertEqual([r["id"] for r in entries], ["r1", "r2", "r3"])
        self.assertEqual([(r["question"], r["evidence"]) for r in entries], jobs)

    def test_utf8_before_prompt(self):
        for fields in (("q", "\ud800"), ("\udfff", "value")):
            with self.assertRaises(ValueError):
                Report([fields])

    def test_ordinal(self):
        for n in (1, 9999):
            report = self.report()
            self.assertEqual(
                report.followup("read_receipt", {"id": "r1", "take": "ordinal", "n": n}),
                ("r1", {"op": "pick", "take": n}),
            )
        for n in (True, 0, -1, 10000, 1.0, "3"):
            with self.assertRaises(ValueError):
                self.report().followup("read_receipt", {"id": "r1", "take": "ordinal", "n": n})

    def test_combined_query_budget(self):
        fields = ["/" + x * 4095 for x in "abc"] + ["/"]
        plan = {"op": "json", "fields": fields}
        size = len(json.dumps(plan, ensure_ascii=False, separators=(",", ":")).encode())
        fields[-1] += "d" * (16384 - size)
        req = {"id": "r1", "take": "fields", "fields": fields}
        self.assertEqual(self.report().followup("read_receipt", req), ("r1", plan))
        fields[-1] += "d"
        report = self.report()
        with self.assertRaises(ValueError):
            report.followup("read_receipt", req)
        with self.assertRaises(ValueError):
            report.followup("read_receipt", {"id": "r1", "take": "meta"})
        req["fields"] = ["/" + "\n" * 4095, "/" + "\t" * 4095]
        with self.assertRaises(ValueError):
            self.report().followup("read_receipt", req)

    def test_pointers(self):
        for fields in (
            ["", "/", "/one~1two/~0", "/~01", "/" + "你" * 1365],
            [f"/{i}" for i in range(16)],
        ):
            self.assertEqual(
                self.report().followup(
                    "read_receipt", {"id": "r2", "take": "fields", "fields": fields}
                ),
                ("r2", {"op": "json", "fields": fields}),
            )
        for fields in (
            ["not a pointer"],
            ["/~"],
            ["/~2"],
            ["/~00~"],
            ["/" + "你" * 1366],
            ["/\ud800"],
            [],
            [None],
            [[]],
            ["/a", "/a"],
            [f"/{i}" for i in range(17)],
        ):
            report = self.report()
            with self.assertRaises(ValueError):
                report.followup("read_receipt", {"id": "r1", "take": "fields", "fields": fields})
            with self.assertRaises(ValueError):
                report.followup("read_receipt", {"id": "r1", "take": "last"})
            self.assertEqual(
                report.followup("read_receipt", {"id": "r2", "take": "last"})[0], "r2"
            )


if __name__ == "__main__":
    unittest.main()
