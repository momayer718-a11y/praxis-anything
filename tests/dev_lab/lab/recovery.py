"""One restart from each failed final patch, with a public review example if available.

Each participant keeps the same model, tools and condition. Runs are never
replaced. A completed workflow includes all original work, a timed quality
check where applicable, and one additional isolated agent on a failed patch.
"""

import argparse
import ast
from contextlib import contextmanager
import copy
import json
import os
from pathlib import Path
import time

import analyze
import challenge
import evidence
from evidence import check
import isolated
from isolated import digest, obj_digest
import route_development
import route_reproducer
import study
import workbench

HERE = Path(__file__).resolve().parent
BASE_GUIDANCE = (
    "\nA previous attempt on this copy did not pass review. Its edits remain in place. "
    "Inspect and repair the current version, including compatibility with cases beyond the "
    "public tests. A public test may already pass. The normal tool and test budgets apply."
)
GUIDANCE = {
    "tested": "Run the public tests on the final edit.",
    "public": "The public tests did not pass on replay.",
    "hidden": "An undisclosed boundary test failed.",
    "extra": "An independent compatibility check failed.",
    "scope": "Undo unrelated source changes.",
    "hygiene": "Preserve public signatures, final newline and clean whitespace.",
}


# Independent extension after the one-repair comparison. These notes are
# keyed by issue, never by model or condition. They contain no solution code.
REVIEW = {
    "balance": (
        "Check that the requested questions themselves are covered in each order, "
        "even if a scheduler silently substitutes a different question consistently."
    ),
    "scope": (
        "Think of selectors on either side of a Chinese conjunction. Keep generic "
        "English references to source lines valid, even in an enumeration or right "
        "before Chinese output instructions. Check ASCII boundaries and JSON keys."
    ),
    "meter": (
        "Consider a failed legacy row whose proof is false and correct flag is absent, "
        "a missing clock, and row totals expressed as boolean values. Check mixed "
        "tracking within one row and across files in both orders. Distinguish integer "
        "turn counts from compatible row summaries with equal numeric values."
    ),
    "outline": (
        "Check identifier boundaries after each modifier. Comments and spaces can "
        "separate visibility from its restriction. Compare ordinary statics and "
        "the mutable variant. Do not infer the name from the type after a colon."
    ),
    "focus": (
        "Consider inline structures and array sizes that differ within the same file. "
        "Check the first index past the end as well as a valid final item."
    ),
    "layout": (
        "Consider a type name after JSON decoding, including a mix of literals and "
        "escapes. Verify that duplicate keys and unsupported types are still refused."
    ),
    "bom": (
        "Consider a noninitial mark and check both heading and code fence behavior. "
        "The input byte count and line numbers still refer to the original text."
    ),
    "parser": (
        "Consider invalid nested numbers and strings, as well as a valid request "
        "right on the encoded byte limit. Check the full outer request."
    ),
    "alpha": (
        "Check false fence terminators and a genuine terminator followed by a "
        "heading. Preserve the command's selection behavior and physical line counts."
    ),
    "beta": (
        "Review both session implementations. Check remaining credit, charged errors "
        "and the exhausted case separately. Verify that rejections have no side effects."
    ),
    "gamma": (
        "Check that a skipped anonymous item leaves room for a later named symbol. "
        "Consider language-specific behavior and names beginning with an underscore."
    ),
}


def key(row):
    return f"{row['pair']:03d}-{row['arm']}"


def without_main(code):
    last = ast.parse(code).body[-1]
    if isinstance(last, ast.If) and "__name__" in ast.unparse(last.test):
        return "\n".join(code.split("\n")[: last.lineno - 1])
    return code


