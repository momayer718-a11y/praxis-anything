"""Summarize the three replayed rotations from one after-miss comparison."""

import argparse
from collections import Counter
from itertools import combinations
import json
from math import isfinite
from pathlib import Path
from statistics import median

from defer_host import ARMS
from replicates import combine
from summary import contrast, read_rows
from transcript import fingerprint


GROUPS = {
    "old6": (1, 2, 3, 4), "new24": (5, 6, 7),
    "small8": (5,), "medium8": (6,), "large8": (7,),
}


def counts(rows):
    calls = [r["native_calls"] for r in rows]
    return dict(
        passed=sum(r["passed"] for r in rows),
        strict=sum(r["strict_passed"] for r in rows),
        proof=sum(r["proof"] for r in rows),
        turns=sum(len(r["turns"]) for r in rows),
        native_calls=sum(len(c) for c in calls),
        repeated_focus=sum(len(c) == 2 and c[1]["mode"] == "--hint" for c in calls),
        logical=sum(r["tokens"] for r in rows),
        input=sum(r["input"] for r in rows),
        output=sum(r["output"] for r in rows),
        fresh=sum(r["fresh"] for r in rows),
        wall_s=round(sum(r["wall_ms"] for r in rows) / 1000, 6),
    )


def by_group(index, tasks, *, labels=ARMS, collect=counts):
    arms, data = {}, {}
    for arm in labels:
        series = [[index[(i, k, arm)] for k in tasks] for i in range(1, len(labels) + 1)]
        per_task = list(zip(*series, strict=True))
        elapsed = sum(median(r["wall_ms"] for r in reps) for reps in per_task)
        data[arm] = [r for group in series for r in group]
        arms[arm] = dict(
            orders=[collect(group) for group in series],
            median_sum_s=round(elapsed / 1000, 6),
            pass_variations=sum(len({r["passed"] for r in reps}) > 1 for reps in per_task),
        )
    comparisons = {}
    for base, arm in combinations(labels, 2):
        pairs = list(zip(data[base], data[arm], strict=True))
        diff = contrast(pairs)
        diff["both_passed"] = sum(a["passed"] and b["passed"] for a, b in pairs)
        comparisons[arm + "_vs_" + base] = diff
    return dict(questions=len(tasks), arms=arms, comparisons=comparisons)


def summarize(files):
    check = combine(files)
    assert check["unique_tasks"] == 30 and check["repetitions"] == 3
    assert set(check["arms"]) == set(ARMS)
    index = {}
    for path in files:
        for r in read_rows(path):
            assert r["suite"] == "defer_host"
            calls = r["native_calls"]
            assert len(calls) == sum(e["charged"] for e in r["budget"])
            assert 1 <= len(calls) <= 2 and r["budget"][0]["charged"] == 1
            assert calls[0]["mode"] == "--hint" and calls[0]["route"] == "needs_query"
            assert r["actions"][0]["evidence_sha256"] == fingerprint(
                {"complete": False, "reason": "needs_query"}
            )
            if len(calls) == 2 and calls[1]["mode"] == "--hint":
                assert calls[1] == calls[0]
                assert r["actions"][1]["evidence_sha256"] == r["actions"][0]["evidence_sha256"]
            task = r["seed"], r["kind"]
            index[r["order"], task, r["arm"]] = r
    tasks = sorted({k for _, k, _ in index})
    bins = Counter(seed for seed, _ in tasks)
    assert bins == {1: 2, 2: 1, 4: 3, 5: 8, 6: 8, 7: 8}
    return {name: by_group(index, [k for k in tasks if k[0] in seeds])
            for name, seeds in GROUPS.items()}


