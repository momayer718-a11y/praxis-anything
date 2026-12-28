"""Validate or summarize four orders of large-file recovery on one model."""

import argparse
from collections import Counter
import json
from pathlib import Path

from candidate_host import ARMS
from defer_summary import by_group, check_groups, counts
from replicates import combine
from summary import read_rows
from transcript import fingerprint


PARTS = ("literal8", "ordinal8", "context8")
GROUPS = {"old8": (7,), "new24": (8, 9, 10), **{k: (i,) for i, k in enumerate(PARTS, 8)}}
MISS = fingerprint({"complete": False, "reason": "needs_query"})


def collect(rows):
    def calls(r):
        return [c for c in r["native_calls"] if c["mode"] == "--candidates"]

    def selected(r):
        return bool(calls(r)) and calls(r)[0]["route"] == "candidates"

    return dict(
        counts(rows),
        candidate_calls=sum(bool(calls(r)) for r in rows),
        candidate_success=sum(selected(r) for r in rows),
        candidate_with_proof=sum(selected(r) and r["proof"] for r in rows),
        candidate_with_pass=sum(selected(r) and r["passed"] for r in rows),
        automatic_candidate_calls=sum(r["budget"][0]["charged"] == 2 for r in rows),
        planner_locate_requests=sum(
            a["query"] == '{"op":"locate"}' and r["arm"] != "fixed" for r in rows for a in r["actions"][1:]
        ),
        correct=sum(r["correct"] for r in rows),
    )


def validate(r):
    calls, events, actions = r["native_calls"], r["budget"], r["actions"]
    assert r["suite"] == "candidate_host" and r["size"] > 4096
    assert len(events) == len(actions) == len(r["turns"])
    assert calls[0] == dict(mode="--hint", route="needs_query", cap=4096, query=None)
    assert actions[0]["mode"] == "--hint" and actions[0]["query"] is None
    assert 1 <= len(calls) <= 2 and events[0]["charged"] >= 1
    if events[0]["charged"] == 1:
        assert actions[0]["evidence_sha256"] == MISS
    else:
        assert r["arm"] == "auto" and calls[1]["mode"] == "--candidates"
    used = 0
    for i, (event, action) in enumerate(zip(events, actions, strict=True)):
        cost = event["charged"]
        assert type(cost) is int and 0 <= cost <= (1 if i else 2)
        used += cost
        assert used <= len(calls) and event["left"] == 2 - used
        if not cost:
            assert action["route"] in ("budget_exhausted", "unavailable")
            continue
        native = calls[used - 1]
        assert action["route"] == native["route"]
        if native["mode"] == "--candidates":
            assert r["arm"] != "fixed" and event["locate"] and native["cap"] == 1024
            assert (i == 0 or action["query"] == '{"op":"locate"}')
        elif native["mode"] == "--hint":
            assert native == calls[0] and action["evidence_sha256"] == MISS
        else:
            assert native["mode"] == "--query" and i > 0 and native["query"] == action["query"]
    assert used == len(calls)


def lookup_split(records, tasks):
    """Explain elapsed differences by host action, independent of answer scores."""
    def status(row):
        if row["budget"][0]["charged"] == 1:
            return "skipped"
        return "returned" if row["actions"][0]["route"] == "candidates" else "empty"

    groups = {}
    for key in tasks:
        if key[0] == 7:
            continue
        labels = {status(records[i, key, "auto"]) for i in range(1, 5)}
        assert len(labels) == 1
        groups.setdefault(labels.pop(), []).append(key)
    return {label: dict(questions=len(keys), **{
        arm: collect([records[i, key, arm] for key in keys for i in range(1, 5)])
        for arm in ("guided", "auto")
    }) for label, keys in groups.items()}


def summarize(files):
    stats = combine(files)
    assert stats["unique_tasks"] == 32 and stats["repetitions"] == 4 and set(stats["arms"]) == set(ARMS)
    records = {}
    for path in files:
        for row in read_rows(path):
            validate(row)
            key = row["seed"], row["kind"]
            records[row["order"], key, row["arm"]] = row
    tasks = sorted({k for _, k, _ in records})
    assert Counter(seed for seed, _ in tasks) == {7: 8, 8: 8, 9: 8, 10: 8}
    for t in tasks:
        for i in range(1, 5):
            auto, guided = (records[i, t, k] for k in ("auto", "guided"))
            if auto["budget"][0]["charged"] == 1:
                assert auto["turns"][0]["prompt_sha256"] == guided["turns"][0]["prompt_sha256"]
    result = {name: by_group(records, [t for t in tasks if t[0] in block], labels=ARMS, collect=collect)
              for name, block in GROUPS.items()}
    result["new24"]["primary_by_lookup"] = lookup_split(records, tasks)
    return result


def check_row(label, r, size):
    assert r["passed"] <= r["correct"] <= size
    assert r["passed"] >= r["proof"] + r["correct"] - size
    assert r["candidate_with_pass"] <= r["candidate_with_proof"] <= r["candidate_success"] <= r["candidate_calls"]
    assert r["candidate_with_proof"] <= r["proof"] and r["candidate_with_pass"] <= r["passed"]
    assert r["candidate_calls"] + r["repeated_focus"] <= r["native_calls"] - size
    assert r["automatic_candidate_calls"] <= r["candidate_calls"]
    assert r["planner_locate_requests"] <= r["turns"] - size
    if label == "fixed":
        assert r["candidate_calls"] == r["planner_locate_requests"] == 0
    if label != "auto":
        assert r["automatic_candidate_calls"] == 0
        assert r["candidate_calls"] <= r["planner_locate_requests"]
    else:
        assert r["automatic_candidate_calls"] == r["candidate_calls"]


def check(doc):
    n = check_groups(doc, labels=ARMS, old=8, partitions=PARTS, row_check=check_row)
    for name in GROUPS:
        for field in ("automatic_candidate_calls", "candidate_success"):
            visible = {row[field] for model in doc["results"].values()
                       for row in model[name]["arms"]["auto"]["orders"]}
            assert len(visible) == 1
    for model in doc["results"].values():
        data = model["new24"]
        parts = data["primary_by_lookup"]
        assert set(parts) == {"returned", "empty", "skipped"}
        assert sum(x["questions"] for x in parts.values()) == 24
        for label, split in parts.items():
            assert type(split["questions"]) is int and 1 <= split["questions"] <= 24
            size = split["questions"] * 4
            assert split["auto"]["candidate_calls"] == (0 if label == "skipped" else size)
            assert split["auto"]["candidate_success"] == (size if label == "returned" else 0)
            for arm in ("guided", "auto"):
                row = split[arm]
                check_row(arm, row, size)
                assert row["strict"] <= row["passed"] <= row["proof"] <= size
                assert row["output"] < row["fresh"] <= row["logical"] == row["input"] + row["output"]
                assert row["wall_s"] > 0
                assert all(type(v) is int and v >= 0 for k, v in row.items() if k != "wall_s")
        for arm in ("guided", "auto"):
            orders = data["arms"][arm]["orders"]
            for k in orders[0]:
                assert abs(sum(x[arm][k] for x in parts.values()) - sum(x[k] for x in orders)) < 0.000005
    return n


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--check", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("assertions must be enabled")
    if args.check is not None and not args.files:
        print("Validated large-file arithmetic for", check(json.loads(args.check.read_text(encoding="utf-8"))), "attempts")
    elif args.check is None and len(args.files) == 4:
        print(json.dumps(summarize(args.files), indent=2, allow_nan=False))
    else:
        parser.error("supply four logs for one model or --check with one aggregate")
