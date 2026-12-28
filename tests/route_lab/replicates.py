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


def combine(inputs, target="auto"):
    groups = [read_rows(p) for p in inputs]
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
