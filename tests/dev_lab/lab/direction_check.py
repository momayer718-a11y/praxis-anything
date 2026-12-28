"""Replay three review examples on the pointer task, separately from registration."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

import analyze
import boundary
import challenge
import evidence
from evidence import check
import isolated
import later_check
import overview
import prospective
import recovery
import study


CASE = "pointer"
FOLLOWUP = "cfa430d947d048715eb69bda7f3fded90aac323d"
# Expected behavior of the old source and the first registered reference.
CONTROLS = {
    "dash_before_aside": (False, True),
    "explicit_field": (True, False),
    "explicit_array": (True, False),
}


def tests(folder):
    code = recovery.without_main((folder / "inspection" / "pointer.py").read_text())
    for name in CONTROLS:
        test = "Direction.test_" + name
        yield name, later_check.SingleTest(code + "\nunittest.main(defaultTest=" + repr(test) + ")\n")


def replay(rows, patches, folder, repo):
    task = isolated.Task(folder, repo, CASE)
    historical = isolated.snapshot(repo, task.info["project_fix"])
    project = {p: historical[p] for p in task.targets}
    latest = isolated.snapshot(repo, FOLLOWUP)
    updated = {p: latest[p] for p in task.targets}
    # Check the later project change under the original contract before
    # replacing the extra suite with the three individual review cases.
    count = 0
    for mode in study.MODES:
        suite = task.test(updated, mode)
        check(isolated.passed(suite) and all(item["n"] > 0 for item in suite),
              "later pointer repair failed registered " + mode + " tests")
        count += sum(item["n"] for item in suite)
    check(count == 29, "unexpected pointer suite count")
    record = {}
    for name, test in tests(folder):
        before, after = CONTROLS[name]
        task.tests["extra.py"] = test.code
        for changes, expected in (({}, before), (task.reference(), after), (project, after), (updated, True)):
            results = task.test(changes, "extra")
            check(sum(item["n"] for item in results) == 1)
            check(isolated.passed(results) == expected, "unexpected reference result on " + name)
        with patch.dict(challenge.EXPECTED, {CASE: 1}):
            record[name] = challenge.evaluate(rows, patches, {CASE: test}, folder, repo)
    print("Later pointer fix passed", count, "registered tests and", len(record), "review probes")
    return record


def assess(rows, folder, record):
    check(record.keys() == CONTROLS.keys())
    revised = rows
    counts = {}
    for name, test in tests(folder):
        with patch.dict(challenge.EXPECTED, {CASE: 1}):
            revised = challenge.grade(revised, record[name], {CASE: test})
        failures = []
        results = record[name]["versions"][CASE]
        for r in rows:
            if r["case"] == CASE and not results[r["version"]]["ok"]:
                failures.append(r)
        counts[name] = {
            arm: {
                "failed": sum(r["arm"] == arm for r in failures),
                "among_passes": sum(r["arm"] == arm and r["accepted"] for r in failures),
            }
            for arm in analyze.ARM
        }
    return revised, counts


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("folder", type=Path)
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--policy", type=Path, required=True)
    which = p.add_mutually_exclusive_group()
    which.add_argument("--export", action="store_true")
    which.add_argument("--replay", action="store_true")
    a = p.parse_args()
    home = a.folder
    path = home / "inspection.json"
    rows = [json.loads(s) for s in (home / "observations.jsonl").read_text().splitlines()]
    patches = overview.read(home / "patches.json")
    reg = overview.read(home / "registration.json")
    check(reg["study"]["family"] == "boundary")
    check(reg["study"]["design"] == boundary.schedule())
    check(reg["study"]["calibration"] == prospective.POLICY_HASH)
    policy = prospective.frozen(a.policy)
    evidence.validate(rows, patches, reg)
    if a.export or a.replay:
        with prospective.host(policy):
            result = replay(rows, patches, home, a.repo)
        assess(rows, home, result)
        if a.export:
            path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
        else:
            check(result == overview.read(path), "changed review probe")
    revised, counts = assess(rows, home, overview.read(path))
    print("Pointer review probes", counts)
    analyze.show("after probes", analyze.contrasts(analyze.paired(revised)))


if __name__ == "__main__":
    main()
