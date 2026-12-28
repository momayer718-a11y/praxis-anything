"""Check the new-task calibration trial and contrast the active and abstaining subsets."""

import argparse
import json
from pathlib import Path

import analyze
import evidence
from evidence import check
import overview
import prospective
import review
import recovery
import isolated
import spot_checks
import later_check


def summarize(rows, quick):
    pairs = analyze.paired(rows)
    out = dict(
        overall=analyze.contrasts(pairs),
        sensitivity=analyze.sensitivity(pairs),
        model=analyze.grouped(pairs, "model"),
        case=analyze.grouped(pairs, "case"),
        first=analyze.grouped(pairs, "first"),
        round=analyze.grouped(pairs, "round"),
    )
    if not quick:
        out["reweighting"] = analyze.bootstrap(pairs)
    return out


def followup(folder, rows):
    """Verify the additional study, recomputing the exact set of eligible attempts."""
    read = overview.read
    book = read(folder / "repair" / "registration.json")
    plan = book["workflow"]
    extra = read(folder / "challenges.json")
    reg = read(folder / "registration.json")
    patches = read(folder / "patches.json")
    check(plan["family"] == "prospective" and not plan["review_note"])
    check(plan["calibration"] == prospective.POLICY_HASH)
    check(plan["parent"] == isolated.obj_digest([reg, rows, patches, extra]))
    files = spot_checks.files_for(rows, folder)
    stricter = spot_checks.grade(rows, folder, extra)
    confirmed = recovery.unified_rows(stricter, files, plan["unified"])
    # The first-attempt ledger uses isolated review grades. Its reported
    # outcomes must agree with the combined suite used for repair eligibility.
    check(
        [r["accepted"] for r in stricter] == [r["accepted"] for r in confirmed],
        "isolated grades differ from the combined suite",
    )
    attempts, changed = overview.followups(folder / "repair", plan, confirmed)
    readings = book["diagnostics"]
    check(set(readings) == {recovery.key(r) for r in rows if r["case"] in files})
    for source, target in zip(rows, confirmed):
        slot = recovery.key(source)
        us, qualified = readings.get(slot, [0, True])
        check(evidence.natural(us) and type(qualified) is bool)
        check(target["accepted"] == (source["accepted"] and qualified))
        if slot in readings:
            check(us > recovery.confirmation_us(plan["unified"].get(slot, {})))
    check(len({r["thread"] for r in rows + attempts}) == len(rows) + len(attempts))
    return recovery.totals(confirmed, attempts, readings), attempts, changed


