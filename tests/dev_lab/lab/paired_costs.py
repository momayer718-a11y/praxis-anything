"""Count joint improvements and measure the slower tail without running any model."""

import argparse
import json
from pathlib import Path
from statistics import median

import analyze
import boundary_report
import direction_check
import later_check
from evidence import check
import fallback
import overview
import prospective_report
import review
import spot_checks


def describe(pairs):
    """Use the nearest rank for P90. Ties are never improvements."""
    if not pairs:
        return {"pairs": 0}
    n = len(pairs)
    tokens = {i for i, p in enumerate(pairs) if p["ac"]["tokens"] < p["mc"]["tokens"]}
    faster = {i for i, p in enumerate(pairs) if p["ac"]["us"] < p["mc"]["us"]}
    out = {
        "pairs": n,
        "fewer_tokens": len(tokens),
        "faster": len(faster),
        "both_lower": len(tokens & faster),
        "neither_lower": n - len(tokens | faster),
    }
    for key in ("tokens", "us"):
        a, b = [sorted(p[arm][key] for p in pairs) for arm in ("mc", "ac")]
        out[key] = dict(
            manual=sum(a),
            auto=sum(b),
            saved_pct=analyze.saving(sum(a), sum(b)),
            manual_p50=median(a),
            auto_p50=median(b),
            manual_p90=a[(9 * n - 1) // 10],
            auto_p90=b[(9 * n - 1) // 10],
            paired_median_delta=median(p["ac"][key] - p["mc"][key] for p in pairs),
        )
    return out


def compare(rows, flags):
    pairs = analyze.paired(rows)
    both = [p for p in pairs if all(p[arm]["accepted"] for arm in analyze.ARM)]
    clean = [
        p for p in both if all((p["case"], p[a]["version"]) not in flags for a in analyze.ARM)
    ]
    return {"all": describe(pairs), "joint_pass": describe(both), "joint_screened": describe(clean)}


def flagged(path):
    entries = overview.read(path)["observations"]
    return {(r["case"], r["version"]) for r in entries if r["review"] == "defect"}


def ledger(groups):
    """One final outcome per assigned item, with all recorded charges.

    This describes the actual work mix. Retry rules and timing of review
    checks differ between studies, so it is not a single treatment effect.
    """
    rows = []
    cases = set()
    for data, flags in groups:
        labels = {r["case"] for r in data}
        check(labels.isdisjoint(cases), "duplicate issue family")
        cases.update(labels)
        for p in analyze.paired(data):
            number = len(rows) // 2 + 1
            for arm in (p["first"], "auto" if p["first"] == "manual" else "manual"):
                r = p[arm]
                check(r["total_tokens"] == analyze.costs(r)["tokens"])
                ok = r["accepted"] and (r["case"], r["version"]) not in flags
                rows.append(dict(r, accepted=ok, pair=number))
    pairs = analyze.paired(rows)
    check(len({(p["case"], p["model"], p["round"]) for p in pairs}) == len(pairs))
    selected = [p for p in pairs if p["manual"]["accepted"] and p["auto"]["accepted"]]
    for p in pairs:
        p["family"] = p["model"].rsplit("-", 1)[-1]
        p["model_round"] = p["model"] + "/" + str(p["round"])
    return dict(
        overall=analyze.contrasts(pairs),
        sensitivity=analyze.sensitivity(pairs),
        case=analyze.grouped(pairs, "case"),
        model=analyze.grouped(pairs, "model"),
        model_round=analyze.grouped(pairs, "model_round"),
        family=analyze.grouped(pairs, "family"),
        round=analyze.grouped(pairs, "round"),
        joint=describe(selected),
        charged=describe(pairs),
    )


def fallback_costs(groups, expanded):
    """Replay routing plus one clean control on a failed automated check.

    Both policies are scored on later probes and static flags. The expanded
    trigger has hindsight and no time charge for the additional review.
    """
    pairs = []
    retries = skips = 0
    for initial, checked, flags in groups:
        check(len(initial) == len(checked))
        for sent, last in zip(analyze.paired(initial), analyze.paired(checked)):
            def screen(r):
                return dict(r, accepted=r["accepted"] and (r["case"], r["version"]) not in flags)

            for arm in analyze.ARM:
                check(sent[arm]["thread"] == last[arm]["thread"])
                check(sent[arm]["version"] == last[arm]["version"])
            m = screen(last["manual"])
            a = screen(last["auto"])
            check(last["route"] in ("discover", "symbol"))
            if last["route"] == "discover":
                check(m["prompt"] == a["prompt"])
                extra = a["prepared_us"]
                a = dict(m, total_us=m["total_us"] + extra,
                         prepared_us=m["prepared_us"] + extra, session_us=m["session_us"] + extra)
                skips += 1
            elif not (last if expanded else sent)["auto"]["accepted"]:
                check(not a["accepted"])
                a = fallback.chain(a, m)
                retries += 1
            pairs.append(dict(last, pair=len(pairs) + 1, manual=m, auto=a, ac=analyze.costs(a)))
    return {"restarts": retries, "skips": skips, "overall": analyze.contrasts(pairs)}


def report(base, private=False):
    # First verify every review binding against its task, full version and observed grade.
    reviewed = review.link(base, private)
    main_flags = flagged(base / ("quality/report.json" if private else "review.json"))
    initial = []
    repairs = []
    groups = {"reviewed": [], "workflow": [], "extended": []}
    seen = set()
    for family, home, data, suffix in (
        ("primary", base, base / "out", ""),
        ("transfer", base / "transfer", base / "out2", "2"),
    ):
        series, attempts, _ = overview.load(
            home,
            data if private else home,
            base / ("recovery" + suffix),
            base / "challenges",
            family,
            base / ("notes" + suffix),
        )
        repairs.extend(attempts)
        initial.extend(series["registered"])
        for row in series["registered"] + attempts:
            check(row["thread"] not in seen, "reused thread")
            seen.add(row["thread"])
        for name, entries in groups.items():
            offset = len(entries) // 2
            entries.extend(dict(r, pair=offset + r["pair"]) for r in series[name])
    out = {name: compare(rows, main_flags) for name, rows in groups.items()}
    for name, stage in (
        ("reviewed", "initial"), ("workflow", "final"), ("extended", "extended")
    ):
        check(out[name]["joint_screened"]["pairs"] == reviewed[stage]["if_all_flags_stand"]["both"])

    folder = base / "prospective"
    extra = prospective_report.audit(folder, quick=True)
    fresh_flags = flagged(folder / "review.json")
    rows = [json.loads(s) for s in (folder / "observations.jsonl").read_text().splitlines()]
    for r in rows:
        check(r["thread"] not in seen, "reused prospective thread")
        seen.add(r["thread"])
    fresh_initial = rows
    final, followups, _ = prospective_report.followup(folder, rows)
    for row in followups:
        check(row["thread"] not in seen, "reused repair thread")
        seen.add(row["thread"])
    verified = spot_checks.grade(rows, folder, overview.read(folder / "challenges.json"))
    passes = {r["thread"] for r in verified if r["accepted"]}
    initial_audit, final_audit = later_check.inspect(
        verified, final, folder, overview.read(folder / "inspection.json")
    )
    features = overview.read(folder / "registration.json")["study"]["features"]
    active = [r for r in rows if features[r["case"]]["blocks"]]
    placebo = [r for r in rows if not features[r["case"]]["blocks"]]
    for name, subset in (("all", rows), ("active", active), ("abstain", placebo)):
        result = compare(subset, fresh_flags)
        check(result["joint_screened"]["pairs"] == extra[name]["if_all_flags_stand"]["both"])
        validated = [dict(r, accepted=r["thread"] in passes) for r in subset]
        strict = compare(validated, fresh_flags)
        check(strict["joint_pass"]["pairs"] == extra[name]["rechecked"]["both"])
        check(strict["joint_screened"]["pairs"] == extra[name]["rechecked_and_screened"]["both"])
        result["rechecked"] = strict["joint_pass"]
        result["rechecked_and_screened"] = strict["joint_screened"]
        ids = {r["thread"] for r in subset}
        completed = compare([r for r in final if r["thread"] in ids], fresh_flags)
        check(completed["joint_screened"]["pairs"] == extra[name]["repair_screened"]["both"])
        check(completed["joint_pass"]["pairs"] == extra[name]["with_repair"]["overall"]["both"])
        for group, test, data in ((result, "later_initial_screened", initial_audit),
                                  (completed, "later_final_screened", final_audit)):
            clean = compare([r for r in data if r["thread"] in ids], fresh_flags)["joint_screened"]
            check(clean["pairs"] == extra[name][test]["both"])
            group["late_screened"] = clean
        out["prospective_" + name] = result
        out["followup_" + name] = completed
    folder = base / "boundary"
    last = boundary_report.audit(folder, quick=True)
    rows = [json.loads(s) for s in (folder / "observations.jsonl").read_text().splitlines()]
    for r in rows:
        check(r["thread"] not in seen, "reused boundary thread")
        seen.add(r["thread"])
    out["boundary"] = compare(rows, flagged(folder / "review.json"))
    check(out["boundary"]["joint_screened"]["pairs"] == last["screened"]["overall"]["both"])
    # The five new specifications used one frozen policy. Keep the original
    # single-attempt grades separate from the later, stricter screening.
    last_flags = flagged(folder / "review.json")
    inspected, _ = direction_check.assess(rows, folder, overview.read(folder / "inspection.json"))
    late_boundary = compare(inspected, last_flags)
    check(late_boundary["joint_screened"]["pairs"] == last["rechecked"]["screened"]["overall"]["both"])
    out["boundary"]["late_screened"] = late_boundary["joint_screened"]
    out["boundary"]["rechecked"] = late_boundary["joint_pass"]
    active_cases = {k for k, feat in features.items() if feat["blocks"]}
    active_audit = [r for r in initial_audit if r["case"] in active_cases]
    frozen_active = ledger([(active_audit, fresh_flags), (inspected, last_flags)])
    frozen = ledger([(initial_audit, fresh_flags), (inspected, last_flags)])
    executable = ledger([
        (groups["extended"], set()), (final_audit, set()), (inspected, set())
    ])
    actual = ledger([
        (groups["extended"], main_flags),
        (final_audit, fresh_flags),
        (inspected, last_flags),
    ])
    check(actual["overall"]["both"] == sum(
        out[group][level]["pairs"] for group, level in (
            ("extended", "joint_screened"),
            ("followup_all", "late_screened"),
            ("boundary", "late_screened"),
        )
    ))
    # A baseline for every original assignment before extra tests or repairs.
    initial.extend(fresh_initial)
    initial.extend(rows)
    first = ledger([(initial, set())])
    check(first["overall"]["pairs"] == actual["overall"]["pairs"])
    check(actual["charged"] == executable["charged"])
    check(all(actual["overall"][k]["accepted"] <= executable["overall"][k]["accepted"]
              for k in analyze.ARM))
    out["ledgers"] = dict(
        first=first, executable=executable, actual=actual, frozen=frozen, frozen_active=frozen_active
    )
    out["initial_steps"] = {}
    for arm in analyze.ARM:
        jobs = [r for r in initial if r["arm"] == arm]
        out["initial_steps"][arm] = {
            "attempts": len(jobs),
            "tried_edit": sum(any(c[0] == "edit" for c in r["calls"]) for r in jobs),
            "edited": sum(any(c[:2] == ["edit", True] for c in r["calls"]) for r in jobs),
            "ran_tests": sum(bool(r["tests"]) for r in jobs),
            "test_runs": sum(len(r["tests"]) for r in jobs),
            "last_edit_tested": sum(r["grade"]["tested"] for r in jobs),
            "passed": sum(r["accepted"] for r in jobs),
        }
    eligible = [(fresh_initial, initial_audit, fresh_flags), (rows, inspected, last_flags)]
    out["fallback"] = {}
    for mode, expanded in (("registered", False), ("later_tests", True)):
        result = fallback_costs(eligible, expanded)
        check(result["overall"]["manual"] == frozen["overall"]["manual"])
        check(result["skips"] == frozen["overall"]["pairs"] - frozen_active["overall"]["pairs"])
        out["fallback"][mode] = result
    # For receipt exceptions, omit both sides and every stage of the pair.
    # Use the original issue identity because pair numbers restart per study.
    def slot(r):
        return r["case"], r["model"], r["round"]

    sessions = initial + repairs + followups
    check(len(sessions) == len(seen))
    out["exceptions"] = {}
    for flag in ("failed_turn", "duplicate_updates", "interruptions"):
        affected = {slot(r) for r in sessions if r.get(flag)}
        if not affected:
            continue
        kept = []
        for entries, flags in ((groups["extended"], main_flags), (final_audit, fresh_flags),
                               (inspected, last_flags)):
            kept.append(([r for r in entries if slot(r) not in affected], flags))
        comparison = ledger(kept)["overall"]
        check(comparison["pairs"] + len(affected) == actual["overall"]["pairs"])
        check(sum(comparison[k]["tokens"] for k in analyze.ARM) ==
              sum(r["total_tokens"] for r in sessions if slot(r) not in affected))
        out["exceptions"][flag] = {
            "slots": sorted(affected),
            "sessions": sum(bool(r.get(flag)) for r in sessions),
            "comparison": comparison,
        }
    out["sessions"] = len(seen)
    return out


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("base", type=Path)
    a.add_argument("--private-layout", action="store_true")
    a.add_argument("--out", type=Path)
    args = a.parse_args()
    result = report(args.base, args.private_layout)
    if args.out:
        args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print("Independent coding sessions", result["sessions"])
    for name, groups in result.items():
        if name in ("sessions", "initial_steps"):
            continue
        if name == "exceptions":
            for flag, entry in groups.items():
                analyze.show("omit " + flag, entry["comparison"])
            continue
        if name == "fallback":
            for label, entry in groups.items():
                analyze.show("restart " + label, entry["overall"])
            continue
        if name == "ledgers":
            for label, entry in groups.items():
                analyze.show(label, entry["overall"])
            continue
        for key, values in groups.items():
            print(name, key, "both lower", values.get("both_lower", 0), "of", values["pairs"])


if __name__ == "__main__":
    main()
