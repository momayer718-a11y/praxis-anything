"""Prospective test of the frozen first-round policy on three new project defects."""

import argparse
import ast
from contextlib import contextmanager
import json
import os
from pathlib import Path
import random

import evidence
import first_read
import gate
import isolated
import route_development
import study
import workbench

CASES = ("claim", "private_constant", "reverse")
FILES = ("prospective.py", "first_read.py", "gate.py", "route_reproducer.py")
POLICY_HASH = "1c69ad16bc97370ca295b0346a9879c5b750d2c3b4ad44b42173c1e3bdbb2964"
GUARD = workbench.safety


def pattern_structure(text):
    """Compare syntax trees while ignoring only literal patterns in re.compile calls."""
    root = ast.parse(text)
    for call in ast.walk(root):
        if (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and call.func.attr == "compile"
            and isinstance(call.func.value, ast.Name)
            and call.func.value.id == "re"
            and call.args
            and isinstance(call.args[0], ast.Constant)
            and isinstance(call.args[0].value, str)
        ):
            call.args[0].value = ""
    return ast.dump(root)


def guard(path, old, new):
    # The earlier host rejects any changed line containing compile(, even re.compile(.
    # Allow an existing regular expression to change if all other syntax is identical.
    reason = GUARD(path, old, new)
    if reason == "new host or test interactions outside scope" and path.endswith(".py"):
        try:
            if pattern_structure(old) == pattern_structure(new):
                return None
        except (SyntaxError, ValueError, RecursionError):
            pass
    return reason


def frozen(path):
    raw = Path(path).read_bytes()
    evidence.check(isolated.digest(raw) == POLICY_HASH, "expected the original frozen policy")
    return json.loads(raw)


@contextmanager
def host(policy):
    original_select, original_guard = workbench.select, workbench.safety

    def select(issue, sources):
        return first_read.suggest({"issue": issue, "files": sources}, policy)

    workbench.select, workbench.safety = select, guard
    try:
        yield
    finally:
        workbench.select, workbench.safety = original_select, original_guard


def schedule():
    jobs = []
    for r, seed in enumerate((32452843, 49979687)):
        rng = random.Random(seed)
        for block in range(len(CASES)):
            order = list(range(len(study.MODELS)))
            rng.shuffle(order)
            for m in order:
                case = (block + m + r) % len(CASES)
                arms = study.ARMS if (case + m + r) % 2 == 0 else study.ARMS[::-1]
                jobs.append(
                    dict(
                        pair=len(jobs) + 1,
                        round=r + 1,
                        block=block + 1,
                        case=CASES[case],
                        model=study.MODELS[m],
                        arms=list(arms),
                    )
                )
    return jobs


def design(tasks):
    d = study.plan(tasks, schedule())
    d["runner"].update({p: isolated.digest((study.HERE / p).read_bytes()) for p in FILES})
    d["family"] = "prospective"
    d["calibration"] = POLICY_HASH
    d["features"] = {}
    for k, t in tasks.items():
        raw = route_development.select(t.issue, t.sources)
        routed = workbench.select(t.issue, t.sources)
        d["features"][k] = dict(
            feature=gate.feature(raw), assigned=routed["route"], blocks=len(routed["blocks"])
        )
    return d


def run(args):
    base = args.base.resolve()
    tasks = {k: isolated.Task(base, args.repo, k) for k in CASES}
    d = design(tasks)
    path = base / "registration.json"
    if args.command == "register":
        counts = {k: study.verify_reference(t) for k, t in tasks.items()}
        record = {"study": d, "counts": counts}
        study.save(path, record)
        print("REGISTERED", isolated.obj_digest(record), d["features"])
        return
    reg = json.loads(path.read_text())
    evidence.check(reg["study"] == d, "configuration changed")
    if args.command == "run":
        evidence.check(args.live and 1 <= args.start <= args.stop <= len(d["design"]))
        (base / "attempts").mkdir(exist_ok=True, mode=0o700)
        program = Path(os.environ["CODEX_BIN"]).resolve(strict=True)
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
        opts = dict(ensure_ascii=False, separators=(",", ":"), allow_nan=False, sort_keys=True)
        (base / "observations.jsonl").write_text(
            "".join(json.dumps(r, **opts) + "\n" for r in rows)
        )
        (base / "patches.json").write_text(json.dumps(patches, **opts) + "\n")
    print("sessions", len(rows), "unique patches", len(unique))
    print("accepted", sum(r["accepted"] for r in rows))


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("command", choices=("register", "run", "export", "verify"))
    a.add_argument("--repo", type=Path, required=True)
    a.add_argument("--base", type=Path, required=True)
    a.add_argument("--policy", type=Path, required=True)
    a.add_argument("--start", type=int, default=1)
    a.add_argument("--stop", type=int, default=1)
    a.add_argument("--live", action="store_true")
    a.add_argument("--partial", action="store_true")
    a.add_argument("--replay", action="store_true")
    args = a.parse_args()
    if not __debug__:
        raise RuntimeError("assertions required")
    with host(frozen(args.policy)):
        run(args)


if __name__ == "__main__":
    main()