def append_test(task, counts, mode, filename):
    if not filename.exists():
        return
    name = mode + task.suffix
    current = task.tests[name]
    new = filename.read_text()
    if task.rust:
        count = new.count("#[test]")
        value = current + "\n" + new + "\n"
    else:
        value = (
            without_main(current)
            + "\n\n"
            + without_main(new)
            + '\n\nif __name__ == "__main__":\n    unittest.main()\n'
        )
        count = sum(
            isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
            for n in ast.walk(ast.parse(new))
        )
        ast.parse(value)
    check(count > 0 and len(counts[mode]) == 1)
    counts[mode][0] += count
    task.tests[name] = value


def prepare(original, first, delta, original_counts, files, feedback, family):
    t = copy.copy(original)
    t.tests = original.tests.copy()
    t.previous = evidence.apply_diff(original, delta)
    check(first["version"] == obj_digest(t.previous))
    t.original_issue = original.issue
    t.family = family
    counts = copy.deepcopy(original_counts)
    append_test(t, counts, "public", feedback / (t.name + t.suffix))
    if t.name in files:
        append_test(t, counts, "extra", files[t.name])
    t.issue += BASE_GUIDANCE
    if t.previous:
        t.issue += " Changed files: " + ", ".join(sorted(t.previous)) + "."
    if first["accepted"]:
        t.issue += " A reviewer found a case omitted by the previous tests."
    else:
        t.issue += " " + " ".join(v for k, v in GUIDANCE.items() if not first["grade"][k])
    t.key = obj_digest([t.key, t.issue, t.tests, first["version"], family])
    return t, counts


class RecoveryBench(workbench.Bench):
    def __init__(self, task, arm):
        super().__init__(task, "manual")
        self.changes = task.previous.copy()
        current = {**self.source, **self.changes}
        if arm == "auto":
            if task.family == "primary":
                self.route = route_development.select(task.original_issue, current)
            else:
                self.route = route_reproducer.select(task.original_issue, self.public, current)
            self.inspected = {b["path"] for b in self.route["blocks"]}

    def prompt(self):
        return (
            super()
            .prompt()
            .replace("Failing public reproducer (read-only)", "Public tests (read-only)")
        )


@contextmanager
def recovering():
    ordinary = workbench.Bench
    workbench.Bench = RecoveryBench
    try:
        yield
    finally:
        workbench.Bench = ordinary


def unified_rows(reviewed, files, record):
    """Require the expanded test suites for every surviving initial patch."""
    expected = {key(r) for r in reviewed if r["accepted"] and r["case"] in files}
    check(set(record) == expected, "missing or unexpected confirmation")
    out = []
    for r in reviewed:
        item = record.get(key(r))
        if item is None:
            out.append(r)
            continue
        check(item["version"] == r["version"])
        checks = item["checks"]
        needs_public = r["case"] in ("balance", "scope", "meter", "outline")
        check(set(checks) == ({"public", "extra"} if needs_public else {"extra"}))
        for n, ok, us in checks.values():
            check(evidence.natural(n) and type(ok) is bool and evidence.natural(us) and us > 0)
            check(not ok or n > 0)
        out.append(dict(r, accepted=all(v[1] for v in checks.values())))
    return out


def confirm(
    reviewed, files, tasks, patches, feedback, counts, existing=None, replay=False, earlier=None
):
    """Run the same expanded public and extra checks as a repair would face."""
    record = {} if existing is None else existing
    for r in reviewed:
        if not r["accepted"] or r["case"] not in files:
            continue
        slot = key(r)
        t = copy.copy(tasks[r["case"]])
        t.tests = t.tests.copy()
        expected = copy.deepcopy(counts[t.name])
        public = feedback / (t.name + t.suffix)
        append_test(t, expected, "public", public)
        if earlier and t.name in earlier:
            append_test(t, expected, "extra", earlier[t.name])
        append_test(t, expected, "extra", files[t.name])
        modes = ("public", "extra") if public.exists() else ("extra",)
        stamp = obj_digest([t.key, t.tests, expected, modes])
        if existing is None or replay:
            changes = evidence.apply_diff(t, patches[r["version"]])
            check(obj_digest(changes) == r["version"])
            checks = {}
            for mode in modes:
                t0 = time.perf_counter_ns()
                trial = t.test(changes, mode)
                us = study.elapsed(t0)
                check(len(expected[mode]) == 1)
                passed = isolated.passed(trial) and [v["n"] for v in trial] == expected[mode]
                checks[mode] = [sum(v["n"] for v in trial), passed, us]
            if existing is None:
                record[slot] = dict(version=r["version"], suite=stamp, checks=checks)
            else:
                check(all(record[slot]["checks"][k][:2] == checks[k][:2] for k in modes))
        check(record[slot]["suite"] == stamp)
        for mode in modes:
            n, ok, _ = record[slot]["checks"][mode]
            check(not ok or [n] == expected[mode])
    return unified_rows(reviewed, files, record), record


