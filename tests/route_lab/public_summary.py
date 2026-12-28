"""Publish paired measurements without any prompt, model answer or file body."""

import argparse
import json
from pathlib import Path

import counting_host
import public_host
from public_host import ARMS
from public_inputs import MANIFEST_SHA256, REVISION, _specs
from replicates import combine
from summary import read_rows


# One row per observation. Times are exact to the microsecond logged by episode().
FIELDS = ("proof", "correct", "passed", "strict", "turns", "reads", "input", "output", "cached", "wall_us")


def measurement(row):
    return [
        int(row["proof"]), int(row["correct"]), int(row["passed"]), int(row["strict_passed"]),
        len(row["turns"]), len(row["reads"]), row["input"], row["output"], row["cached"],
        round(1000 * row["wall_ms"]),
    ]


def unpack(values):
    assert isinstance(values, list) and all(type(x) is int and x >= 0 for x in values)
    m = dict(zip(FIELDS, values, strict=True))
    assert max(m["proof"], m["correct"]) <= 1
    assert m["strict"] <= m["passed"] == m["proof"] * m["correct"]
    assert 1 <= m["turns"] <= 3 and 1 <= m["reads"] <= min(2, m["turns"])
    assert m["turns"] <= m["output"] <= 128 * m["turns"] and m["wall_us"] > 0
    assert m["input"] >= m["cached"] + m["turns"]
    assert m["turns"] > 1 or not m["cached"]
    m["logical"] = m["input"] + m["output"]
    m["fresh"] = m["logical"] - m["cached"]
    return m


def workload(counting):
    return [{"kind": k, "block": b} for k, b, *_ in _specs() if not counting or b == 4]


def aggregate(items, *, counting=False):
    """Recompute per-order costs and matched outcomes from public numeric rows."""
    labels = counting_host.ARMS if counting else ARMS
    assert set(items) == {x["kind"] for x in workload(counting)}
    assert len(items) == (4 if counting else 24)
    assert all(len(q[arm]) == 2 for q in items.values() for arm in labels)
    arms = {arm: {"orders": []} for arm in labels}
    pairs = []
    for i in range(2):
        by_arm = {}
        for arm in labels:
            observations = [unpack(q[arm][i]) for q in items.values()]
            sums = {k: sum(r[k] for r in observations) for k in observations[0]}
            sums["wall_s"] = sums.pop("wall_us") / 1_000_000
            arms[arm]["orders"].append(sums)
            by_arm[arm] = observations
        pairs.extend(zip(by_arm[labels[0]], by_arm["auto"], strict=True))
    matched = dict(
        gains=sum(y["passed"] > x["passed"] for x, y in pairs),
        losses=sum(y["passed"] < x["passed"] for x, y in pairs),
        both_passed=sum(x["passed"] * y["passed"] for x, y in pairs),
        faster=sum(x["wall_us"] > y["wall_us"] for x, y in pairs),
    )
    return dict(arms=arms, paired=matched)


def summarize(files, mirror, *, counting=False):
    # Only after --replay has checked tool receipts, replies and evidence.
    info = combine(files)
    suite = counting_host if counting else public_host
    questions = workload(counting)
    assert info["unique_tasks"] == len(questions) and info["repetitions"] == 2
    assert set(info["arms"]) == set(suite.ARMS)
    items = {}
    for rows in sorted((read_rows(f) for f in files), key=lambda g: g[0]["order"]):
        i = rows[0]["order"]
        for r, (task, arm) in zip(rows, suite.schedule(questions, i, mirror), strict=True):
            assert (r["suite"], r["mirror"], r["arm"]) == (suite.__name__, mirror, arm)
            assert (r["seed"], r["kind"]) == (task["block"], task["kind"])
            q = items.setdefault(r["kind"], {"size": r["size"]})
            assert q["size"] == r["size"]
            op = r["selection"]["op"]
            assert q.setdefault(arm + "_op", op) == op
            q.setdefault(arm, []).append(measurement(r))
        by_task = {(r["kind"], r["arm"]): r["turns"][0]["prompt_sha256"] for r in rows}
        for key, q in items.items():
            same = by_task[key, suite.ARMS[0]] == by_task[key, "auto"]
            assert q.setdefault("same_prompt", same) == same
    return dict(items=items, **aggregate(items, counting=counting))


def check(doc, *, counting=False):
    labels = counting_host.ARMS if counting else ARMS
    assert doc["schema"] == 1 and doc["questions"] == (4 if counting else 24) and doc["orders"] == 2
    assert doc["source"] == REVISION and doc["manifest_sha256"] == MANIFEST_SHA256
    assert doc["fields"] == list(FIELDS)
    assert doc["arms"] == list(labels)
    assert set(doc["models"]) == set(doc["results"]) == {"qwen3_4b", "qwen25_15b"}
    design = {}
    for data in doc["results"].values():
        for k, q in data["items"].items():
            assert type(q["size"]) is int and 0 < q["size"] < 50 * 1024
            original = q[labels[0] + "_op"]
            size_only = "read" if q["size"] <= 512 else "window"
            assert original == size_only or (counting and original == "pick")
            assert q["auto_op"] in (original, "pick")
            assert type(q["same_prompt"]) is bool
            assert q["same_prompt"] or q["auto_op"] == "pick"
            meta = q["size"], original, q["auto_op"], q["same_prompt"]
            assert design.setdefault(k, meta) == meta
        assert data == dict(items=data["items"], **aggregate(data["items"], counting=counting))
    assert doc["episode_count"] == doc["questions"] * 8
    return doc["episode_count"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", type=Path)
    ap.add_argument("--counting", action="store_true", help="check just the four ordinal cases")
    ap.add_argument("--mirror", action="store_true")
    ap.add_argument("files", nargs="*", type=Path)
    args = ap.parse_args()
    if not __debug__:
        ap.error("assertions must be enabled")
    if args.check and not args.files and not args.mirror:
        doc = json.loads(args.check.read_text(encoding="utf-8"))
        print("Validated", check(doc, counting=args.counting), "attempts")
    elif not args.check and len(args.files) == 2:
        print(json.dumps(summarize(args.files, args.mirror, counting=args.counting), indent=2))
    else:
        ap.error("pass --check FILE, or two replayed orders from one model")
