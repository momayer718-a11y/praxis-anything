"""Symptom-only follow-up with a public reproducer. Uses the same model tools and gates."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import random

import evidence
import isolated
import route_reproducer
import study
import workbench

CASES = ("alpha", "beta", "gamma")
FILES = ("transfer.py", "route_reproducer.py")


def schedule():
    jobs = []
    for r, seed in enumerate((982451653, 15485863)):
        rng = random.Random(seed)
        for b in range(len(CASES)):
            order = list(range(len(study.MODELS)))
            rng.shuffle(order)
            for m in order:
                k = (m + b + r) % len(CASES)
                arms = study.ARMS if (m + k + r) % 2 == 0 else study.ARMS[::-1]
                jobs.append(
                    dict(
                        pair=len(jobs) + 1,
                        round=r + 1,
                        block=b + 1,
                        case=CASES[k],
                        model=study.MODELS[m],
                        arms=list(arms),
                    )
                )
    return jobs


class ReproducerBench(workbench.Bench):
    def __init__(self, task, arm):
        super().__init__(task, "manual")
        if arm == "auto":
            self.route = route_reproducer.select(task.issue, self.public, self.source)
            self.inspected = {b["path"] for b in self.route["blocks"]}


@contextmanager
def use_reproducer():
    original = workbench.Bench
    workbench.Bench = ReproducerBench
    try:
        yield
    finally:
        workbench.Bench = original


def design(tasks):
    d = study.plan(tasks, schedule())
    d["runner"].update({p: isolated.digest((study.HERE / p).read_bytes()) for p in FILES})
    d["family"] = "reproducer"
    return d


def run(args):
    base = args.base.resolve()
    tasks = {k: isolated.Task(base, args.repo, k) for k in CASES}
    d = design(tasks)
    registration = base / "registration.json"
    if args.command == "register":
        counts = {k: study.verify_reference(v) for k, v in tasks.items()}
        record = {"study": d, "counts": counts}
        study.save(registration, record)
        print("REGISTERED", isolated.obj_digest(record))
        return
    reg = json.loads(registration.read_text())
    evidence.check(reg["study"] == d, "changed configuration")
    if args.command == "run":
        if not args.live or not 1 <= args.start <= args.stop <= len(d["design"]):
            raise ValueError("specify a valid inclusive range and --live")
        program = Path(os.environ["CODEX_BIN"]).resolve(strict=True)
        (base / "attempts").mkdir(exist_ok=True, mode=0o700)
        study.dispatch(d, tasks, base, program, args.start, args.stop)
        return
    if args.command == "export":
        rows, patches = evidence.export(base, tasks, reg, args.partial)
    else:
        rows = [json.loads(s) for s in (base / "observations.jsonl").read_text().splitlines()]
        patches = json.loads((base / "patches.json").read_text())
        evidence.validate(rows, patches, reg, partial=args.partial)
    unique = evidence.verify_source(rows, patches, tasks)
    if args.replay:
        evidence.replay(unique, patches, tasks, reg["counts"])
    if args.command == "export":
        dest = args.out or base
        dest.mkdir(exist_ok=True, parents=True)
        options = dict(ensure_ascii=False, separators=(",", ":"), allow_nan=False, sort_keys=True)
        (dest / "observations.jsonl").write_text(
            "".join(json.dumps(r, **options) + "\n" for r in rows)
        )
        (dest / "patches.json").write_text(json.dumps(patches, **options) + "\n")
    print(
        "sessions",
        len(rows),
        "unique case patches",
        len(unique),
        "accepted",
        sum(r["accepted"] for r in rows),
    )


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("command", choices=("register", "run", "export", "verify"))
    a.add_argument("--repo", type=Path, required=True)
    a.add_argument("--base", type=Path, required=True)
    a.add_argument("--start", type=int, default=1)
    a.add_argument("--stop", type=int, default=1)
    a.add_argument("--live", action="store_true")
    a.add_argument("--partial", action="store_true")
    a.add_argument("--out", type=Path)
    a.add_argument("--replay", action="store_true")
    if not __debug__:
        raise RuntimeError("assertions required")
    with use_reproducer():
        run(a.parse_args())


if __name__ == "__main__":
    main()
