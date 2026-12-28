"""Serial fallback replays from measured trials. No additional agents or model requests."""

import argparse
import json
from pathlib import Path

import analyze
import gate
from isolated import Task
import route_development
from evidence import check
import overview
from recovery import key


def chain(first, backup):
    """The backup starts again on the original. Charge both when the first failed."""
    check(all(first[k] == backup[k] for k in ("case", "model", "task_hash")))
    check(first["thread"] != backup["thread"] and backup["arm"] == "manual")
    if first["accepted"]:
        return first
    out = first.copy()
    for k in ("usage", "calls", "tests", "total_tokens", "total_us", "prepared_us",
              "session_us", "tests_us", "interruptions"):
        out[k] = first[k] + backup[k]
    return dict(out, accepted=backup["accepted"], grade=backup["grade"], version=backup["version"],
                verification=backup["verification"])


def replay(initial, repaired):
    """Compare restart on a clean copy with either a fixed cap or a full fallback."""
    check(len(initial) == len(repaired) and len(initial) % 2 == 0)
    control = {
        (r["model"], r["case"], r["round"]): r
        for r in initial if r["arm"] == "manual"
    }
    check(2 * len(control) == len(initial))
    even = []
    extended = []
    for row, final in zip(initial, repaired):
        check(all(row[k] == final[k] for k in ("arm", "model", "case", "round", "pair", "thread")))
        # Both conditions can restart once, using the other round's control.
        # The two orders reuse observations. They are not additional replications.
        backup = control[row["model"], row["case"], 3 - row["round"]]
        even.append(chain(row, backup))
    for p in analyze.paired(repaired):
        # The second estimate allows the routed workflow to invoke the whole
        # baseline workflow on failure. Its observed no-loss property is mechanical.
        offered = chain(p["auto"], p["manual"])
        extended.extend([p["manual"], offered] if p["first"] == "manual" else [offered, p["manual"]])
    result = {}
    for name, rows, origin in (("equal_cap", even, initial), ("extended", extended, repaired)):
        pairs = analyze.paired(rows)
        result[name] = {
            "comparison": analyze.contrasts(pairs),
            "per_round": analyze.grouped(pairs, "round"),
            "restarts": {
                a: sum(
                    not r["accepted"] and (a == "auto" or name == "equal_cap")
                    for r in origin if r["arm"] == a
                ) for a in analyze.ARM
            },
        }
    check(not result["extended"]["comparison"]["loss"])
    return result


def calibrated(base, data, repo):
    """Reprice the unchanged selector using measured checks and repairs in round two."""
    reg = overview.read(base / "registration.json")
    labels = {}
    for name, pin in reg["study"]["cases"].items():
        task = Task(base / "plan", repo, name)
        check(task.key == pin)
        labels[name] = gate.feature(route_development.select(task.issue, task.sources))
    stages, _, _ = overview.load(
        base, data, base / "recovery", base / "challenges", "primary", base / "notes"
    )
    timed = overview.read(base / "recovery/registration.json")["diagnostics"]
    policy = overview.read(data / "first-round-policy.json")

    def first(rows):
        return [r for r in rows if r["round"] == 1]

    check(policy == gate.choose(first(stages["registered"]), first(stages["reviewed"]), labels))
    out = {}
    for stage in ("confirmed", "workflow", "extended"):
        rows = []
        for initial, r in zip(stages["registered"], stages[stage]):
            if r["round"] != 2:
                continue
            # When skipping a prefetch, charge the initial preparation once.
            # All preparation time remains in the measured session totals.
            cost = r["total_us"]
            if stage == "confirmed":
                cost += timed.get(key(r), [0])[0]
            rows.append(dict(r, total_us=cost, prepared_us=initial["prepared_us"]))
        out[stage] = gate.estimate(rows, labels, policy)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path)
    p.add_argument("--private-layout", action="store_true")
    p.add_argument("--out", type=Path)
    p.add_argument("--repo", type=Path, help="Also price the calibrated rule from the pinned source")
    args = p.parse_args()
    base = args.base
    initial, repaired = [], []
    for tag, folder, data, retry in (
        ("primary", base, "out", "recovery"),
        ("transfer", base / "transfer", "out2", "recovery2"),
    ):
        path = base / data if args.private_layout else folder
        stages, _, timed = overview.load(folder, path, base / retry, base / "challenges", tag)
        offset = len(initial) // 2
        for r, w in zip(stages["confirmed"], stages["workflow"]):
            pair = r["pair"] + offset
            total = r["total_us"] + timed.get(key(r), [0])[0]
            initial.append(dict(r, pair=pair, total_us=total))
            repaired.append(dict(w, pair=pair))
    result = replay(initial, repaired)
    for name, data in result.items():
        analyze.show(name, data["comparison"])
        print("restarts", data["restarts"])
    if args.repo is not None:
        data = base / "out" if args.private_layout else base
        result["calibrated"] = calibrated(base, data, args.repo)
        for name, costs in result["calibrated"].items():
            analyze.show("gate " + name, costs["all"])
    if args.out:
        args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
