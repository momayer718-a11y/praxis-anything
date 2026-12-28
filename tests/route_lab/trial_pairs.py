"""Paired costs and per-question regressions for the numeric trial ledger."""

import argparse
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from statistics import median

import trial_book as ledger


def paired_cases(rows, arm):
    out = {}
    for r in rows:
        if r["arm"] != arm:
            continue
        for q, flag in zip(r["cases"].split("|"), r["passed"], strict=True):
            key = r["bank"], int(r["order"]), q
            assert key not in out
            out[key] = int(flag)
    return out


def cost_summary(rows):
    data = ledger.stats(rows)
    times = sorted(int(r["wall_us"]) / 1e6 for r in rows)
    data.update(
        reads=sum(int(r["reads"]) for r in rows),
        events=sum(int(r["events"]) for r in rows),
        median_s=median(times),
        p95_s=times[math.ceil(len(times) * 0.95) - 1],
        proof=sum(r["evidence"].count("1") for r in rows),
        correct=sum(r["correct"].count("1") for r in rows),
        single_nonempty_choice=sum(int(r["choices"]) == 1 for r in rows),
        source_matches=sum(r["source_match"] == "1" for r in rows),
        abstained=sum(int(r["abstain"]) for r in rows),
        encoding_fallbacks=sum(int(r["fallback"]) for r in rows),
        constrained=sum(int(r["choices"]) > 0 for r in rows),
    )
    return data


def saved(a, b):
    return {k: 100 * (1 - b[k] / a[k]) for k in ("tokens", "fresh", "seconds")}


def delivery(rows, arm):
    """Three requests arrive together. Serialize singles in their measured order."""
    groups = {}
    for r in rows:
        ids = r["cases"].split("|")
        if len(ids) == 3:
            for item in ids:
                key = r["bank"], item
                assert groups.setdefault(key, tuple(ids)) == tuple(ids)
    packets = defaultdict(list)
    for r in rows:
        if r["arm"] == arm:
            names = r["cases"].split("|")
            group = groups[r["bank"], names[0]]
            key = r["bank"], int(r["order"]), group
            packets[key].append((int(r["step"]), len(names), int(r["wall_us"])))
    first, all_done, waits = [], [], []
    for members in packets.values():
        elapsed = 0
        assert sum(n for _, n, _ in members) == 3
        for _, count, duration in sorted(members):
            elapsed += duration / 1e6
            waits.extend([elapsed] * count)
        first.append(waits[-3])
        all_done.append(elapsed)
    assert packets
    return {
        "reports": len(packets),
        "mean_first_reply_s": sum(first) / len(first),
        "mean_reply_per_question_s": sum(waits) / len(waits),
        "mean_last_reply_s": sum(all_done) / len(all_done),
        "p95_last_reply_s": sorted(all_done)[math.ceil(0.95 * len(all_done)) - 1],
    }


def repair(rows, arm):
    """Match the new greedy repeat to the object run with the same order."""
    return [
        {**r, "study": "repair", "arm": r["study"]}
        for r in rows
        if r["study"] in ("greedy", "object") and r["order"] == "2" and r["arm"] == arm
    ]


def recovery(rows, baseline):
    """Pair one repeated greedy reply per public task with one strict prefix attempt.

    The two experiments used different shuffles. Only question identities are
    matched, so their relative timing is descriptive. Keep the ledger unchanged.
    """
    assert baseline in ("strict", "tolerant")
    out = []
    for r in rows:
        if r["bank"] != "public" or r["order"] != "2" or r["model"] != ledger.SMALL:
            continue
        if r["study"] == "greedy" and r["arm"] == "auto":
            passed = r["passed"]
            if baseline == "tolerant":
                passed = str(int(r["correct"] == r["evidence"] == "1"))
            out.append(dict(r, study="recovery", arm=baseline, passed=passed))
        elif r["study"] == "cue" and r["arm"] == "lead":
            out.append(dict(r, study="recovery"))
    return out


