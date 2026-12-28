"""Pool repeated serial measurements without counting reruns as new tasks.

Pass the same dataset, model and protocol each time. Repeats must have exactly
matching input hashes, task IDs and comparison arms. Timing totals use all
attempts, including errors. Output also exposes each run and task-level
disagreement across repeats.
"""

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

from summary import contrast, paired, read_rows, stats


def check_orders(groups, arms):
    """A different path need not mean a different rotation of the same study."""
    first = groups[0][0]
    n = len(arms)
    if not any("order" in r or "mirror" in r for g in groups for r in g):
        return  # Legacy observations from a study without randomized order.
    orders = set()
    positions = defaultdict(set)
    for rows in groups:
        order = rows[0]["order"]
        assert type(order) is int and order not in orders
        orders.add(order)
        for j, r in enumerate(rows):
            assert type(r["order"]) is int and r["order"] == order
            assert type(r["mirror"]) is bool and r["mirror"] == first["mirror"]
            assert r.get("suite") == first.get("suite")
            assert r.get("shared_tool") == first.get("shared_tool")
            header = rows[j - j % n]
            key = r["seed"], r["kind"]
            assert key == (header["seed"], header["kind"])
            positions[key, r["arm"]].add(j % n)
    assert orders == set(range(1, n + 1))
    assert all(len(seen) == n for seen in positions.values())


def content_sensitivity(maps, keys, arm, target):
    """Keep all questions on a file together when testing input dependence.

    Reduce repetitions first. Each row below has weight, passes, logical
    tokens, fresh tokens and median wall time, with the two arms adjacent.
    Hashes are grouping keys only and are never included in the summary.
    """
    groups = defaultdict(list)
    for key in keys:
        digest = maps[0][key + (arm,)].get("sha256")
        if not digest:
            return None
        a, b = ([d[key + (label,)] for d in maps] for label in (arm, target))
        assert all(r["sha256"] == digest for r in a + b)
        row = [1]
        for field in ("passed", "tokens", "fresh", "wall_ms"):
            reduce = statistics.median if field == "wall_ms" else statistics.mean
            row.extend(reduce(r[field] for r in batch) for batch in (a, b))
        groups[digest].append(row)

    def totals(rows):
        return [sum(column) for column in zip(*rows, strict=True)]

    def changes(values):
        n, p0, p1, t0, t1, f0, f1, s0, s1 = values
        return dict(
            completion_pp=round(100 * (p1 - p0) / n, 2),
            token_drop=round(100 * (1 - t1 / t0), 2),
            fresh_drop=round(100 * (1 - f1 / f0), 2),
            median_wall_drop=round(100 * (1 - s1 / s0), 2),
        )

    blocks = [totals(rows) for rows in groups.values()]
    equal = [[v / row[0] for v in row] for row in blocks]

    def drop_ranges(weighted):
        if len(weighted) < 2:
            return {}
        whole = totals(weighted)
        ranges = {}
        omissions = [
            changes([a - b for a, b in zip(whole, row, strict=True)]) for row in weighted
        ]
        for name in omissions[0]:
            values = [d[name] for d in omissions]
            ranges[name] = [min(values), max(values)]
        return ranges

    return dict(
        distinct_inputs=len(blocks),
        equal_input_weight=changes(totals(equal)),
        omit_one_input_question_weight=drop_ranges(blocks),
        omit_one_input_equal_input_weight=drop_ranges(equal),
    )


