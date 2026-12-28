"""Check a later Unicode witness without modifying any acceptance or cost receipt."""

import argparse
import ast
from dataclasses import dataclass
import json
from pathlib import Path
from unittest.mock import patch

import challenge
import evidence
from evidence import check
import isolated
import overview
import prospective
import recovery
import spot_checks


CASE = "private_constant"


@dataclass(frozen=True)
class SingleTest:
    code: str

    def read_text(self):
        return self.code


def cases(folder):
    for label, count in spot_checks.TEST_COUNTS.items():
        code = (folder / "checks" / (label + ".py")).read_text()
        names = [
            f"{node.name}.{method.name}" for node in ast.parse(code).body
            if isinstance(node, ast.ClassDef) for method in node.body
            if isinstance(method, ast.FunctionDef) and method.name.startswith("test_")
        ]
        check(len(set(names)) == len(names) == count)
        for name in names:
            script = recovery.without_main(code) + "\nunittest.main(defaultTest=" + repr(name) + ")\n"
            yield label, name, SingleTest(script)


def individual(rows, final, folder, record):
    """Count isolated failures per submission. One version may fail multiple tests."""
    versions = rows + final
    items = {}
    probes = overview.read(folder / "challenges.json")["versions"]
    passed = {(r["case"], r["version"]): True for r in versions if r["case"] in probes}
    for label, name, test in cases(folder):
        one = record[name]
        with patch.dict(challenge.EXPECTED, {label: 1}):
            challenge.grade(versions, one, {label: test})
        flags = one["versions"][label]
        for version, verdict in flags.items():
            check(verdict["ran"] == 1)
            passed[label, version] &= verdict["ok"]
        data = {"case": label}
        for stage, group in (("initial", rows), ("final", final)):
            data[stage] = {
                arm: sum(not flags[r["version"]]["ok"] for r in group
                         if r["case"] == label and r["arm"] == arm)
                for arm in ("manual", "auto")
            }
        items[name] = data
    check(set(items) == set(record))
    for label, versions in probes.items():
        for version, verdict in versions.items():
            check(passed[label, version] == verdict["ok"])
    for r in final:
        if r["accepted"] and r["case"] in probes:
            check(passed[r["case"], r["version"]])
    return items


def inspect(rows, final, folder, result):
    versions = rows + final
    check(set(result) == {"single", "unicode"})
    files = challenge.assignment(versions, folder / "inspection")
    check(set(files) == {CASE})
    with patch.dict(challenge.EXPECTED, {CASE: 1}):
        stricter = challenge.grade(versions, result["unicode"], files)
    return stricter[:len(rows)], stricter[len(rows):]


def execute(rows, final, patches, folder, repo):
    versions = rows + final
    files = challenge.assignment(versions, folder / "inspection")
    task = isolated.Task(folder, repo, CASE)
    task.tests["extra.py"] = files[CASE].read_text()
    for changes, ok in (({}, True), (task.reference(), False)):
        tests = task.test(changes, "extra")
        check(sum(t["n"] for t in tests) == 1 and isolated.passed(tests) == ok)
    with patch.dict(challenge.EXPECTED, {CASE: 1}):
        unicode_result = challenge.evaluate(versions, patches, files, folder, repo)
    single = {}
    for label, name, test in cases(folder):
        with patch.dict(challenge.EXPECTED, {label: 1}):
            single[name] = challenge.evaluate(versions, patches, {label: test}, folder, repo)
    return {"unicode": unicode_result, "single": single}


def main():
    import prospective_report

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--policy", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--export", action="store_true")
    mode.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    root = args.folder
    rows = [json.loads(s) for s in (root / "observations.jsonl").read_text().splitlines()]
    reg = overview.read(root / "registration.json")
    check(reg["study"]["design"] == prospective.schedule())
    patches = overview.read(root / "patches.json")
    evidence.validate(rows, patches, reg)
    final, _, changes = prospective_report.followup(root, rows)
    for version, delta in changes.items():
        check(patches.setdefault(version, delta) == delta)
    path = root / "inspection.json"
    policy = prospective.frozen(args.policy)
    if args.export or args.replay:
        with prospective.host(policy):
            result = execute(rows, final, patches, root, args.repo)
        inspect(rows, final, root, result)
        individual(rows, final, root, result["single"])
        if args.export:
            path.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
        else:
            check(result == overview.read(path), "changed Unicode observation")
    initial, latest = inspect(rows, final, root, overview.read(path))
    counts = individual(rows, final, root, overview.read(path)["single"])
    print("Isolated case checks", len(counts))
    for stage in (initial, latest):
        print("Pass including later check on", CASE,
              *[sum(r["accepted"] for r in stage if r["case"] == CASE and r["arm"] == a)
                for a in ("manual", "auto")])


if __name__ == "__main__":
    main()