def compare(rows, baseline, candidate):
    left, right = ([r for r in rows if r["arm"] == arm] for arm in (baseline, candidate))
    a, b = (cost_summary(x) for x in (left, right))
    if rows[0]["study"] in ("packets", "warm"):
        a["delivery"] = delivery(rows, baseline)
        b["delivery"] = delivery(rows, candidate)
    x, y = (paired_cases(rows, arm) for arm in (baseline, candidate))
    assert x.keys() == y.keys() and len(x) == a["attempts"] == b["attempts"]
    wins = sorted(k for k in x if x[k] < y[k])
    lost = sorted(k for k in x if x[k] > y[k])
    return {
        "banks": {name: sum(k[0] == name for k in x) for name in sorted({k[0] for k in x})},
        "baseline": a,
        "candidate": b,
        "saved": saved(a, b),
        "uplift_pp": 100 * (sum(y.values()) - sum(x.values())) / len(x),
        "questions": len({(g, q) for g, _, q in x}),
        "gains": wins,
        "losses": lost,
        "distinct_gained": len({(g, q) for g, _, q in wins}),
        "distinct_lost": len({(g, q) for g, _, q in lost}),
        "paired_success": sum(x[k] * y[k] for k in x),
        "paired_costs": cost_counts(rows, baseline, candidate),
    }


def by_menu(rows, baseline, candidate):
    """Pair each answer with the number of alternatives in the candidate's menu.

    A single nonempty answer can still be refused. A zero includes both
    ineligible tasks and any fallback to the general reader.
    """

    def key(row):
        return row["bank"], row["order"], row["cases"]

    eligible = {}
    for r in rows:
        if r["arm"] == candidate:
            assert key(r) not in eligible
            eligible[key(r)] = min(2, int(r["choices"]))
    result = {}
    for count, label in enumerate(("no_menu", "one_choice", "multiple_choices")):
        selected = [
            r for r in rows if r["arm"] in (baseline, candidate) and eligible[key(r)] == count
        ]
        if not selected:
            continue
        v = compare(selected, baseline, candidate)
        result[label] = {
            "questions": v["questions"],
            "attempts": v["baseline"]["attempts"],
            "baseline_passed": v["baseline"]["passed"],
            "candidate_passed": v["candidate"]["passed"],
            "gains": len(v["gains"]),
            "losses": len(v["losses"]),
            "saved": v["saved"],
        }
    assert sum(q["attempts"] for q in result.values()) == len(eligible)
    return result


def per_order(rows, baseline, candidate):
    """Keep all arms in each rotation so the original groups remain identifiable."""
    groups = defaultdict(list)
    for r in rows:
        groups[int(r["order"])].append(r)
    banks = {r["bank"] for r in rows}
    result = []
    for order, group in sorted(groups.items()):
        assert {r["bank"] for r in group} == banks
        match = compare(group, baseline, candidate)
        result.append(
            {
                "order": order,
                "questions": match["questions"],
                "baseline_passed": match["baseline"]["passed"],
                "candidate_passed": match["candidate"]["passed"],
                "gains": len(match["gains"]),
                "losses": len(match["losses"]),
                "saved": match["saved"],
            }
        )
    return result


def clusters(rows, baseline, candidate, *, by_order=False):
    """Pool repeat orders by question. Preserve intact triads when testing joint sessions."""
    groups = {}
    for r in rows:
        ids = r["cases"].split("|")
        if len(ids) > 1:
            for i in ids:
                key = r["bank"], i
                assert groups.setdefault(key, tuple(ids)) == tuple(ids)
    data = defaultdict(lambda: [[], []])
    # Run blocks may be stored in any order. First occurrence in the measured
    # schedule gives a reproducible cluster order for a fixed sampling seed.
    for r in sorted(rows, key=lambda r: (r["bank"], int(r["order"]), int(r["step"]))):
        if r["arm"] not in (baseline, candidate):
            continue
        k = r["bank"], r["cases"].split("|")[0]
        key = k[0], groups.get(k, (k[1],))
        if by_order:
            key = (*key, int(r["order"]))
        data[key][int(r["arm"] == candidate)].append(r)
    out = []
    for left, right in data.values():
        a, b = ledger.stats(left), ledger.stats(right)
        assert a["attempts"] == b["attempts"] > 0
        out.append((a, b))
    return out


def cost_counts(rows, baseline, candidate):
    """Count strict cost reductions within the same question or group and order.

    A joint session has one clock for the entire report. Charge that once and
    sum the corresponding three single-session clocks on a serial baseline.
    """
    units = clusters(rows, baseline, candidate, by_order=True)
    counts = {"units": len(units), "fewer_tokens": 0, "faster": 0, "both": 0, "both_all_passed": 0}
    for a, b in units:
        shorter = b["tokens"] < a["tokens"]
        faster = b["seconds"] < a["seconds"]
        counts["fewer_tokens"] += shorter
        counts["faster"] += faster
        counts["both"] += shorter and faster
        counts["both_all_passed"] += (
            shorter and faster and a["passed"] == b["passed"] == a["attempts"]
        )
    return counts