def timing_sensitivity(maps, keys, arm, target):
    """Secondary timing diagnostics. Always keep failures and complete pairs."""
    totals = []
    first, second = [], []
    two_way = len(maps) == 2 and "order" in next(iter(maps[0].values()))
    for key in keys:
        times = []
        for rows in maps:
            x = rows[key + (arm,)]["wall_ms"]
            y = rows[key + (target,)]["wall_ms"]
            times.append((x, y))
        totals.append((max(max(pair) for pair in times), key, sum(x for x, _ in times),
                       sum(y for _, y in times)))
    if two_way:
        for rows in maps:
            entries = list(rows.values())
            for a, b in zip(entries[::2], entries[1::2], strict=True):
                if a["arm"] == target:
                    first.append((b["wall_ms"], a["wall_ms"]))
                else:
                    second.append((a["wall_ms"], b["wall_ms"]))
        assert len(first) == len(second) == len(keys)

    def saving(pairs):
        before = sum(x for x, _ in pairs)
        return round(100 * (1 - sum(y for _, y in pairs) / before), 2) if before else None

    # One ratio per question, with equal weight regardless of its duration.
    pct = [100 * (1 - y / x) for _, _, x, y in totals if x > 0]
    # Remove at most 5% of questions in a separate diagnostic. Rank by
    # the slowest *individual* attempt on either path in any rotation.
    remove = len(keys) // 20
    kept = sorted(totals, key=lambda t: (-t[0], repr(t[1])))[remove:]
    return dict(
        median_question_saved_pct=round(statistics.median(pct), 2) if len(pct) == len(keys) else None,
        slow_questions_omitted=remove,
        remaining_time_saved_pct=saving([(x, y) for _, _, x, y in kept]) if remove else None,
        candidate_first_saved_pct=saving(first),
        candidate_second_saved_pct=saving(second),
    )


def combine(inputs, target="auto"):
    groups = [read_rows(p) for p in inputs]
    assert groups
    assert len({"reused" in rows[0]["turns"][0] for rows in groups}) == 1
    maps = []
    for rows in groups:
        paired(rows, target)
        index = {(r["seed"], r["kind"], r["arm"]): r for r in rows}
        if maps:
            assert index.keys() == maps[0].keys()
            for k, row in index.items():
                assert bool(row.get("aware")) == bool(maps[0][k].get("aware"))
                for col in ("sha256", "staged", "size", "prefetch"):
                    assert row.get(col) == maps[0][k].get(col), (col, k)
        maps.append(index)
    arms = sorted({r["arm"] for r in groups[0]})
    assert len(set(Path(p).resolve() for p in inputs)) == len(inputs)
    check_orders(groups, arms)
    keys = [k[:2] for k in maps[0] if k[2] == target]
    out = dict(repetitions=len(inputs), unique_tasks=len(keys), arms={}, vs={}, runs=[])
    for arm in arms:
        by_task = [[d[t + (arm,)] for d in maps] for t in keys]
        totals = stats([row for series in by_task for row in series])
        totals.update(
            always_pass=sum(all(r["passed"] for r in series) for series in by_task),
            sometimes_pass=sum(len({r["passed"] for r in series}) > 1 for series in by_task),
            varied_tokens=sum(len({r["tokens"] for r in series}) > 1 for series in by_task),
            mean_batch_s=round(totals["wall_s"] / len(inputs), 3),
            mean_batch_tokens=round(totals["tokens"] / len(inputs), 2),
            mean_batch_fresh=round(totals["fresh"] / len(inputs), 2),
        )
        out["arms"][arm] = totals
        if arm == target:
            continue
        pairs = [(d[k + (arm,)], d[k + (target,)]) for d in maps for k in keys]
        totals = contrast(pairs)
        both = contrast([(a, b) for a, b in pairs if a["passed"] and b["passed"]])
        strata = defaultdict(list)
        for a, b in pairs:
            strata[str(a["seed"])].append((a, b))
        median = [
            (
                statistics.median(d[k + (arm,)]["wall_ms"] for d in maps),
                statistics.median(d[k + (target,)]["wall_ms"] for d in maps),
            )
            for k in keys
        ]
        out["vs"][arm] = dict(
            all=totals,
            both_pass=both,
            by_block={s: contrast(v) for s, v in strata.items()},
            content_sensitivity=content_sensitivity(maps, keys, arm, target),
            timing_sensitivity=timing_sensitivity(maps, keys, arm, target),
            faster_median=sum(y < x for x, y in median),
            median_wall_drop=round(
                100 * (1 - sum(y for _, y in median) / sum(x for x, _ in median)), 2
            ),
        )
    for source, rows in zip(inputs, groups):
        q = paired(rows, target)
        out["runs"].append(
            dict(
                file=Path(source).name,
                passed={a: r["passed"] for a, r in q["metrics"].items()},
                contrasts={a: x["all"] for a, x in q["compared_to"].items()},
            )
        )
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("inputs", nargs="+", type=Path)
    p.add_argument("--target", default="auto")
    args = p.parse_args()
    print(json.dumps(combine(args.inputs, args.target), indent=2, ensure_ascii=False))
