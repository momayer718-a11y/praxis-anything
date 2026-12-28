"""Offline policy replay. Fit only on first-order named tasks and test on reversed orders."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

import analyze
import challenge
import evidence
from isolated import Task, obj_digest
import route_development

BUCKETS = ("short_python", "long_python", "rust", "linked", "discover")


def feature(selection):
    if selection["route"] == "linked":
        return "linked"
    if not selection["blocks"]:
        return "discover"
    if selection["blocks"][0]["path"].endswith(".rs"):
        return "rust"
    size = sum(len(e["text"].encode("utf-8")) for e in selection["blocks"])
    return "short_python" if size <= 1024 else "long_python"


def choose(first, strict, labels):
    """Zero new failures at both checks. Require savings on both metrics and on matched successes."""
    evidence.check(len(first) == len(strict) > 0)
    by_group = defaultdict(list)
    for raw, review in zip(analyze.paired(first), analyze.paired(strict)):
        evidence.check(raw["pair"] == review["pair"] and raw["round"] == review["round"] == 1)
        by_group[labels[raw["case"]]].append((raw, review))
    actions = dict.fromkeys(BUCKETS, "discover")
    for label, rows in by_group.items():
        if label == "discover" or len({raw["case"] for raw, _ in rows}) < 2:
            continue
        ordinary = analyze.contrasts([raw for raw, _ in rows])
        guarded = analyze.contrasts([review for _, review in rows])
        if ordinary["loss"] or guarded["loss"] or not guarded["both"]:
            continue
        if all(
            guarded[metric][k] > 0
            for metric in ("saved_pct", "both_pass_saved_pct")
            for k in ("tokens", "us")
        ):
            actions[label] = "prefetch"
    return {"by_feature": actions, "fit_digest": obj_digest([first, strict, labels])}


def estimate(rows, labels, policy):
    """A fallback uses the actual manual row plus a conservative charge for selection."""
    pairs = analyze.paired(rows)
    active = []
    selected = []
    for p in pairs:
        evidence.check(p["round"] == 2)
        if policy["by_feature"][labels[p["case"]]] == "prefetch":
            selected.append(p)
            active.append(p)
        else:
            extra = p["auto"]["prepared_us"]
            charged = p["mc"].copy()
            for k in ("us", "session_us", "prepared_us"):
                charged[k] += extra
            selected.append(dict(p, auto=p["manual"], ac=charged))
    return {
        "all": analyze.contrasts(selected),
        "used": analyze.contrasts(active),
        "reweighting": analyze.bootstrap(selected),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("fit", "verify"))
    for arg in ("base", "data", "repo"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args()
    fitting = args.action == "fit"
    reg = json.loads((args.base / "registration.json").read_text())
    data = [json.loads(s) for s in (args.data / "observations.jsonl").read_text().splitlines()]
    deltas = json.loads((args.data / "patches.json").read_text())
    evidence.validate(data, deltas, reg, partial=fitting)
    classes = {}
    for name, pin in reg["study"]["cases"].items():
        task = Task(args.base / "plan", args.repo, name)
        evidence.check(task.key == pin)
        classes[name] = feature(route_development.select(task.issue, task.sources))
    extra = json.loads((args.data / "challenges.json").read_text())
    files = challenge.assignment(data, args.base / "challenges")
    strict = challenge.grade(data, extra, files)
    train_rows = [r for r in data if r["round"] == 1]
    train_checked = [r for r in strict if r["round"] == 1]
    expected = sum(len(x["arms"]) for x in reg["study"]["design"] if x["round"] == 1)
    evidence.check(len(train_rows) == expected, "finish the first round first")
    policy = choose(train_rows, train_checked, classes)
    path = args.data / "first-round-policy.json"
    if fitting:
        evidence.check(len(data) == expected, "fit before the second round")
        with path.open("x") as fp:
            json.dump(policy, fp, sort_keys=True, indent=2)
            fp.write("\n")
        print(classes, policy["by_feature"])
        return
    evidence.check(json.loads(path.read_text()) == policy, "calibration changed")
    result = {}
    for name, rows in (("registered", data), ("checked", strict)):
        result[name] = estimate([r for r in rows if r["round"] == 2], classes, policy)
        analyze.show(name, result[name]["all"])
        print("prefetch pairs", result[name]["used"]["pairs"])
    if args.summary:
        args.summary.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
