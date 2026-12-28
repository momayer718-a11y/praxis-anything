"""Recompute combined totals from the public per-session receipts, without executing patches."""

import argparse
from collections import Counter
import json
from pathlib import Path

import analyze
import challenge
from evidence import check, validate
import isolated
import recovery


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def followups(repairs, plan, strict):
    after = [json.loads(s) for s in (repairs / "observations.jsonl").read_text().splitlines()]
    fixes = read(repairs / "patches.json")
    check(
        [recovery.key(r) for r in strict if not r["accepted"]] == [j["slot"] for j in plan["jobs"]]
    )
    check(len(after) == len(plan["jobs"]) and {r["version"] for r in after} == set(fixes))
    known = {recovery.key(r): r for r in strict}
    for r, j in zip(after, plan["jobs"]):
        check(recovery.key(r) == j["slot"] and known[j["slot"]]["version"] == j["source_version"])
        check(r["task_hash"] == j["task_hash"])
        pseudo = {
            "study": {"design": [j["row"]], "cases": {r["case"]: j["task_hash"]}},
            "counts": {r["case"]: j["counts"]},
        }
        validate([r], {r["version"]: fixes[r["version"]]}, pseudo)
    return after, fixes


def load(base, data, repairs, challenges, tag, extension=None):
    reg = read(base / "registration.json")
    rows = [json.loads(s) for s in (data / "observations.jsonl").read_text().splitlines()]
    patches = read(data / "patches.json")
    validate(rows, patches, reg)
    checks = read(data / "challenges.json")
    files = challenge.assignment(rows, challenges)
    strict = challenge.grade(rows, checks, files)
    report = {"registered": rows, "reviewed": strict}
    if not repairs.is_dir():
        return report, [], {}
    restart = read(repairs / "registration.json")
    plan = restart["workflow"]
    check(
        plan["family"] == tag
        and plan["review_note"] is False
        and plan["parent"] == isolated.obj_digest([reg, rows, patches, checks])
    )
    strict = recovery.unified_rows(strict, files, plan["unified"])
    report["confirmed"] = strict
    after, fixes = followups(repairs, plan, strict)
    timed = restart["diagnostics"].copy()
    check(set(timed) == {recovery.key(r) for r in rows if r["case"] in files})
    for r, s in zip(rows, strict):
        us, ok = timed.get(recovery.key(r), [0, True])
        check(type(us) is int and us >= 0 and type(ok) is bool)
        check(s["accepted"] == (r["accepted"] and ok))
        if r["case"] in files:
            check(us > recovery.confirmation_us(plan["unified"].get(recovery.key(r), {})))
    report["workflow"] = recovery.totals(strict, after, timed)
    if extension is not None:
        further = read(extension / "registration.json")
        last = further["workflow"]
        check(further["diagnostics"] == recovery.note_times(last["unified"]))
        check(last["family"] == tag and last["review_note"] is True)
        check(last["parent"] == isolated.obj_digest([restart, after, fixes]))
        additions = challenge.assignment(rows, challenges.parent / "compatibility")
        extended_gate = recovery.unified_rows(report["workflow"], additions, last["unified"])
        report["pre_note"] = extended_gate
        more, _ = followups(extension, last, extended_gate)
        extra_times = further["diagnostics"]
        report["extended"] = recovery.totals(extended_gate, more, extra_times)
        for slot, (us, ok) in extra_times.items():
            earlier = timed.get(slot, [0, True])
            timed[slot] = [earlier[0] + us, earlier[1] and ok]
        after = after + more
    return report, after, timed


