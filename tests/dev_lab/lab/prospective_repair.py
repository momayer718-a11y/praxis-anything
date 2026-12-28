"""One supplementary same-model attempt after the new-task compatibility checks."""

import argparse
from pathlib import Path
import json
from unittest.mock import patch

import challenge
from evidence import check
import isolated
import prospective
import recovery
import spot_checks
import workbench


NOTES = {
    "private_constant": (
        "Consider non-ASCII letters in longer identifiers. A suffix of a parameter "
        "name must not add a reference to an unrelated private constant."
    ),
    "reverse": (
        "Preserve forward lookups of hyphenated keys. Avoid treating a phrase that "
        "spans a marked field name, or text inside an output template, as an instruction."
    ),
}


class Repair(recovery.RecoveryBench):
    """Use the frozen policy on the original issue and the actual prior edit."""

    def __init__(self, task, arm):
        super().__init__(task, "manual")
        if arm == "auto":
            current = {**self.source, **self.changes}
            self.route = workbench.select(task.original_issue, current)
            self.inspected = {b["path"] for b in self.route["blocks"]}


def plan(args, loader):
    record = json.loads((args.base / "registration.json").read_text())
    check(record["study"]["design"] == prospective.schedule())
    check(record["study"]["calibration"] == prospective.POLICY_HASH)
    check(not args.feedback.exists(), "no new public tests in this follow-up")
    if args.command not in ("register", "preview"):
        meta = json.loads((args.output / "registration.json").read_text())
        check(isinstance(meta["workflow"]["unified"], dict))
    prepared = loader(args)
    rows, _, _, tasks, ready, files, design = prepared
    check(record["study"] == prospective.design(tasks))
    check(files == spot_checks.files_for(rows, args.base))
    design["calibration"] = prospective.POLICY_HASH
    design["guidance"] = NOTES
    for file in (*prospective.FILES, "spot_checks.py", "prospective_repair.py"):
        design["runner"]["runner"][file] = isolated.digest((recovery.HERE / file).read_bytes())
    for job in design["jobs"]:
        task, _ = ready[job["slot"]]
        if task.name in NOTES:
            task.issue += "\nReview note: " + NOTES[task.name]
            task.key = isolated.obj_digest([task.key, task.issue])
            job["task_hash"] = task.key
    return prepared


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("command", choices=("preview", "register", "run", "export", "verify"))
    p.add_argument("base", type=Path)
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--policy", type=Path, required=True)
    p.add_argument("--start", type=int, default=1)
    p.add_argument("--stop", type=int, default=1)
    p.add_argument("--summary", type=Path)
    p.add_argument("--live", action="store_true")
    p.add_argument("--replay", action="store_true")
    args = p.parse_args()
    check(__debug__, "assertions required")
    check((args.command == "run") == args.live, "only run --live can start a model")
    check(not args.replay or args.command == "verify")
    args.data = args.root = args.base
    args.output = args.base / "repair"
    args.challenges = args.base / "checks"
    args.feedback = args.base / "no_new_public_tests"
    args.family = "prospective"
    args.preview = args.command == "preview"
    policy = prospective.frozen(args.policy)
    loader = recovery.load
    # Reuse the registered repair host unchanged. Limit all four substitutions
    # to this serial command. No further attempt is available after this one.
    with (
        prospective.host(policy),
        patch.dict(challenge.EXPECTED, spot_checks.TEST_COUNTS),
        patch.object(recovery, "RecoveryBench", Repair),
        patch.object(recovery, "load", lambda options: plan(options, loader)),
    ):
        recovery.run(args)


if __name__ == "__main__":
    main()
