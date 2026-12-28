"""Measure the two newly specified fixes, keeping the earlier trials separate."""

import argparse
import json
from pathlib import Path

import analyze
import boundary
import direction_check
import evidence
from evidence import check
import overview
import prospective
import prospective_report
import review


def audit(folder, quick=False):
    reg = overview.read(folder / "registration.json")
    design = reg["study"]
    check(design["family"] == "boundary" and design["design"] == boundary.schedule())
    check(design["calibration"] == prospective.POLICY_HASH)
    check(set(design["cases"]) == set(design["features"]) == set(boundary.CASES))
    rows = [json.loads(s) for s in (folder / "observations.jsonl").read_text().splitlines()]
    patches = overview.read(folder / "patches.json")
    evidence.validate(rows, patches, reg)
    versions = {}
    for row in rows:
        case, version = row["case"], row["version"]
        feature = design["features"][case]
        if row["arm"] == "auto":
            check(row["route"] == feature["assigned"] == "symbol" and feature["blocks"] > 0)
        if patches[version]:
            key = (case, version)
            versions[key] = versions.get(key, False) or row["accepted"]
        else:
            check(not row["accepted"])
    for p in analyze.paired(rows):
        check(p["manual"]["prompt"] != p["auto"]["prompt"])
    book = overview.read(folder / "review.json")
    verdicts = review.coverage(book, versions)
    flags = {k for k, v in verdicts.items() if v == "defect"}
    screened = [dict(r, accepted=r["accepted"] and (r["case"], r["version"]) not in flags)
                for r in rows]
    report = dict(sessions=len(rows), unique=len(versions), verdicts=book["verdicts"],
                  original=prospective_report.summarize(rows, quick),
                  screened=prospective_report.summarize(screened, quick))
    retested, report["probes"] = direction_check.assess(
        rows, folder, overview.read(folder / "inspection.json")
    )
    report["rechecked"] = summarize_after_review(retested, flags, quick)
    return report


def summarize_after_review(rows, flags, quick):
    strict = [
        dict(r, accepted=r["accepted"] and (r["case"], r["version"]) not in flags)
        for r in rows
    ]
    return {
        "executable": prospective_report.summarize(rows, quick),
        "screened": prospective_report.summarize(strict, quick),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = audit(args.folder, args.quick)
    if args.out:
        args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print("Reviewed", result["unique"], result["verdicts"])
    for label, item in result["rechecked"].items():
        analyze.show("review " + label, item["overall"])
    for stage in ("original", "screened"):
        analyze.show(stage, result[stage]["overall"])
        for name, obj in result[stage]["case"].items():
            analyze.show(name, obj)


if __name__ == "__main__":
    main()
