"""Synthetic, model-free tests. Run python3 -B test_mixed_grade.py."""

import json
import unittest

from mixed_grade import grade

ROWS = [{"name": "oak", "n": 0}, {"name": "elm", "n": 1}, {"name": "ash", "n": 2}]
DOC = {"symbols": ROWS, "stop_reason": "eof", "ok": True, "x/~": 5}
RAW = json.dumps(DOC, separators=(",", ":"))
ROOT = "/symbols"
FIRST, LAST = ROOT + "/0/name", ROOT + "/2/name"


def event(route, **kw):
    return dict(complete=True, route=route, **kw)


def project(fields):
    return event("project", fields=fields)


def items(**pos):
    return event(
        "receipt_items",
        array=ROOT,
        length=3,
        positions=pos,
        fields={f"{ROOT}/{i}": ROWS[i] for i in pos.values()},
    )


def score(paths, *events, last=False, answer=None, wrapped=False):
    expected = {"v": True}
    question = dict(raw=RAW, proof=paths, expected=expected, requires_last=last)
    row = dict(
        actions=[e if "result" in e else {"result": e} for e in events],
        answer=expected if answer is None else answer,
        turns=[dict(unwrapped=wrapped)],
    )
    return grade(question, row)


HEAD, TAIL = items(first=0), items(last=2)
META = event("receipt_metadata", fields={"/ok": True, "/x~1~0": 5})
VIEW = event(
    "overview",
    scope="top_level_scalars",
    containers=[ROOT],
    fields={"/stop_reason": "eof", "/ok": True, "/x~1~0": 5},
)
SAMPLE = event(
    "sample",
    scope="sampled_scalars",
    skipped=[],
    partial_arrays=[ROOT],
    fields={
        **VIEW["fields"],
        FIRST: "oak",
        ROOT + "/0/n": 0,
        ROOT + "/1/name": "elm",
        ROOT + "/1/n": 1,
    },
)


