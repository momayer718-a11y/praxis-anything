"""Apply review findings to every frozen new-task version, without retries."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

import challenge
import evidence
from evidence import check
from isolated import Task, passed
import prospective


TEST_COUNTS = {"private_constant": 1, "reverse": 5}


def files_for(rows, folder):
    files = challenge.assignment(rows, folder / "checks")
    check(files.keys() == TEST_COUNTS.keys(), "incomplete review checks")
    return files


def grade(rows, folder, record):
    files = files_for(rows, folder)
    with patch.dict(challenge.EXPECTED, TEST_COUNTS):
        return challenge.grade(rows, record, files)


def evaluate(rows, patches, folder, repo):
    files = files_for(rows, folder)
    # A compatibility probe must pass on the parent. A separate negative
    # example checks the direction bug itself, which must fail on the parent.
    for name, path in files.items():
        base = Task(folder, repo, name)
        def control(code, count, old, fixed):
            base.tests["extra.py"] = code
            for changes, expected in (({}, old), (base.reference(), fixed)):
                tests = base.test(changes, "extra")
                check(sum(t["n"] for t in tests) == count)
                check(passed(tests) == expected, "incorrect comparison on " + name)

        text = path.read_text()
        if name == "reverse":
            positive, marker, negative = text.partition("class ReversePunctuation(")
            check(marker and negative)
            control(positive + '\nif __name__ == "__main__": unittest.main()\n',
                    TEST_COUNTS[name] - 1, True, False)
            control("import unittest, route_candidates\n" + marker + negative, 1, False, True)
        else:
            control(text, TEST_COUNTS[name], True, True)
    with patch.dict(challenge.EXPECTED, TEST_COUNTS):
        return challenge.evaluate(rows, patches, files, folder, repo)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--policy", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--replay", action="store_true")
    mode.add_argument("--export", action="store_true")
    args = parser.parse_args()
    root = args.folder
    rows = [json.loads(line) for line in (root / "observations.jsonl").read_text().splitlines()]
    patches = json.loads((root / "patches.json").read_text())
    registration = json.loads((root / "registration.json").read_text())
    check(registration["study"]["family"] == "prospective")
    check(registration["study"]["design"] == prospective.schedule())
    evidence.validate(rows, patches, registration)
    path = root / "challenges.json"
    policy = prospective.frozen(args.policy)
    if args.export or args.replay:
        with prospective.host(policy):
            result = evaluate(rows, patches, root, args.repo)
        if args.export:
            grade(rows, root, result)
            path.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
        else:
            check(result == json.loads(path.read_text()), "counterexample replay disagrees")
    record = json.loads(path.read_text())
    strict = grade(rows, root, record)
    for name in sorted(TEST_COUNTS):
        print(name, len(record["versions"][name]), "versions")
        for arm in ("manual", "auto"):
            print(arm, *(sum(r["accepted"] for r in items if r["case"] == name and r["arm"] == arm)
                          for items in (rows, strict)))


if __name__ == "__main__":
    main()