def check_groups(doc, *, labels, old, partitions, row_check=None):
    """Check three parts of eight tasks and an optional regression set."""
    n = len(labels)
    assert n in (2, 3, 4) and len(partitions) == 3
    assert doc["schema"] == 1 and doc["orders"] == n and doc["questions"] == old + 24
    assert set(doc["results"]) == set(doc["models"]) == {"qwen3_4b", "qwen25_15b"}
    attempts = 0
    for groups in doc["results"].values():
        regression = "old" + str(old)
        expected = {"new24", *partitions}
        if old:
            expected.add(regression)
        assert set(groups) == expected
        for name, case in groups.items():
            size = {regression: old, "new24": 24}.get(name, 8)
            assert case["questions"] == size and set(case["arms"]) == set(labels)
            if name in (regression, "new24"):
                attempts += size * n * n
            totals = {}
            for label, arm in case["arms"].items():
                assert len(arm["orders"]) == n
                assert type(arm["pass_variations"]) is int and 0 <= arm["pass_variations"] <= size
                for i, row in enumerate(arm["orders"]):
                    assert all(type(v) is int and v >= 0 for k, v in row.items() if k != "wall_s")
                    assert row["strict"] <= row["passed"] <= row["proof"] <= size
                    assert size <= row["turns"] <= 3 * size
                    assert size + row["repeated_focus"] <= row["native_calls"] <= 2 * size
                    assert row["logical"] == row["input"] + row["output"]
                    assert row["output"] >= row["turns"] and row["input"] >= row["turns"]
                    assert row["output"] < row["fresh"] <= row["logical"]
                    assert type(row["wall_s"]) in (float, int) and isfinite(row["wall_s"]) and row["wall_s"] > 0
                    if row_check:
                        row_check(label, row, size)
                    if name == "new24":
                        for k, value in row.items():
                            split = [groups[t]["arms"][label]["orders"][i][k] for t in partitions]
                            assert abs(sum(split) - value) <= 0.000003
                totals[label] = {k: sum(row[k] for row in arm["orders"])
                                 for k in ("passed", "logical", "fresh", "wall_s", "input", "output")}
                assert 0 < arm["median_sum_s"] <= totals[label]["wall_s"] / (n - 1) + 0.000003
                if n == 2:
                    assert abs(arm["median_sum_s"] * 2 - totals[label]["wall_s"]) <= .000003
                if name == "new24":
                    for k in ("median_sum_s", "pass_variations"):
                        parts = [groups[t]["arms"][label][k] for t in partitions]
                        assert abs(arm[k] - sum(parts)) <= 0.000003
                if arm["pass_variations"] == 0:
                    assert len({row["passed"] for row in arm["orders"]}) == 1
            assert len(case["comparisons"]) == n * (n - 1) // 2
            for left, right in combinations(labels, 2):
                pair = right + "_vs_" + left
                d = case["comparisons"][pair]
                x, y = totals[left], totals[right]
                assert d["n"] == n * size
                for k in ("n", "gains", "losses", "both_passed", "faster", "fewer_tokens"):
                    assert type(d[k]) is int and 0 <= d[k] <= d["n"]
                    if name == "new24":
                        assert d[k] == sum(groups[t]["comparisons"][pair][k] for t in partitions)
                assert 0 <= d["both_passed"] <= min(x["passed"], y["passed"])
                assert d["both_passed"] + d["gains"] == y["passed"]
                assert d["both_passed"] + d["losses"] == x["passed"]
                assert d["gains"] + d["losses"] + d["both_passed"] <= d["n"]
                assert abs(100 * (d["gains"] - d["losses"]) / d["n"] - d["completion_pp"]) <= .00501
                for k, field in (("logical", "token_drop"), ("fresh", "fresh_drop"),
                                 ("input", "prompt_drop"), ("output", "output_drop"),
                                 ("wall_s", "latency_drop")):
                    assert abs(100 * (1 - y[k] / x[k]) - d[field]) <= .0051
    assert attempts == doc["episode_count"] == 2 * (24 + old) * n * n
    return attempts


def check(doc):
    return check_groups(doc, labels=ARMS, old=6, partitions=("small8", "medium8", "large8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--check", type=Path, help="check a two-model aggregate without private traces")
    args = parser.parse_args()
    if not __debug__:
        parser.error("assertions must be enabled")
    if args.check is not None and not args.files:
        count = check(json.loads(args.check.read_text(encoding="utf-8")))
        print("Validated after-miss arithmetic for", count, "attempts")
    elif len(args.files) == 3 and args.check is None:
        print(json.dumps(summarize(args.files), indent=2, allow_nan=False))
    else:
        parser.error("supply three logs for one model or --check with one aggregate")