def sensitivity(rows, baseline, candidate, draws=5000):
    """Descriptive task resampling only. No claim of random task selection."""
    units = clusters(rows, baseline, candidate)
    assert len(units) > 1
    columns = ("tokens", "fresh", "seconds")
    samples = [[tuple(side[k] for side in unit) for k in columns] for unit in units]

    def change(indices, c):
        a = sum(samples[i][c][0] for i in indices)
        b = sum(samples[i][c][1] for i in indices)
        return 100 * (1 - b / a)

    rng = random.Random(77017)
    n = len(samples)
    dist = {k: [] for k in columns}
    for _ in range(draws):
        subset = rng.choices(range(n), k=n)
        for j, k in enumerate(columns):
            dist[k].append(change(subset, j))
    lo, hi = int(0.025 * draws), int(0.975 * draws) - 1
    output = {"clusters": n, "draws": draws}
    for j, k in enumerate(columns):
        by_one = [change([i for i in range(n) if i != skip], j) for skip in range(n)]
        seq = sorted(dist[k])
        output[k] = {"leave_one_out": [min(by_one), max(by_one)], "resampled": [seq[lo], seq[hi]]}
    return output


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("study")
    ap.add_argument("model")
    ap.add_argument("baseline")
    ap.add_argument("candidate")
    ap.add_argument("--bank", nargs="+")
    ap.add_argument("--route", choices=("auto", "manual", "static"), help="repair pairs only")
    ap.add_argument(
        "--counterexample", action="store_true", help="symbols bank, original question only"
    )
    ap.add_argument("--sensitivity", action="store_true")
    ap.add_argument(
        "--by-menu",
        action="store_true",
        help="separate no menu, one choice and multiple choices for a copy candidate",
    )
    ap.add_argument(
        "--per-order", action="store_true", help="show paired losses and costs in each rotation"
    )
    ap.add_argument(
        "--ledger",
        type=Path,
        default=ledger.DOCS / "routing-trials.tsv",
        help="alternate complete trial ledger",
    )
    opts = ap.parse_args()
    if not __debug__:
        ap.error("enable assertions")
    data = ledger.check(ledger.read(opts.ledger))
    if opts.study == "repair":
        data = repair(data, opts.route or "auto")
    elif opts.route:
        ap.error("--route applies to decoder repair only")
    elif opts.study == "recovery":
        if opts.baseline not in ("strict", "tolerant") or opts.candidate != "lead":
            ap.error("recovery compares strict or tolerant greedy grading against lead")
        data = recovery(data, opts.baseline)
    rows = [
        r
        for r in data
        if r["study"] == opts.study
        and r["model"] == opts.model
        and (not opts.bank or r["bank"] in opts.bank)
    ]
    if opts.baseline == opts.candidate:
        ap.error("select two distinct policies")
    found = {r["bank"] for r in rows}
    if opts.bank and (found != set(opts.bank) or len(opts.bank) != len(found)):
        ap.error("unknown or repeated bank for this study and model")
    if opts.study == "cue" and "public" in found and len(found) > 1:
        ap.error("select --bank public or --bank fresh transfer separately")
    if found == {"symbols"}:
        rows = [r for r in rows if (r["cases"] == "lookup-streams") == opts.counterexample]
        if opts.counterexample and opts.sensitivity:
            ap.error("a single regression case cannot be resampled")
    elif opts.counterexample:
        ap.error("--counterexample requires the symbols bank")
    if opts.study in ("packets", "copy") and "confirmation" in found and len(found) > 1:
        ap.error("select --bank fresh transfer or --bank confirmation separately")
    if opts.study == "source" and len(found) > 1 and not found <= {"engineering", "evaluation"}:
        ap.error(
            "only engineering and evaluation can be pooled here. Select one other bank at a time"
        )
    if not rows or any(
        not {opts.baseline, opts.candidate} <= {r["arm"] for r in rows if r["bank"] == bank}
        for bank in {r["bank"] for r in rows}
    ):
        ap.error("select a study, model and banks that contain both policies")
    result = compare(rows, opts.baseline, opts.candidate)
    if opts.by_menu:
        if opts.study not in {"copy", "guard"} or opts.candidate not in {
            "literal",
            "reference",
            "guarded",
        }:
            ap.error("--by-menu requires a literal, reference or guarded copy candidate")
        result["by_menu"] = by_menu(rows, opts.baseline, opts.candidate)
    if opts.per_order:
        result["per_order"] = per_order(rows, opts.baseline, opts.candidate)
    if opts.sensitivity:
        result["sensitivity"] = sensitivity(rows, opts.baseline, opts.candidate)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
