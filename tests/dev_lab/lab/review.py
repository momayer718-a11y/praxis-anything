"""Link blinded reviews to the measured first and final revisions. No code execution."""

import argparse
from collections import Counter
import json
from pathlib import Path

import analyze
from evidence import check
import overview


def coverage(record, revisions):
    """A review is keyed by the complete version digest and the original issue."""
    verdicts = {}
    counts = Counter()
    for item in record["observations"]:
        label = item["case"], item["version"]
        verdict = item["review"]
        check(label in revisions and label not in verdicts, "unbound or duplicate review")
        check(verdict in ("clear", "note", "defect"))
        check(item["passed_in_at_least_one_run"] is revisions[label])
        if verdict != "clear":
            check(isinstance(item["reason"], str) and item["reason"].strip())
            check(isinstance(item["example"], str))
            check(bool(item["example"].strip()) == (verdict == "defect"))
        verdicts[label] = verdict
        counts[verdict] += 1
    check(len(verdicts) == len(revisions) == record["unique"] == record["assessed"])
    check(dict(counts) == record["verdicts"])
    return verdicts


def link(base, private=False):
    reviews = overview.read(base / ("quality/report.json" if private else "review.json"))
    revisions = {}
    joined = {"initial": [], "final": []}
    for name, folder, sub, retry, second in (
        ("primary", base, "out", "recovery", "notes"),
        ("transfer", base / "transfer", "out2", "recovery2", "notes2"),
    ):
        data = base / sub if private else folder
        fixes = base / retry
        extension = base / second if (base / second / "observations.jsonl").exists() else None
        stages, _, _ = overview.load(folder, data, fixes, base / "challenges", name, extension)
        check("workflow" in stages)
        sources = [data, fixes]
        levels = {"initial": "reviewed", "final": "workflow"}
        if extension is not None:
            sources.append(extension)
            levels["extended"] = "extended"
        versions = {}
        for root in sources:
            for v, patch in overview.read(root / "patches.json").items():
                check(versions.setdefault(v, patch) == patch)
        for stage, field in levels.items():
            rows = joined.setdefault(stage, [])
            offset = len(rows) // 2
            for row in stages[field]:
                version = row["version"]
                label = row["case"], version
                if versions[version]:
                    revisions[label] = revisions.get(label, False) or row["accepted"]
                else:
                    check(not row["accepted"])
                    label = None
                rows.append(dict(row, pair=offset + row["pair"], label=label))
    check(all(len(x) == len(joined["initial"]) for x in joined.values()))
    verdicts = coverage(reviews, revisions)
    report = {"unique": len(revisions), "verdicts": reviews["verdicts"]}
    for stage, rows in joined.items():
        flagged = [r for r in rows if verdicts.get(r["label"]) == "defect"]
        worst = [
            dict(r, accepted=r["accepted"] and verdicts.get(r["label"]) != "defect")
            for r in rows
        ]
        # Some reviewers considered repeated-question schedules valid. Keep
        # every verdict, and also report sensitivity to this one issue only.
        except_balance = [
            dict(r, accepted=r["accepted"] and (
                r["case"] == "balance" or verdicts.get(r["label"]) != "defect"
            )) for r in rows
        ]
        report[stage] = {
            "except_balance_flags": analyze.contrasts(analyze.paired(except_balance)),
            "flags": {a: sum(r["arm"] == a for r in flagged) for a in analyze.ARM},
            "flags_with_pass": [
                [r["pair"], r["arm"], *r["label"]] for r in flagged if r["accepted"]
            ],
            "if_all_flags_stand": analyze.contrasts(analyze.paired(worst)),
        }
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path)
    p.add_argument("--private-layout", action="store_true")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    report = link(args.base, args.private_layout)
    print("Distinct reviewed revisions", report["unique"], report["verdicts"])
    for stage in ("initial", "final", "extended"):
        if stage not in report:
            continue
        print(stage, "flags", report[stage]["flags"], "also passed", len(report[stage]["flags_with_pass"]))
        analyze.show("if flags stand", report[stage]["if_all_flags_stand"])
    if args.out:
        args.out.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
