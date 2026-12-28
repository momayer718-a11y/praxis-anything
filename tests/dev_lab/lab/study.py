"""Matched real model development sessions. Use only on a dedicated local checkout."""

import argparse
import ast
import datetime as dt
import difflib
import json
import os
import random
import time
from pathlib import Path

import astra_session as rpc
import isolated
import workbench
from isolated import digest, obj_digest, passed, Task

MODELS = (
    "gpt-6.3-astra",
    "gpt-6.2-astra",
    "gpt-6.2-sol",
    "gpt-6.1-terra",
    "gpt-6.1-sol",
    "gpt-6-astra",
    "gpt-6-sol",
    "gpt-6-luna",
    "gpt-5.6-luna",
)
CASES = ("focus", "parser", "bom", "scope", "balance", "layout", "meter", "outline")
MODES = ("public", "hidden", "extra", "regression")
HERE = Path(__file__).resolve().parent
PINNED = ("isolated.py", "workbench.py", "route_development.py", "study.py")
ARMS = ("manual", "auto")


def schedule():
    """Every model sees each issue once per round. Reverse order within pairs."""
    plan = []
    for r, seed in enumerate((104729, 1299709)):
        rng = random.Random(seed)
        offsets = list(range(len(CASES)))
        rng.shuffle(offsets)
        for block, shift in enumerate(offsets):
            order = list(range(len(MODELS)))
            rng.shuffle(order)
            for m in order:
                k = (m + shift) % len(CASES)
                arms = ARMS if (k + m // 2 + r) % 2 == 0 else ARMS[::-1]
                plan.append(
                    dict(
                        pair=len(plan) + 1,
                        round=r + 1,
                        block=block + 1,
                        case=CASES[k],
                        model=MODELS[m],
                        arms=list(arms),
                    )
                )
    return plan


def plan(tasks, design=None):
    return dict(
        version=1,
        effort="low",
        policy=obj_digest([workbench.BASE, workbench.POLICY, workbench.TOOLS]),
        runner={f: digest((HERE / f).read_bytes()) for f in PINNED},
        client=digest(Path(rpc.__file__).read_bytes()),
        cases={k: t.key for k, t in tasks.items()},
        design=schedule() if design is None else design,
        acceptance=[
            "complete validated turn",
            "changed target source only",
            "verified edited version",
            "public replay",
            "hidden",
            "extra",
            "regression",
            "source hygiene",
        ],
    )


def save(path, record):
    with path.open("x", encoding="utf-8") as out:
        json.dump(
            record, out, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        )
        out.write("\n")
        out.flush()
        os.fsync(out.fileno())


def elapsed(t0):
    return (time.perf_counter_ns() - t0) // 1000


def api_signatures(source):
    return {
        node.name: ast.dump(node.args)
        for node in ast.parse(source).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def grade(task, changes, tests, expected):
    result = {}
    version = obj_digest(changes)
    result["tested"] = bool(
        changes and tests and tests[-1]["version"] == version and passed(tests[-1]["results"])
    )
    result["scope"] = bool(changes and set(changes) <= set(task.targets))
    result["hygiene"] = True
    result["added"] = result["removed"] = 0
    for path, text in changes.items():
        old = task.tree[path]
        diff = workbench.changes_in(old, text)
        additions = [l[1:] for l in diff if l.startswith("+")]
        result["added"] += len(additions)
        result["removed"] += len(diff) - len(additions)
        if not diff or any(line.rstrip() != line for line in additions) or not text.endswith("\n"):
            result["hygiene"] = False
        if path.endswith(".py"):
            try:
                if not api_signatures(old).items() <= api_signatures(text).items():
                    result["hygiene"] = False
            except (SyntaxError, ValueError, RecursionError):
                result["hygiene"] = False
    detail = {}
    for mode in MODES:
        detail[mode] = task.test(changes, mode)
        result[mode] = bool(
            passed(detail[mode]) and [d["n"] for d in detail[mode]] == expected[mode]
        )
    return result, detail


def execute(task, row, arm, expected, program, timeout=240):
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    t0 = time.perf_counter_ns()
    bench = workbench.Bench(task, arm)
    prompt = bench.prompt()
    prep = elapsed(t0)
    completion = None
    error = None
    session = None
    child = None
    original = rpc.BASE, rpc.POLICY
    rpc.BASE, rpc.POLICY = workbench.BASE, workbench.POLICY
    stamp = None
    try:
        with rpc.process(program) as child, rpc.deadline(timeout):
            session = rpc.Session(child, bench)
            session.initialize()
            session.start(workbench.TOOLS, row["model"], "low")
            stamp = digest(session.thread_id)
            session.complete(prompt)
            completion = rpc.validate(session.trace)
        if child.returncode:
            raise RuntimeError("process exit")
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, TimeoutError) as exc:
        error = type(exc).__name__ + ": " + str(exc)[:200]
    finally:
        rpc.BASE, rpc.POLICY = original
    session_us = elapsed(t0)
    trace = session.trace if session else {}
    summary, detail = grade(task, bench.changes, bench.tests, expected)
    total_us = elapsed(t0)
    gates = ("tested", "scope", "hygiene", *MODES)
    accepted = bool(
        completion and error is None and not bench.overflow and all(summary[k] for k in gates)
    )
    patches = {
        p: "".join(
            difflib.unified_diff(
                task.tree[p].splitlines(True), t.splitlines(True), "a/" + p, "b/" + p
            )
        )
        for p, t in bench.changes.items()
    }
    return dict(
        **row,
        arm=arm,
        started=started,
        source=task.rev,
        task_hash=task.key,
        route=bench.route["route"],
        prepared_us=prep,
        session_us=session_us,
        total_us=total_us,
        prompt=digest(prompt),
        thread=stamp,
        trace=trace,
        meter=completion,
        error=error,
        overflow=bench.overflow,
        log=bench.log,
        changes=bench.changes,
        patches=patches,
        tests=bench.tests,
        grade=summary,
        verification=detail,
        accepted=accepted,
    )


def verify_reference(task):
    record = isolated.verify(task.case_folder.parent, task.repo, task.name)
    ref = task.reference()
    expected = {k: [v["n"] for v in vals] for k, vals in record["reference"].items()}
    assert len(expected) == len(MODES)
    for p, t in ref.items():
        if not task.info.get("fixed"):
            reason = workbench.safety(p, task.tree[p], t)
            if reason:
                raise RuntimeError(f"{p} {reason}")
    return expected


def dispatch(design, tasks, base, program, start, stop):
    registry = json.loads((base / "registration.json").read_text())
    if registry["study"] != design:
        raise ValueError("configuration changed")
    for row in design["design"]:
        n = row["pair"]
        if not start <= n <= stop:
            continue
        task = tasks[row["case"]]
        for arm in row["arms"]:
            path = base / "attempts" / f"{n:03}-{arm}.json"
            if path.exists():
                old = json.loads(path.read_text())
                if old["error"] or old["arm"] != arm or any(old[k] != v for k, v in row.items()):
                    raise RuntimeError("review prior attempt before resuming")
                continue
            result = execute(task, row, arm, registry["counts"][task.name], program)
            result["plan"] = obj_digest(registry)
            save(path, result)
            print(
                n,
                row["model"],
                row["case"],
                arm,
                "pass" if result["accepted"] else "fail",
                (result["meter"] or {}).get("totalTokens", "?"),
                round(result["total_us"] / 1e6, 2),
                [a["name"] for a in result["log"]],
                result["error"] or "",
                flush=True,
            )
            if result["error"]:
                raise RuntimeError("attempt interrupted, see private record")


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("command", choices=("register", "run", "design"))
    a.add_argument("--repo", type=Path, required=True)
    a.add_argument("--base", type=Path, required=True)
    a.add_argument("--start", type=int, default=1)
    a.add_argument("--stop", type=int, default=1)
    a.add_argument(
        "--live", action="store_true", help="Authorize real GPT requests using existing allowance"
    )
    args = a.parse_args()
    if not __debug__:
        raise RuntimeError("assertions required")
    base = args.base.resolve()
    tasks = {case: Task(base / "plan", args.repo, case) for case in CASES}
    design = plan(tasks)
    if args.command == "design":
        print(json.dumps(design))
        return
    if args.command == "register":
        counts = {case: verify_reference(t) for case, t in tasks.items()}
        record = {"study": design, "counts": counts}
        save(base / "registration.json", record)
        print("REGISTERED", obj_digest(record))
        return
    if not args.live or not 1 <= args.start <= args.stop <= len(design["design"]):
        raise ValueError("specify a valid inclusive range and --live")
    program = Path(os.environ["CODEX_BIN"]).resolve(strict=True)
    (base / "attempts").mkdir(exist_ok=True, mode=0o700)
    dispatch(design, tasks, base, program, args.start, args.stop)


if __name__ == "__main__":
    main()