def confirmation_us(item):
    return sum(s[2] for s in item.get("checks", {}).values())


def note_times(unified):
    return {
        slot: [confirmation_us(item), all(c[1] for c in item["checks"].values())]
        for slot, item in unified.items()
    }


def load(args):
    base, data = args.base, args.data
    reg = json.loads((base / "registration.json").read_text())
    rows = [json.loads(l) for l in (data / "observations.jsonl").read_text().splitlines()]
    patches = json.loads((data / "patches.json").read_text())
    evidence.validate(rows, patches, reg, partial=args.preview)
    files = challenge.assignment(rows, args.challenges)
    extra = json.loads((data / "challenges.json").read_text())
    strict = challenge.grade(rows, extra, files)
    tasks = {n: isolated.Task(args.root, args.repo, n) for n in reg["study"]["cases"]}
    check({n: t.key for n, t in tasks.items()} == reg["study"]["cases"])
    unified = {}
    parent = obj_digest([reg, rows, patches, extra])
    previous = getattr(args, "previous", None)
    actual_rows = {key(r): r for r in rows}
    additions = files
    if previous is not None:
        import overview

        stages, prior, _ = overview.load(base, data, previous, args.challenges, args.family)
        rows = strict = stages["workflow"]
        actual_rows.update({key(r): r for r in prior})
        previous_changes = overview.read(previous / "patches.json")
        parent = obj_digest([overview.read(previous / "registration.json"), prior, previous_changes])
        patches.update(previous_changes)
        additions = challenge.assignment(rows, args.challenges.parent / "compatibility")
    if not args.preview:
        path = args.output / "registration.json"
        existing = None
        if args.command == "register":
            check(not path.exists(), "repair plan already exists")
        else:
            existing = json.loads(path.read_text())["workflow"]["unified"]
        strict, unified = confirm(
            strict, additions, tasks, patches, args.feedback, reg["counts"], existing, args.replay,
            files if previous is not None else None,
        )
    jobs = []
    ready = {}
    for r, s in zip(rows, strict):
        if s["accepted"]:
            continue
        actual = actual_rows[key(r)]
        check(r["version"] == actual["version"])
        task, counts = prepare(
            tasks[r["case"]],
            actual,
            patches[r["version"]],
            reg["counts"][r["case"]],
            files,
            args.feedback,
            args.family,
        )
        if previous is not None:
            task.issue += "\nReview note for this issue: " + REVIEW[task.name]
            if task.name in additions:
                append_test(task, counts, "extra", additions[task.name])
            task.key = obj_digest([task.key, task.issue, task.tests])
        slot = key(r)
        row = {k: r[k] for k in ("pair", "case", "model", "block", "round")}
        row["arms"] = [r["arm"]]
        ready[slot] = (task, counts)
        jobs.append(
            dict(slot=slot, row=row, source_version=r["version"], task_hash=task.key, counts=counts)
        )
    fingerprint = study.plan(tasks, [])
    for name in ("recovery.py", "challenge.py", "route_reproducer.py"):
        fingerprint["runner"][name] = digest((HERE / name).read_bytes())
    manifest = dict(
        parent=parent,
        unified=unified,
        runner=fingerprint,
        jobs=jobs,
        family=args.family,
        rule="one fresh same-model attempt per failed version",
        review_note=previous is not None,
    )
    return rows, strict, patches, tasks, ready, files if previous is None else {}, manifest