class MixedGrade(unittest.TestCase):
    def test_complete_and_combined_proof(self):
        for e in [
            event("inline", text=RAW),
            project({"": DOC}),
            project({ROOT: ROWS}),
            items(first=0, last=2),
        ]:
            self.assertTrue(score([FIRST, LAST], e, last=True)["strict_passed"])
        for a, b in [
            (HEAD, TAIL),
            (HEAD, project({LAST: "ash"})),
            (project({FIRST: "oak"}), items(index=2)),
            (SAMPLE, TAIL),
        ]:
            self.assertTrue(score([FIRST, LAST], a, b, last=True)["passed"])
        self.assertTrue(score(["/ok", LAST], META, TAIL, last=True)["passed"])
        self.assertTrue(score([ROOT + "/1/n"], items(index=1))["proof"])
        self.assertTrue(score([LAST], project({LAST: "ash"}))["proof"])

    def test_ordinal_or_filtered_count_is_not_length(self):
        for e in [
            project({LAST: "ash"}),
            project({ROOT + "/2": ROWS[-1]}),
            event("fused", fields={LAST: "ash"}, count=3),
        ]:
            self.assertFalse(score([LAST], e, last=True)["proof"])
        self.assertFalse(score([LAST], HEAD, last=True)["proof"])
        self.assertFalse(score([FIRST, LAST], TAIL, last=True)["proof"])

    def test_reject_forged_item_receipts(self):
        for bad in [
            dict(TAIL, length=4),
            dict(TAIL, length=3.0),
            dict(TAIL, array="/lines"),
            dict(TAIL, positions={"last": 1}),
            dict(TAIL, positions={"index": 2.0}),
            dict(TAIL, positions={"first": 0, "last": 2}),
            dict(TAIL, positions={"last": 2, "index": 2}),
            dict(TAIL, fields={LAST: "ash"}),
            dict(TAIL, fields={ROOT + "/2": {"name": "ash"}}),
            dict(TAIL, fields={ROOT + "/2": {"name": "elm", "n": 2}}),
            dict(TAIL, fields={**TAIL["fields"], "/ok": True}),
            dict(TAIL, complete=1),
        ]:
            self.assertFalse(score([LAST], bad, project({LAST: "ash"}), last=True)["proof"], bad)
        self.assertFalse(score([FIRST], dict(HEAD, positions={"first": False}))["proof"])
        self.assertFalse(
            score([FIRST], dict(HEAD, fields={ROOT + "/0": {"name": "oak", "n": False}}))["proof"]
        )

    def test_view_scope_and_json_pointers(self):
        self.assertTrue(score([FIRST, "/ok", "/x~1~0"], SAMPLE)["proof"])
        self.assertTrue(score(["/x~1~0"], VIEW)["proof"])
        self.assertTrue(score(["/x~1~0"], META)["proof"])
        for wrong in [
            dict(SAMPLE, scope="top_level_scalars"),
            dict(SAMPLE, partial_arrays=[]),
            dict(SAMPLE, fields={**SAMPLE["fields"], LAST: "ash"}),
            dict(VIEW, fields={FIRST: "oak"}),
            event("receipt_metadata", fields={FIRST: "oak"}),
            project({ROOT + "/00/name": "oak"}),
            project({ROOT + "/-1/name": "ash"}),
            project({FIRST: "oak", "/ok": 1}),
            dict(HEAD, route="other"),
        ]:
            self.assertFalse(score([FIRST], wrong)["proof"], wrong)
        self.assertFalse(score(["/ok"], event("receipt_metadata", fields={"/ok": 1}))["proof"])

    def test_only_presented_complete_actions(self):
        for bad in [
            dict(result=HEAD, visible=False),
            dict(HEAD, reason="needs_query"),
            dict(HEAD, complete=False),
            event("inline", text="{}", fields={"": DOC}),
            event("first", fields={"": DOC}),
            event("project", fields={FIRST: "wrong"}),
            dict(mode="--query", query='{"op":"read"}', result=project({FIRST: "oak"})),
        ]:
            self.assertFalse(score([FIRST], bad)["proof"])
        self.assertTrue(score([FIRST], event("bad"), HEAD)["proof"])

    def test_fused(self):
        q = {
            "op": "json",
            "fields": [FIRST],
            "count": {"array": ROOT, "pointer": "/n", "equals": 1},
        }
        c = dict(
            mode="--query",
            query=json.dumps(q),
            result=event("fused", fields={FIRST: "oak"}, count=1),
        )
        self.assertTrue(score([FIRST], c)["proof"])
        for count in (0, True, 1.0):
            self.assertFalse(
                score([FIRST], dict(c, result=dict(c["result"], count=count)))["proof"]
            )

    def test_grading(self):
        self.assertEqual(
            score([FIRST], HEAD, wrapped=True),
            dict(proof=True, correct=True, passed=True, strict_passed=False),
        )
        self.assertEqual(
            score([FIRST], HEAD, answer={"v": 1}),
            dict(proof=True, correct=False, passed=False, strict_passed=False),
        )
        self.assertFalse(score([FIRST], HEAD, answer={"v": True, "z": 0})["correct"])
        self.assertFalse(score([], HEAD)["proof"])
        self.assertFalse(score([FIRST], HEAD, last=True)["proof"])
        self.assertFalse(score([ROOT], HEAD)["proof"])

    def test_other_arrays_and_exact_prefix(self):
        for key in ("lines", "runs", "headings"):
            root = "/" + key
            rows = [{"line": n} for n in range(11)]
            item = dict(
                raw=json.dumps({key: rows}),
                expected={"row": 10},
                requires_last=False,
                proof=[root + "/10/line"],
            )
            row = dict(
                answer={"row": 10},
                turns=[dict(unwrapped=False)],
                actions=[dict(result=project({root + "/1": rows[1]}))],
            )
            self.assertFalse(grade(item, row)["proof"])
            row["actions"].append(dict(result=project({root + "/10": rows[10]})))
            self.assertTrue(grade(item, row)["proof"])
            item["requires_last"] = True
            self.assertFalse(grade(item, row)["proof"])
            row["actions"].append(
                dict(
                    result=event(
                        "receipt_items",
                        array=root,
                        length=11,
                        positions={"index": 3},
                        fields={root + "/3": rows[3]},
                    )
                )
            )
            self.assertTrue(grade(item, row)["proof"])


if __name__ == "__main__":
    unittest.main()