def audit(folder, quick=False):
    read = overview.read
    reg = read(folder / "registration.json")
    study = reg["study"]
    check(study["family"] == "prospective")
    check(study["design"] == prospective.schedule())
    check(study["calibration"] == prospective.POLICY_HASH)
    check(set(study["cases"]) == set(prospective.CASES) == set(study["features"]))
    rows = [json.loads(line) for line in (folder / "observations.jsonl").read_text().splitlines()]
    patches = read(folder / "patches.json")
    evidence.validate(rows, patches, reg)
    revisions = {}
    active = set()
    for row in rows:
        issue, version = row["case"], row["version"]
        decision = study["features"][issue]
        if row["arm"] == "auto":
            check(row["route"] == decision["assigned"])
            if decision["blocks"]:
                active.add(issue)
        if patches[version]:
            key = (issue, version)
            revisions[key] = revisions.get(key, False) or row["accepted"]
        else:
            check(not row["accepted"])
    check(active == {"claim", "private_constant"})
    for pair in analyze.paired(rows):
        identical = pair["manual"]["prompt"] == pair["auto"]["prompt"]
        check(identical == (pair["case"] not in active), "unexpected opening prompt")
    initial_unique = len(revisions)
    final, attempts, changed = followup(folder, rows)
    for r in attempts:
        k = r["case"], r["version"]
        if changed[r["version"]]:
            revisions[k] = revisions.get(k, False) or r["accepted"]
        else:
            check(not r["accepted"])
    book = read(folder / "review.json")
    verdicts = review.coverage(book, revisions)
    disputed = {key for key, verdict in verdicts.items() if verdict == "defect"}
    checked = spot_checks.grade(rows, folder, read(folder / "challenges.json"))
    initial_audit, final_audit = later_check.inspect(
        checked, final, folder, read(folder / "inspection.json")
    )
    passed = {r["thread"] for r in checked if r["accepted"]}
    result = {"unique": len(revisions), "verdicts": book["verdicts"]}
    result["witnesses"] = later_check.individual(
        rows, final, folder, read(folder / "inspection.json")["single"]
    )
    # Record the later Unicode check alone. A failure on an earlier test
    # cannot establish that the same patch failed this specific witness.
    unicode_versions = read(folder / "inspection.json")["unicode"]["versions"][later_check.CASE]
    result["unicode_only"] = {}
    for name, entries in (("initial", rows), ("final", final)):
        versions = [r["version"] for r in entries if r["case"] == later_check.CASE]
        result["unicode_only"][name] = {
            "submissions": len(versions),
            "unique": len(set(versions)),
            "passed": sum(unicode_versions[v]["ok"] for v in versions),
        }
    result["initial_unique"] = initial_unique
    repeated = [
        dict(pair=r["pair"], arm=r["arm"], tokens=r["total_tokens"], us=r["total_us"],
             duplicates=r["duplicate_updates"])
        for r in attempts if r.get("duplicate_updates")
    ]
    result["repeated_usage"] = repeated
    if repeated:
        excluded = {v["pair"] for v in repeated}
        clean = analyze.paired([r for r in final if r["pair"] not in excluded])
        result["without_repeated_usage_pairs"] = analyze.contrasts(clean)
    result["repair_sessions"] = len(attempts)
    result["sessions"] = len(rows) + len(attempts)
    options = {
        "all": rows,
        "active": [r for r in rows if r["case"] in active],
        "abstain": [r for r in rows if r["case"] not in active],
    }
    for key, subset in options.items():
        flagged = [r for r in subset if (r["case"], r["version"]) in disputed]
        worst = [dict(r, accepted=r["accepted"] and r not in flagged) for r in subset]
        summary = summarize(subset, quick)
        summary["flagged"] = {a: sum(r["arm"] == a for r in flagged) for a in analyze.ARM}
        summary["flagged_pass"] = [[r["pair"], r["arm"]] for r in flagged if r["accepted"]]
        summary["if_all_flags_stand"] = analyze.contrasts(analyze.paired(worst))
        for label, source in (("rechecked", subset), ("rechecked_and_screened", worst)):
            strict = [dict(r, accepted=r["accepted"] and r["thread"] in passed) for r in source]
            pairs = analyze.paired(strict)
            summary[label] = analyze.contrasts(pairs)
            summary[label + "_by_case"] = analyze.grouped(pairs, "case")
            summary[label + "_by_model"] = analyze.grouped(pairs, "model")
        ids = {r["thread"] for r in subset}
        last = [r for r in final if r["thread"] in ids]
        check(len(last) == len(subset))
        screened = [dict(r, accepted=r["accepted"] and (r["case"], r["version"]) not in disputed)
                    for r in last]
        summary["with_repair"] = summarize(last, quick)
        summary["repair_screened"] = analyze.contrasts(analyze.paired(screened))
        summary["repair_screened_by_model"] = analyze.grouped(analyze.paired(screened), "model")
        for name, audits in (("later_initial", initial_audit), ("later_final", final_audit)):
            audited = [r for r in audits if r["thread"] in ids]
            pairs = analyze.paired(audited)
            summary[name] = analyze.contrasts(pairs)
            summary[name + "_by_case"] = analyze.grouped(pairs, "case")
            both = [dict(r, accepted=r["accepted"] and (r["case"], r["version"]) not in disputed)
                    for r in audited]
            summary[name + "_screened"] = analyze.contrasts(analyze.paired(both))
        result[key] = summary
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--quick", action="store_true", help="skip task/model reweighting")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    result = audit(args.folder, args.quick)
    if args.out:
        args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print("Reviewed versions", result["unique"], result["verdicts"])
    for k in ("all", "active", "abstain"):
        analyze.show(k, result[k]["overall"])
        analyze.show(k + " rechecked", result[k]["rechecked"])
        analyze.show(k + " screened", result[k]["if_all_flags_stand"])
        analyze.show(k + " repaired", result[k]["with_repair"]["overall"])
        analyze.show(k + " repair screened", result[k]["repair_screened"])
        analyze.show(k + " final screened", result[k]["later_final_screened"])


if __name__ == "__main__":
    main()
