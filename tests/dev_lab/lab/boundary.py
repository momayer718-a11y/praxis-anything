"""New paired trial with two specific defects and fixed acceptance tests."""

import argparse
from pathlib import Path
import random
from unittest.mock import patch

import evidence
import isolated
import prospective
import study


CASES = ("pointer", "identifier")
SEEDS = (67867967, 86028121)


def schedule():
    assignments = []
    for index, seed in enumerate(SEEDS):
        rng = random.Random(seed)
        # Each block has every model exactly once. Each arm opens equally often
        # across both blocks. An issue/model pair gets the opposite order next time.
        phase = [i % 2 for i in range(len(study.MODELS))]
        rng.shuffle(phase)
        for block in range(2):
            models = list(range(len(study.MODELS)))
            rng.shuffle(models)
            for model in models:
                which = (phase[model] + block) % 2
                reverse = (model + which + index) % 2
                assignments.append(dict(
                    pair=len(assignments) + 1,
                    case=CASES[which],
                    round=index + 1,
                    block=block + 1,
                    model=study.MODELS[model],
                    arms=list(study.ARMS[::-1] if reverse else study.ARMS),
                ))
    return assignments


def check_project(folder, repo):
    """Check both the host-compatible reference and the shipped implementations."""
    for case in CASES:
        task = isolated.Task(folder, repo, case)
        for path, text in task.reference().items():
            evidence.check(prospective.guard(path, task.tree[path], text) is None)
        fixed = task.info.get("project_fix", task.info.get("fixed"))
        evidence.check(isolated.git(repo, "rev-parse", fixed + "^").decode().strip() == task.rev)
        version = isolated.snapshot(repo, fixed)
        changes = {p: version[p] for p in task.targets}
        for mode in study.MODES:
            tests = task.test(changes, mode)
            evidence.check(isolated.passed(tests) and all(t["n"] > 0 for t in tests))


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("command", choices=("register", "run", "export", "verify"))
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--policy", type=Path, required=True)
    p.add_argument("--start", type=int, default=1)
    p.add_argument("--stop", type=int, default=1)
    p.add_argument("--live", action="store_true")
    p.add_argument("--partial", action="store_true")
    p.add_argument("--replay", action="store_true")
    args = p.parse_args()
    evidence.check(__debug__, "assertions required")
    evidence.check((args.command == "run") == args.live, "only run --live can start a model")
    evidence.check(not args.replay or args.command == "verify")
    policy = prospective.frozen(args.policy)
    original = prospective.design

    def design(tasks):
        plan = original(tasks)
        plan["family"] = "boundary"
        plan["runner"]["boundary.py"] = isolated.digest(Path(__file__).read_bytes())
        return plan

    # Use the exact same transport, tools, safety guard, budgets and scoring as
    # the preceding trial. Only the case set, order and plan identifier differ.
    with (
        prospective.host(policy),
        patch.object(prospective, "CASES", CASES),
        patch.object(prospective, "schedule", schedule),
        patch.object(prospective, "design", design),
    ):
        if args.command == "register" or args.replay:
            check_project(args.base, args.repo)
        prospective.run(args)


if __name__ == "__main__":
    main()