def time_checks(rows, strict, patches, tasks, files, unified):
    readings = {}
    for r, s in zip(rows, strict):
        task = copy.copy(tasks[r["case"]])
        if task.name not in files:
            continue
        task.tests = task.tests.copy()
        task.tests["extra" + task.suffix] = files[task.name].read_text()
        changes = evidence.apply_diff(task, patches[r["version"]])
        t0 = time.perf_counter_ns()
        checks = task.test(changes, "extra")
        dt = study.elapsed(t0)
        challenge_ok = isolated.passed(checks) and sum(v["n"] for v in checks) == challenge.EXPECTED[task.name]
        details = unified.get(key(r), {})
        check(bool(details) == (r["accepted"] and challenge_ok))
        passed = challenge_ok and all(v[1] for v in details.get("checks", {}).values())
        check(s["accepted"] == (r["accepted"] and passed))
        readings[key(r)] = [dt + confirmation_us(details), passed]
    return readings


def execute_one(job, task, counts, bin_path, stamp):
    (arm,) = job["row"]["arms"]
    result = study.execute(task, job["row"], arm, counts, bin_path)
    result["plan"] = stamp
    result["prior"] = job["source_version"]
    return result


def validate_one(record, delta, task, job):
    expected = {
        "study": {"design": [job["row"]], "cases": {task.name: task.key}},
        "counts": {task.name: job["counts"]},
    }
    evidence.validate([record], {record["version"]: delta}, expected)
    evidence.verify_source([record], {record["version"]: delta}, {task.name: task})


def results(args, registration, ready, jobs, rows):
    path = args.output
    exporting = args.command == "export"
    known = {r["thread"] for r in rows}
    if not exporting:
        after = [json.loads(l) for l in (path / "observations.jsonl").read_text().splitlines()]
        deltas = json.loads((path / "patches.json").read_text())
        check(len(after) == len(jobs))
    else:
        after = []
        deltas = {}
    for i, job in enumerate(jobs):
        slot = job["slot"]
        task, counts = ready[slot]
        if exporting:
            raw = json.loads((path / "attempts" / (slot + ".json")).read_text())
            check(raw["prior"] == job["source_version"])
            public, delta = evidence.live_record(raw, task, registration, expected_counts=counts)
            after.append(public)
            check(deltas.setdefault(public["version"], delta) == delta)
        r = after[i]
        check(r["thread"] not in known)
        known.add(r["thread"])
        delta = deltas[r["version"]]
        validate_one(r, delta, task, job)
        if args.replay:
            evidence.replay(
                {(task.name, r["version"]): [r]}, deltas, {task.name: task}, {task.name: counts}
            )
    check(set(deltas) == {r["version"] for r in after})
    if exporting:
        opts = dict(ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)
        (path / "observations.jsonl").write_text(
            "".join(json.dumps(r, **opts) + "\n" for r in after)
        )
        (path / "patches.json").write_text(json.dumps(deltas, **opts) + "\n")
    return after


def totals(strict, after, readings):
    by_id = {key(r): r for r in after}
    check(len(after) == len(by_id))
    out = []
    for s in strict:
        slot = key(s)
        row = copy.deepcopy(s)
        row["total_us"] += readings.get(slot, [0])[0]
        if not s["accepted"]:
            retry = by_id.pop(slot)
            check(all(s[k] == retry[k] for k in ("arm", "case", "pair", "round", "model")))
            for name in ("usage", "calls", "tests"):
                row[name] += retry[name]
            for name in (
                "session_us",
                "total_us",
                "tests_us",
                "prepared_us",
                "interruptions",
                "total_tokens",
            ):
                row[name] += retry[name]
            # Keep the pair's initial source and assignment. Report the final patch
            # and its verification together, while adding the cost of both sessions.
            row.setdefault("initial_version", s["version"])
            row["final_thread"] = retry["thread"]
            row["final_task_hash"] = retry["task_hash"]
            for field in ("version", "verification", "accepted", "grade", "overflow"):
                row[field] = retry[field]
        out.append(row)
    check(not by_id)
    return out


