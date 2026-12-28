"""Summarize paired attempts; preserve failures and separate completion from time."""

import argparse
import json
import math
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path


def read_rows(source):
    # Non-ASCII line separators can occur inside a valid JSON string.
    with Path(source).open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream]
    assert rows
    # Legacy logs from LocalModel did not measure prefix reuse. Never
    # silently treat missing accounting on one arm or turn as a cold cache.
    for row in rows:
        assert isinstance(row, dict) and {"kind", "seed", "arm"} <= row.keys()
        assert isinstance(row.get("turns"), list) and row["turns"]
        assert all(isinstance(turn, dict) for turn in row["turns"])
    tracked = "reused" in rows[0]["turns"][0]
    seen = set()
    ids = defaultdict(set)
    for row in rows:
        key = row["kind"], row["seed"], row["arm"]
        assert key not in seen, key
        seen.add(key)
        ids[key[:2]].add(row.get("sha256", ""))
        assert type(row.get("passed")) is bool
        for name in ("proof", "correct", "strict_passed"):
            if name in row:
                assert type(row[name]) is bool
        for name in ("wall_ms", "model_ms", "tool_ms"):
            ms = row.get(name)
            # Python integers are finite. Converting a large one to float can overflow.
            assert type(ms) is int or (type(ms) is float and math.isfinite(ms))
            assert ms >= 0
        if "proof" in row:
            assert row["passed"] == (row["proof"] and row.get("correct"))
        if "strict_passed" in row:
            assert not row["strict_passed"] or row["passed"]
        assert all(
            type(v.get(field)) is int and v[field] > 0
            for v in row["turns"]
            for field in ("input", "output")
        )
        for side in ["input", "output"]:
            # Older logs permit 5.0 as a summary of five tokens. The turn
            # counts above are exact integers and booleans cannot be totals.
            assert type(row.get(side)) in (int, float)
            assert row[side] == sum(t[side] for t in row["turns"])
        row["tokens"] = row["input"] + row["output"]
        available = 0
        for turn in row["turns"]:
            for field in ("prefilled", "reused"):
                assert (field in turn) == tracked
                count = turn.get(field, 0)
                assert type(count) is int and 0 <= count <= turn["input"]
            assert turn.get("reused", 0) <= available
            assert turn.get("prefilled", turn["input"]) > 0
            assert turn.get("prefilled", turn["input"]) + turn.get("reused", 0) == turn["input"]
            available = turn["input"] + turn["output"]
        row["cached"] = sum(t.get("reused", 0) for t in row["turns"])
        row["fresh"] = row["tokens"] - row["cached"]
        assert row["tokens"] > 0 and row["wall_ms"] > 0
    assert all(len(s) == 1 for s in ids.values())
    return rows


def stats(rows):
    n = len(rows)
    if not n:
        return {}

    def total(col):
        return sum(r[col] for r in rows)

    durations = sorted(r["wall_ms"] for r in rows)
    return dict(
        n=n,
        passed=total("passed"),
        completion=round(100 * total("passed") / n, 2),
        correct=sum(r.get("correct", r["passed"]) for r in rows),
        prompts=total("input"),
        generated=total("output"),
        tokens=total("tokens"),
        cached=total("cached"),
        fresh=total("fresh"),
        mean_tokens=round(total("tokens") / n, 2),
        turns=sum(len(r["turns"]) for r in rows),
        strict_passed=sum(r.get("strict_passed", r["passed"]) for r in rows),
        tools=sum(len(r["actions"]) for r in rows),
        reads=(
            sum(len(r["reads"]) for r in rows) if all("reads" in r for r in rows) else None
        ),
        native_calls=(
            sum(len(r["native_calls"]) for r in rows)
            if all("native_calls" in r for r in rows)
            else None
        ),
        no_evidence=sum(r.get("proof") is False for r in rows),
        wrappers=sum(t.get("unwrapped", False) for r in rows for t in r["turns"]),
        tokens_per_pass=round(total("tokens") / total("passed"), 2) if total("passed") else None,
        fresh_per_pass=round(total("fresh") / total("passed"), 2) if total("passed") else None,
        wall_s_per_pass=round(total("wall_ms") / 1000 / total("passed"), 3)
        if total("passed")
        else None,
        wall_s=round(total("wall_ms") / 1e3, 3),
        mean_ms=round(total("wall_ms") / n, 2),
        p50_ms=round(st.median(durations), 2),
        p95_ms=round(durations[math.ceil(0.95 * n) - 1], 2),
        model_ms=round(total("model_ms") / n, 2),
        tool_ms=round(total("tool_ms") / n, 2),
        failures=dict(Counter(r["kind"] for r in rows if not r["passed"])),
    )


def contrast(pairs):
    if not pairs:
        return {}

    def change(col):
        av = sum(a[col] for a, b in pairs)
        bv = sum(b[col] for a, b in pairs)
        return round(100 * (1 - bv / av), 2) if av else None

    gains = sum(b["passed"] and not a["passed"] for a, b in pairs)
    losses = sum(a["passed"] and not b["passed"] for a, b in pairs)
    return dict(
        n=len(pairs),
        token_drop=change("tokens"),
        latency_drop=change("wall_ms"),
        fresh_drop=change("fresh"),
        prompt_drop=change("input"),
        output_drop=change("output"),
        completion_pp=round(100 * (gains - losses) / len(pairs), 2),
        gains=gains,
        losses=losses,
        faster=sum(b["wall_ms"] < a["wall_ms"] for a, b in pairs),
        fewer_tokens=sum(b["tokens"] < a["tokens"] for a, b in pairs),
    )


def paired(rows, reference="auto"):
    arms = sorted({r["arm"] for r in rows})
    assert reference in arms
    index = {arm: {(r["seed"], r["kind"]): r for r in rows if r["arm"] == arm} for arm in arms}
    target = index[reference]
    diffs = {}
    for arm, data in index.items():
        if arm == reference:
            continue
        assert data.keys() == target.keys(), (arm, data.keys() ^ target.keys())
        pairs = [(data[k], target[k]) for k in sorted(data)]
        diffs[arm] = dict(
            all=contrast(pairs),
            both_pass=contrast([(a, b) for a, b in pairs if a["passed"] and b["passed"]]),
        )
    return dict(
        metrics={arm: stats(list(data.values())) for arm, data in index.items()}, compared_to=diffs
    )


def summarize(rows, target="auto"):
    result = paired(rows, target)
    for feature in ("seed", "kind", "hit", "prefetch"):
        if feature in rows[0]:
            result[feature] = {
                str(v): paired([r for r in rows if r[feature] == v], target)
                for v in sorted({r[feature] for r in rows})
            }
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("--target", default="auto")
    args = p.parse_args()
    print(json.dumps(summarize(read_rows(args.source), args.target), indent=2, ensure_ascii=False))
