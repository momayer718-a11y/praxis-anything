"""Post-study counterexamples. Score the original final versions, without model retries."""

import argparse
import json
from pathlib import Path

import analyze
import evidence
from isolated import Task, digest, passed

# The outline module has eight built-in tests in this revision.
EXPECTED = {"alpha": 2, "balance": 1, "meter": 3, "outline": 9, "scope": 2}


def assignment(rows, folder):
    by_case = {}
    for name in sorted({r["case"] for r in rows}):
        files = [p for p in (folder / (name + ext) for ext in (".py", ".rs")) if p.exists()]
        if files:
            (path,) = files
            by_case[name] = path
    return by_case


def evaluate(rows, patches, files, root, repo, cache=None):
    result = {"checks": {}, "versions": {}}
    for case, file in files.items():
        task = Task(root, repo, case)
        code = file.read_text()
        task.tests["extra" + task.suffix] = code
        fingerprint = digest(code)
        result["checks"][case] = fingerprint
        for r in rows:
            if r["case"] != case or r["version"] in result["versions"].get(case, {}):
                continue
            v = r["version"]
            changes = evidence.apply_diff(task, patches[v])
            evidence.check(task.key == r["task_hash"])
            stats = None
            if cache and cache["checks"].get(case) == fingerprint:
                stats = cache["versions"][case].get(v)
            if stats is None:
                tests = task.test(changes, "extra")
                ran = sum(t["n"] for t in tests)
                stats = {"ok": passed(tests) and ran == EXPECTED[case], "ran": ran}
            result["versions"].setdefault(case, {})[v] = stats
    return result


def grade(rows, record, files):
    evidence.check(record["checks"] == {k: digest(f.read_text()) for k, f in files.items()})
    evidence.check(set(record["checks"]) == set(record["versions"]))
    for key, items in record["versions"].items():
        evidence.check(set(items) == {r["version"] for r in rows if r["case"] == key})
        for item in items.values():
            evidence.check(type(item["ok"]) is bool and evidence.natural(item["ran"]))
            evidence.check(not item["ok"] or item["ran"] == EXPECTED[key])
    out = []
    for r in rows:
        ok = r["accepted"]
        if r["case"] in files:
            ok = ok and record["versions"][r["case"]][r["version"]]["ok"]
        out.append(dict(r, accepted=ok))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--root", type=Path, required=True, help="Case directories")
    p.add_argument("--files", type=Path, required=True, help="Additional post-hoc tests")
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--registration", type=Path)
    p.add_argument("--partial", action="store_true")
    p.add_argument("--export", action="store_true")
    p.add_argument("--replay", action="store_true")
    p.add_argument("--summary", type=Path)
    args = p.parse_args()
    registration = json.loads((args.registration or args.data / "registration.json").read_text())
    rows = [json.loads(l) for l in (args.data / "observations.jsonl").read_text().splitlines()]
    patches = json.loads((args.data / "patches.json").read_text())
    evidence.validate(rows, patches, registration, partial=args.partial)
    files = assignment(rows, args.files)
    path = args.data / "challenges.json"
    if args.export:
        cache = json.loads(path.read_text()) if args.partial and path.exists() else None
        results = evaluate(rows, patches, files, args.root, args.repo, cache)
        path.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
    else:
        results = json.loads(path.read_text())
    if args.replay:
        evidence.check(results == evaluate(rows, patches, files, args.root, args.repo))
    strict = grade(rows, results, files)
    summary = analyze.report(strict, complete=not args.partial)
    if args.summary:
        args.summary.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    analyze.show("registered", analyze.contrasts(analyze.paired(rows[: 2 * summary["overall"]["pairs"]])))
    analyze.show("additional", summary["overall"])
    for case in sorted(files):
        if case in summary["case"]:
            analyze.show(case, summary["case"][case])


if __name__ == "__main__":
    main()