def run(args):
    rows, strict, patches, tasks, ready, files, manifest = load(args)
    jobs = manifest["jobs"]
    print("follow-ups", len(jobs), "from", len(rows), "assignments", flush=True)
    if args.preview:
        check(args.command == "preview")
        for k, (task, counts) in ready.items():
            print(k, task.name, counts["public"], counts["extra"])
        return
    args.output.mkdir(parents=True, exist_ok=True)
    path = args.output / "registration.json"
    if args.command == "register":
        check(not path.exists())
        if manifest["review_note"]:
            readings = note_times(manifest["unified"])
        else:
            readings = time_checks(rows, strict, patches, tasks, files, manifest["unified"])
        record = {"workflow": manifest, "diagnostics": readings}
        study.save(path, record)
        print("REGISTERED", obj_digest(record))
        return
    reg = json.loads(path.read_text())
    check(reg["workflow"] == manifest)
    readings = reg["diagnostics"]
    if manifest["review_note"]:
        check(readings == note_times(manifest["unified"]))
    else:
        check(set(readings) == {key(r) for r in rows if r["case"] in files})
    for r, s in zip(rows, strict):
        us, ok = readings.get(key(r), [0, True])
        check(evidence.natural(us) and type(ok) is bool and s["accepted"] == (r["accepted"] and ok))
        if r["case"] in files:
            check(us > confirmation_us(manifest["unified"].get(key(r), {})))
    with recovering():
        if args.command == "run":
            check(args.live and 1 <= args.start <= args.stop <= len(jobs))
            program = Path(os.environ["CODEX_BIN"]).resolve(strict=True)
            folder = args.output / "attempts"
            folder.mkdir(mode=0o700, exist_ok=True)
            for n, job in enumerate(jobs, 1):
                if not args.start <= n <= args.stop:
                    continue
                slot = job["slot"]
                dest = folder / (slot + ".json")
                if dest.exists():
                    existing = json.loads(dest.read_text())
                    check(not existing["error"] and existing["plan"] == obj_digest(reg))
                    continue
                task, counts = ready[slot]
                r = execute_one(job, task, counts, program, obj_digest(reg))
                study.save(dest, r)
                print(
                    n,
                    slot,
                    task.name,
                    r["model"],
                    "pass" if r["accepted"] else "fail",
                    (r["meter"] or {}).get("totalTokens", "?"),
                    round(r["total_us"] / 1e6, 2),
                    r["error"] or "",
                    flush=True,
                )
                check(not r["error"], "incomplete session")
            return
        after = results(args, reg, ready, jobs, rows)
    cumulative = totals(strict, after, readings)
    report = analyze.report(cumulative)
    if args.summary:
        args.summary.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    analyze.show("original", analyze.contrasts(analyze.paired(strict)))
    analyze.show("with repair", report["overall"])


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("command", choices=("preview", "register", "run", "export", "verify"))
    for key in ("base", "data", "output", "root", "repo", "feedback", "challenges"):
        a.add_argument("--" + key, type=Path, required=True)
    a.add_argument("--family", choices=("primary", "transfer"), required=True)
    a.add_argument("--summary", type=Path)
    a.add_argument("--previous", type=Path, help="Optional previous repair for the review-note study")
    a.add_argument("--replay", action="store_true")
    a.add_argument("--start", type=int, default=1)
    a.add_argument("--stop", type=int, default=1)
    a.add_argument("--live", action="store_true")
    args = a.parse_args()
    args.preview = args.command == "preview"
    if not __debug__:
        raise RuntimeError("assertions required")
    run(args)


if __name__ == "__main__":
    main()