def context_cost(rows):
    """Token accounting by request, without presuming one request per tool action."""
    result = {}
    for arm in analyze.ARM:
        jobs = [r for r in rows if r["arm"] == arm]
        first_input = sum(r["usage"][0][0] for r in jobs)
        later_input = sum(c[0] for r in jobs for c in r["usage"][1:])
        output = sum(c[2] for r in jobs for c in r["usage"])
        check(first_input + later_input + output == sum(r["total_tokens"] for r in jobs))
        result[arm] = {
            "sessions": len(jobs),
            "requests": sum(len(r["usage"]) for r in jobs),
            "first_input": first_input,
            "later_input": later_input,
            "output": output,
            "first_cached": sum(r["usage"][0][1] for r in jobs),
            "later_cached": sum(c[1] for r in jobs for c in r["usage"][1:]),
            "attempted_edit_first": sum(bool(r["calls"]) and r["calls"][0][0] == "edit" for r in jobs),
            "rejected_actions": sum(not c[1] for r in jobs for c in r["calls"]),
        }
    return result


def summarize(families, *, complete=True):
    all_rows = []
    by_stage = {}
    summary = {}
    for name, (stages, after, timed) in families.items():
        first = stages["registered"]
        all_rows.extend(first + after)
        repaired_slots = {recovery.key(r) for r in after}
        final = stages.get("extended", stages.get("workflow", first))
        summary[name] = {
            "initial_sessions": len(first),
            "repair_sessions": len(after),
            "accepted_repair_sessions": sum(r["accepted"] for r in after),
            "distinct_repaired_slots": len(repaired_slots),
            "accepted_final_repaired_slots": sum(
                r["accepted"] for r in final if recovery.key(r) in repaired_slots
            ),
            "diagnostic_us": sum(t[0] for t in timed.values()),
            "repair_tokens": sum(r["total_tokens"] for r in after),
            "repair_us": sum(r["total_us"] for r in after),
        }
        for stage, data in stages.items():
            summary[name][stage] = analyze.report(data, complete=complete)
            combined = by_stage.setdefault(stage, [])
            offset = len(combined) // 2
            combined.extend(dict(r, pair=offset + r["pair"]) for r in data)
    check(len({r["thread"] for r in all_rows}) == len(all_rows), "thread collision")
    if "workflow" in by_stage:
        check(len(by_stage["registered"]) == len(by_stage["workflow"]))
    summary["sessions"] = len(all_rows)
    summary["context"] = {
        "first_attempts": context_cost(by_stage["registered"]),
        "all_sessions": context_cost(all_rows),
    }
    summary["tokens"] = sum(r["total_tokens"] for r in all_rows)
    summary["cached"] = sum(v[1] for r in all_rows for v in r["usage"])
    summary["unique_versions"] = len({(r["case"], r["version"]) for r in all_rows})
    summary["by_model"] = dict(Counter(r["model"] for r in all_rows))
    summary["by_stage"] = {
        k: analyze.report(rows, complete=complete) for k, rows in by_stage.items()
    }
    if "workflow" in by_stage:
        stage = "extended" if "extended" in by_stage else "workflow"
        check(len(by_stage[stage]) == len(by_stage["registered"]))
        overall = summary["by_stage"][stage]["overall"]
        check(sum(overall[k]["tokens"] for k in analyze.ARM) == summary["tokens"])
        check(
            sum(overall[k]["us"] for k in analyze.ARM)
            == sum(r["total_us"] for r in all_rows)
            + sum(summary[f]["diagnostic_us"] for f in families)
        )
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--private-layout", action="store_true")
    p.add_argument("--extended", action="store_true", help="Include a second repair with review notes")
    p.add_argument("--quick", action="store_true", help="Skip the reweighting exercise")
    args = p.parse_args()
    base = args.base.resolve()
    families = {}
    for tag, folder, data, repair in (
        ("primary", base, "out", "recovery"),
        ("transfer", base / "transfer", "out2", "recovery2"),
    ):
        results = base / data if args.private_layout else folder
        extension = base / ("notes" if tag == "primary" else "notes2") if args.extended else None
        families[tag] = load(folder, results, base / repair, base / "challenges", tag, extension)
    summary = summarize(families, complete=not args.quick)
    for stage, rep in summary["by_stage"].items():
        analyze.show(stage, rep["overall"])
    print("verified", summary["sessions"], "distinct sessions,", summary["tokens"], "total tokens")
    if args.out:
        args.out.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
