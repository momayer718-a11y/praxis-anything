"""Paired analysis of checked observations. All-attempt costs retain failed edits."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import random
import sys
from statistics import median

from evidence import check, validate

ARM = ("manual", "auto")


def costs(row):
    i, c, o, t, _ = [sum(seq) for seq in zip(*row["usage"])]
    return {
        "tokens": i + o,
        "input": i,
        "cached": c,
        "output": o,
        "reasoning": t,
        "uncached_total": i - c + o,
        "us": row["total_us"],
        "session_us": row["session_us"],
        "verification_us": row["total_us"] - row["session_us"],
        "prepared_us": row["prepared_us"],
        "calls": len(row["calls"]),
        "reads": sum(c[0] in ("read", "search") for c in row["calls"]),
        "edits": sum(c[0] == "edit" for c in row["calls"]),
        "tests": len(row["tests"]),
        "added": row["grade"]["added"],
        "removed": row["grade"]["removed"],
    }


def paired(rows):
    check(len(rows) % 2 == 0, "incomplete pair")
    result = []
    for i in range(0, len(rows) - 1, 2):
        a, b = rows[i : i + 2]
        check(all(a[k] == b[k] for k in ("pair", "round", "model", "case", "task_hash")))
        check({a["arm"], b["arm"]} == set(ARM))
        m, t = (a, b) if a["arm"] == "manual" else (b, a)
        result.append(
            dict(
                pair=m["pair"],
                model=m["model"],
                case=m["case"],
                round=m["round"],
                first=a["arm"],
                route=t["route"],
                manual=m,
                auto=t,
                mc=costs(m),
                ac=costs(t),
            )
        )
    return result


def saving(m, a):
    return 100 * (1 - a / m) if m > 0 else None


def total(pairs, arm):
    counts = [r[arm[0] + "c"] for r in pairs]
    result = {k: sum(c[k] for c in counts) for k in counts[0]}
    result["accepted"] = sum(p[arm]["accepted"] for p in pairs)
    for flag in ("tested", "public", "hidden", "extra", "regression", "scope", "hygiene"):
        result[flag] = sum(p[arm]["grade"][flag] for p in pairs)
    result["median_us"] = median(c["us"] for c in counts)
    result["median_tokens"] = median(c["tokens"] for c in counts)
    result["interruptions"] = sum(p[arm]["interruptions"] for p in pairs)
    result["passes_pct"] = 100 * result["accepted"] / len(pairs)
    return result


def contrasts(pairs):
    if not pairs:
        return {"pairs": 0}
    m, a = [total(pairs, k) for k in ARM]
    ok = [p for p in pairs if all(p[k]["accepted"] for k in ARM)]
    gains = [p["pair"] for p in pairs if not p["manual"]["accepted"] and p["auto"]["accepted"]]
    losses = [p["pair"] for p in pairs if p["manual"]["accepted"] and not p["auto"]["accepted"]]
    summary = dict(
        pairs=len(pairs),
        manual=m,
        auto=a,
        delta_pp=a["passes_pct"] - m["passes_pct"],
        both=len(ok),
        gain=gains,
        loss=losses,
        neither=len(pairs) - len(ok) - len(gains) - len(losses),
    )
    metrics = [
        "tokens",
        "uncached_total",
        "input",
        "output",
        "calls",
        "reads",
        "session_us",
        "us",
        "verification_us",
    ]
    summary["saved_pct"] = {k: saving(m[k], a[k]) for k in metrics}
    summary["both_pass_saved_pct"] = {}
    summary["per_pass_saved_pct"] = {}
    for k in ("tokens", "us", "uncached_total"):
        summary["both_pass_saved_pct"][k] = saving(
            sum(p["mc"][k] for p in ok), sum(p["ac"][k] for p in ok)
        )
        summary["per_pass_saved_pct"][k] = (
            saving(m[k] / m["accepted"], a[k] / a["accepted"])
            if a["accepted"] and m["accepted"]
            else None
        )
        summary[k + "_win_pairs"] = sum(p["ac"][k] < p["mc"][k] for p in pairs)
        summary[k + "_median_pair_pct"] = median(saving(p["mc"][k], p["ac"][k]) for p in pairs)
    return summary


def grouped(pairs, key):
    groups = defaultdict(list)
    for p in pairs:
        groups[str(p[key])].append(p)
    return {k: contrasts(group) for k, group in sorted(groups.items())}


def sensitivity(pairs):
    """Leave out one entire case or model, keeping repeats and both arms together."""
    result = {}
    for name in ("case", "model"):
        choices = sorted({p[name] for p in pairs})
        if len(choices) <= 1:
            continue
        omit = {k: contrasts([p for p in pairs if p[name] != k]) for k in choices}
        result[name] = {
            k: {
                "tokens": v["saved_pct"]["tokens"],
                "us": v["saved_pct"]["us"],
                "delta_pp": v["delta_pp"],
            }
            for k, v in omit.items()
        }
    return result


def bootstrap(pairs, seed=64067, n=10000):
    """Descriptive robustness to reweighting sampled tasks and models, preserving repeats."""
    cells = defaultdict(list)
    for p in pairs:
        cells[p["case"], p["model"]].append(p)
    tasks = sorted({p["case"] for p in pairs})
    models = sorted({p["model"] for p in pairs})
    check(
        len(tasks) * len(models) == len(cells) and len({len(ps) for ps in cells.values()}) == 1,
        "balanced grid required",
    )
    data = {}
    for k, ps in cells.items():
        data[k] = [
            sum(p[a][metric] for p in ps)
            for metric in ("tokens", "us", "uncached_total")
            for a in ("mc", "ac")
        ]
        data[k].append(sum(int(p["auto"]["accepted"]) - int(p["manual"]["accepted"]) for p in ps))
    rng = random.Random(seed)
    series = defaultdict(list)
    for _ in range(n):
        x = rng.choices(tasks, k=len(tasks))
        y = rng.choices(models, k=len(models))
        totals = [sum(v) for v in zip(*(data[i, j] for i in x for j in y))]
        for k, i in (("tokens", 0), ("us", 2), ("uncached_total", 4)):
            series[k].append(saving(totals[i], totals[i + 1]))
        series["delta_pp"].append(100 * totals[6] / len(pairs))
    return {k: [sorted(values)[int(n * q)] for q in (0.025, 0.975)] for k, values in series.items()}


def report(rows, complete=True):
    remainder = None
    if len(rows) % 2:
        check(not complete, "missing second arm")
        r = rows[-1]
        remainder = {k: r[k] for k in ("pair", "arm", "case", "model", "total_tokens", "total_us")}
        print("Unpaired receipt excluded from preview", remainder, file=sys.stderr)
        rows = rows[:-1]
    pairs = paired(rows)
    check(pairs)
    results = {"overall": contrasts(pairs), "sensitivity": sensitivity(pairs)}
    if remainder is not None:
        results["unpaired"] = remainder
    for key in ("case", "model", "round", "first", "route"):
        results[key] = grouped(pairs, key)
    uninterrupted = [p for p in pairs if not any(p[a]["interruptions"] for a in ARM)]
    if len(uninterrupted) != len(pairs):
        results["omit_interrupted"] = contrasts(uninterrupted)
    if len(pairs) > 1:
        results["omit_slowest_pair"] = {}
        for arm in ARM:
            slowest = max(pairs, key=lambda p: p[arm]["total_us"])
            other = contrasts([p for p in pairs if p is not slowest])
            results["omit_slowest_pair"][arm] = dict(
                pair=slowest["pair"],
                case=slowest["case"],
                model=slowest["model"],
                round=slowest["round"],
                us=slowest[arm]["total_us"],
                saved_pct=other["saved_pct"],
            )
    if len(pairs) > 1:
        results["omit_expensive"] = {}
        for metric in ("tokens", "us"):
            ordered = sorted(
                pairs, key=lambda p: (-max(p["mc"][metric], p["ac"][metric]), p["pair"])
            )
            for fraction in (1, 5):
                n = max(1, len(ordered) * fraction // 100)
                trimmed = contrasts(ordered[n:])
                results["omit_expensive"][f"{metric}_{fraction}"] = {
                    "excluded": [p["pair"] for p in ordered[:n]],
                    "pairs": trimmed["pairs"],
                    "delta_pp": trimmed["delta_pp"],
                    "saved_pct": trimmed["saved_pct"],
                }
    if complete:
        results["reweighting"] = bootstrap(pairs)
    return results


def show(name, s):
    x, y = s["manual"], s["auto"]
    print(
        f"{name:<17} {s['pairs']:>3} {x['accepted']:>3} {y['accepted']:>3}  +{len(s['gain'])} -{len(s['loss'])}"
        f"    {s['saved_pct']['tokens']:>6.1f}% {s['saved_pct']['uncached_total']:>6.1f}% "
        f"{s['saved_pct']['us']:>6.1f}% {x['us'] / 1e6:>8.1f} {y['us'] / 1e6:>8.1f}"
    )


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("folder", type=Path)
    a.add_argument("--registration", type=Path)
    a.add_argument("--out", type=Path)
    a.add_argument("--partial", action="store_true")
    a.add_argument(
        "--by", nargs="*", choices=("case", "model", "first", "round", "route"), default=[]
    )
    args = a.parse_args()
    path = args.registration or args.folder / "registration.json"
    reg = json.loads(path.read_text())
    rows = [
        json.loads(line) for line in (args.folder / "observations.jsonl").read_text().splitlines()
    ]
    patches = json.loads((args.folder / "patches.json").read_text())
    validate(rows, patches, reg, partial=args.partial)
    result = report(rows, complete=not args.partial)
    if args.out:
        args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print("group             n   M   A   gain loss   tokens  fresh+o  wall    M(sec)   A(sec)")
    show("all", result["overall"])
    for key in args.by:
        for k, v in result[key].items():
            show(k, v)


if __name__ == "__main__":
    main()
