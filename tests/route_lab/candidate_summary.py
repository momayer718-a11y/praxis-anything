"""Summarize four large-file orders or two orders of the follow-up prompt."""

import argparse
from collections import Counter
import json
from pathlib import Path

from candidate_host import ARMS
from signature_host import ARMS as PAIR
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


def signature_counts(rows):
    """Count charged, malformed locate requests separately from successful calls."""
    invalid = 0
    for r in rows:
        for call in r["native_calls"][1:]:
            if call["mode"] == "--query":
                request = json.loads(call["query"])
                if request.get("op") == "locate":
                    assert len(request) > 1 and call["route"] == "request_or_open_failed"
                    invalid += 1
    second = [call for r in rows for call in r["native_calls"][1:]]
    return dict(
        collect(rows), invalid_locate=invalid,
        missing_field=sum(call["route"] == "missing_field" for call in second),
        request_or_open_failed=sum(call["route"] == "request_or_open_failed" for call in second),
        first_locate=sum(len(r["actions"]) > 1 and r["actions"][1]["query"] == '{"op":"locate"}' for r in rows),
    )


def validate(r, *, signature=False):
    calls, events, actions = r["native_calls"], r["budget"], r["actions"]
    assert r["suite"] == ("signature_host" if signature else "candidate_host") and r["size"] > 4096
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


def lookup_split(records, tasks, n, measure):
    """Explain elapsed differences by host action, independent of answer scores."""
    def status(row):
        if row["budget"][0]["charged"] == 1:
            return "skipped"
        return "returned" if row["actions"][0]["route"] == "candidates" else "empty"

    groups = {}
    for key in tasks:
        if key[0] == 7:
            continue
        labels = {status(records[i, key, "auto"]) for i in range(1, n + 1)}
        assert len(labels) == 1
        groups.setdefault(labels.pop(), []).append(key)
    return {label: dict(questions=len(keys), **{
        arm: measure([records[i, key, arm] for key in keys for i in range(1, n + 1)])
        for arm in ("guided", "auto")
    }) for label, keys in groups.items()}


def summarize(files, *, signature=False):
    labels = PAIR if signature else ARMS
    n = len(labels)
    measure = signature_counts if signature else collect
    stats = combine(files)
    assert stats["unique_tasks"] == (24 if signature else 32)
    assert stats["repetitions"] == n and set(stats["arms"]) == set(labels)
    records = {}
    for path in files:
        for row in read_rows(path):
            validate(row, signature=signature)
            key = row["seed"], row["kind"]
            records[row["order"], key, row["arm"]] = row
    tasks = sorted({k for _, k, _ in records})
    assert Counter(seed for seed, _ in tasks) == {k: 8 for k in range(8 if signature else 7, 11)}
    for t in tasks:
        for i in range(1, n + 1):
            auto, guided = (records[i, t, k] for k in ("auto", "guided"))
            if auto["budget"][0]["charged"] == 1:
                assert auto["turns"][0]["prompt_sha256"] == guided["turns"][0]["prompt_sha256"]
    result = {name: by_group(records, [t for t in tasks if t[0] in block], labels=labels, collect=measure)
              for name, block in GROUPS.items() if not signature or name != "old8"}
    result["new24"]["primary_by_lookup"] = lookup_split(records, tasks, n, measure)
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


def check_signature_row(label, r, size):
    check_row(label, r, size)
    assert r["invalid_locate"] <= r["request_or_open_failed"]
    assert r["first_locate"] <= min(size, r["planner_locate_requests"])
    assert (r["request_or_open_failed"] + r["missing_field"] +
            r["candidate_calls"] + r["repeated_focus"] <= r["native_calls"] - size)


def check(doc, *, signature=False):
    labels = PAIR if signature else ARMS
    validate_counts = check_signature_row if signature else check_row
    n = check_groups(doc, labels=labels, old=0 if signature else 8, partitions=PARTS, row_check=validate_counts)
    for name in doc["results"]["qwen3_4b"]:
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
            size = split["questions"] * len(labels)
            assert split["auto"]["candidate_calls"] == (0 if label == "skipped" else size)
            assert split["auto"]["candidate_success"] == (size if label == "returned" else 0)
            for arm in ("guided", "auto"):
                row = split[arm]
                validate_counts(arm, row, size)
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
    parser.add_argument("--signature", action="store_true", help="use the two-order zero-argument prompt control")
    args = parser.parse_args()
    if not __debug__:
        parser.error("assertions must be enabled")
    if args.check is not None and not args.files:
        count = check(json.loads(args.check.read_text(encoding="utf-8")), signature=args.signature)
        print("Validated large-file arithmetic for", count, "attempts")
    elif args.check is None and len(args.files) == (2 if args.signature else 4):
        print(json.dumps(summarize(args.files, signature=args.signature), indent=2, allow_nan=False))
    else:
        parser.error("supply all orders for one model or --check with one aggregate")
