"""Export objective measures. Public data contain no chat text, tool bodies or account data."""

import argparse
import difflib
import json
from pathlib import Path
import re
from types import SimpleNamespace

import astra_session as rpc
import isolated
import study
import workbench

COUNTERS = (
    "inputTokens",
    "cachedInputTokens",
    "outputTokens",
    "reasoningOutputTokens",
    "cacheWriteInputTokens",
)
FLAGS = ("tested", "scope", "hygiene", *study.MODES)
HEX = re.compile("[a-f0-9]{64}")
ACTIONS = {"read", "search", "edit", "test"}
COLUMNS = (
    "pair",
    "round",
    "block",
    "model",
    "case",
    "arm",
    "route",
    "source",
    "task_hash",
    "prompt",
    "thread",
    "prepared_us",
    "session_us",
    "total_us",
    "accepted",
    "overflow",
    "grade",
)


def check(ok, message="inconsistent evidence"):
    if not ok:
        raise ValueError(message)


def compact_diff(base, changes):
    result = {}
    for path, changed in sorted(changes.items()):
        old = base[path].splitlines(True)
        new = changed.splitlines(True)
        steps = []
        for tag, a, b, c, d in difflib.SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes():
            if tag != "equal":
                steps.append([a, b, "".join(new[c:d])])
        result[path] = steps
    return result


def apply_diff(task, delta):
    check(type(delta) is dict and set(delta) <= set(task.sources) and len(delta) <= 2)
    result = {}
    for path, steps in delta.items():
        lines = task.sources[path].splitlines(True)
        pos = 0
        output = []
        for start, stop, text in steps:
            check(type(start) is type(stop) is int and pos <= start <= stop <= len(lines))
            check(type(text) is str and len(text.encode()) <= 128 * 1024)
            output += lines[pos:start] + [text]
            pos = stop
        result[path] = "".join(output + lines[pos:])
        check(result[path] != task.sources[path])
        check(not workbench.safety(path, task.sources[path], result[path]))
    return result


def invocation(action):
    """Recover just the first rejected keyword. The JSON log sorted its keys."""
    args = action["args"]
    if action["ok"] is False and isinstance(args, dict):
        method = re.escape(action["name"])
        match = re.fullmatch(
            rf"Bench\.{method}\(\) got an unexpected keyword argument '([A-Za-z_][A-Za-z0-9_]*)'",
            action["answer"],
        )
        if match:
            key = match[1]
            check(key in args, "missing rejected argument")
            return {key: args[key], **args}
    return args


def metered(raw):
    """Read receipts and keep interrupted failures separate from completed turns.

    The original live client stops on any discrepancy. During export, a verbatim
    repeat of the immediately preceding event is recoverable only when skipping
    that event restores every cumulative counter. Preserve any failed outcome.
    """
    trace = raw["trace"]
    if raw["error"] is None:
        check(raw["meter"] == rpc.validate(trace))
        return trace, raw["meter"], []
    stopped = raw["error"] == "ValueError: incomplete session"
    check(stopped or raw["error"] == "ValueError: inconsistent cumulative usage")
    check(raw["meter"] is None and raw["accepted"] is False)
    check(raw["overflow"] or not all(raw["grade"][k] for k in FLAGS),
          "cannot infer acceptance from a failed transport check")
    distinct, repeats = [], []
    for position, event in enumerate(trace["usage"], 1):
        if distinct and isolated.obj_digest(event) == isolated.obj_digest(distinct[-1]):
            repeats.append(dict(
                position=position,
                last=[event["last"].get(k, 0) for k in COUNTERS],
                total=[event["total"].get(k, 0) for k in COUNTERS],
            ))
        else:
            distinct.append(event)
    check(repeats, "unexplained cumulative usage")
    collapsed = dict(trace, usage=distinct)
    if stopped:
        # A failed turn has no final message. Keep the last reconciled usage
        # as observed cost, never as confirmation of a completed response.
        check(trace["status"] == "failed" and trace["messages"] == [])
        check(natural(trace["interruptions"]) and trace["interruptions"] > 0)
        check(trace["model"] == raw["model"] and trace["requested_effort"] == "low")
        check(trace["settings"] and all(x == [raw["model"], "low"] for x in trace["settings"]))
        check(trace["isolated"] is True and trace["provider"] == "openai")
        check(HEX.fullmatch(raw["thread"]) and raw["grade"]["tested"] is True)
        check(not raw["grade"]["extra"] or not raw["grade"]["hidden"])
        check(repeats[-1]["position"] == len(trace["usage"]))
        meter = rpc.validate_usage(distinct)
    else:
        meter = rpc.validate(collapsed)
    check(meter == trace["usage"][-1]["total"])
    return collapsed, meter, repeats


def validate_repeats(row):
    """Bind any repeated counter reports to the exact prior event and its total."""
    repeats = row.get("duplicate_updates", [])
    check(type(repeats) is list)
    if repeats:
        check(not row["accepted"])
    previous = 1
    for seen, event in enumerate(repeats, 1):
        position = event["position"]
        check(natural(position) and position > previous)
        previous = position
        count = position - seen
        check(0 < count <= len(row["usage"]))
        for tag in ("last", "total"):
            check(all(natural(x) for x in event[tag]))
        check(event["last"] == row["usage"][count - 1])
        check(event["total"] == [sum(col) for col in zip(*row["usage"][:count])])


def live_record(raw, task, registration, *, expected_counts=None):
    """Replay all file interactions with recorded public-test responses, without code execution."""
    check(raw["plan"] == isolated.obj_digest(registration))
    trace, meter, repeats = metered(raw)
    check(trace["provider"] == "openai" and trace["isolated"] is True)
    check(trace["model"] == raw["model"] and trace["requested_effort"] == "low")
    if trace["status"] != "failed":
        check(trace["messages"] and trace["messages"][-1].get("text"))
    bench = workbench.Bench(task, raw["arm"])
    check(raw["prompt"] == isolated.digest(bench.prompt()) and bench.route["route"] == raw["route"])
    inputs = iter(raw["tests"])

    def replay(changes, mode):
        entry = next(inputs)
        check(entry["version"] == isolated.obj_digest(changes) and mode == "public")
        return entry["results"]

    bench.task = SimpleNamespace(test=replay)
    for action in raw["log"]:
        check(action["name"] in ACTIONS)
        ok, reply = bench(action["name"], invocation(action))
        check((ok, reply) == (action["ok"], action["answer"]))
        check(bench.log[-1]["version"] == action["version"])
    check(next(inputs, None) is None and bench.overflow == raw["overflow"])
    check(bench.changes == raw["changes"] and bench.tests == raw["tests"])
    version = isolated.obj_digest(bench.changes)
    patch = compact_diff(task.sources, bench.changes)
    check(apply_diff(task, patch) == bench.changes)
    counts = expected_counts or registration["counts"][task.name]
    for mode in study.MODES:
        trial = raw["verification"][mode]
        expected = isolated.passed(trial) and [v["n"] for v in trial] == counts[mode]
        check(raw["grade"][mode] is expected)
    record = {k: raw[k] for k in COLUMNS}
    record.update(
        version=version,
        usage=[[v["last"].get(key, 0) for key in COUNTERS] for v in trace["usage"]],
        calls=[[v["name"], v["ok"], v["us"]] for v in raw["log"]],
        tests=[[v["version"], isolated.passed(v["results"])] for v in bench.tests],
        interruptions=trace["interruptions"],
        tests_us=sum(x["us"] for v in bench.tests for x in v["results"]),
        total_tokens=meter["totalTokens"],
        verification={
            k: [[v["n"], v["ok"], v["us"]] for v in vs] for k, vs in raw["verification"].items()
        },
    )
    if trace["status"] == "failed":
        record["failed_turn"] = {"status": "failed", "usage": "last_reported", "final_message": False}
    if repeats:
        record["duplicate_updates"] = repeats
    return record, patch


def natural(n):
    return type(n) is int and n >= 0


def validate(records, patches, registration, *, partial=False):
    """Check pairs, counters, version binding and all acceptance flags."""
    jobs = registration["study"]["design"]
    expected = [(j, arm) for j in jobs for arm in j["arms"]]
    check(
        len(records) <= len(expected) and (partial or len(records) == len(expected)),
        "missing or excess trials",
    )
    check(records, "no results")
    seen = set()
    used = set()
    for r, (job, arm) in zip(records, expected):
        check(
            all(r[k] == v for k, v in job.items() if k != "arms") and r["arm"] == arm,
            "wrong assignment or order",
        )
        check(r["task_hash"] == registration["study"]["cases"][r["case"]])
        check(r["route"] in (("manual",) if arm == "manual" else ("discover", "symbol", "linked")))
        for field in ("thread", "version", "prompt", "task_hash"):
            check(HEX.fullmatch(r[field]))
        check(r["thread"] not in seen, "thread reused")
        seen.add(r["thread"])
        check(
            all(
                natural(r[k])
                for k in (
                    "session_us",
                    "total_us",
                    "prepared_us",
                    "tests_us",
                    "interruptions",
                    "total_tokens",
                )
            )
        )
        check(0 <= r["prepared_us"] <= r["session_us"] < r["total_us"])
        tokens = 0
        for i, c, o, t, w in r["usage"]:
            check(all(natural(n) for n in (i, c, o, t, w)))
            check(c <= i and t <= o and i + o > 0)
            tokens += i + o
        check(tokens > 0 and tokens == r["total_tokens"])
        validate_repeats(r)
        if "failed_turn" in r:
            check(r["failed_turn"] == {"status": "failed", "usage": "last_reported", "final_message": False})
            check(r["interruptions"] > 0 and r.get("duplicate_updates") and not r["accepted"])
            check(r["duplicate_updates"][-1]["position"] == len(r["usage"]) + len(r["duplicate_updates"]))
            check(r["grade"]["tested"] and (not r["grade"]["hidden"] or not r["grade"]["extra"]))
        check(
            all(name in ACTIONS and type(ok) is bool and natural(us) for name, ok, us in r["calls"])
        )
        calls = r["calls"]
        check(r["prepared_us"] + sum(us for _, _, us in calls) <= r["session_us"],
              "preparation and calls exceed session time")
        # Public tests run synchronously. A successful test action always runs one
        # suite. A successful edit can run at most one suite, at the agent's option.
        eligible = [(name, us) for name, ok, us in calls if ok and name in ("test", "edit")]
        required = sum(name == "test" for name, _ in eligible)
        check(required <= len(r["tests"]) <= len(eligible), "test count conflicts with actions")
        check(r["tests_us"] <= sum(us for _, us in eligible), "public checks exceed tool time")
        check(r["tests"] or not r["tests_us"], "test time without tests")
        check(len(calls) <= workbench.CALL_LIMIT + 2)
        check(not any(ok for _, ok, _ in calls[workbench.CALL_LIMIT:]))
        check(
            type(r["overflow"]) is bool
            and r["overflow"] == (len(r["calls"]) > workbench.CALL_LIMIT)
        )
        check(len(r["tests"]) <= workbench.CHECK_LIMIT)
        check(all(HEX.fullmatch(v) and type(ok) is bool for v, ok in r["tests"]))
        check(set(r["verification"]) == set(study.MODES))
        grade = r["grade"]
        check(
            set(grade) == set(FLAGS) | {"added", "removed"}
            and all(type(grade[k]) is bool for k in FLAGS)
        )
        check(natural(grade["added"]) and natural(grade["removed"]))
        clock = 0
        for mode, results in r["verification"].items():
            check(
                results
                and all(natural(n) and type(ok) is bool and natural(us) for n, ok, us in results)
            )
            counts = registration["counts"][r["case"]][mode]
            passed = [n for n, ok, _ in results] == counts and all(ok for _, ok, _ in results)
            check(grade[mode] is passed)
            clock += sum(v[2] for v in results)
        check(clock <= r["total_us"] - r["session_us"])
        version = r["version"]
        used.add(version)
        patch = patches[version]
        check(bool(patch) == bool(grade["added"] + grade["removed"]))
        # A one-arm repair may legitimately retain its inherited patch unchanged.
        if patch and len(job["arms"]) == 2:
            check(any(name == "edit" for name, _ in eligible), "patch without an edit action")
        check(grade["tested"] is bool(patch and r["tests"] and r["tests"][-1] == [version, True]))
        check(r["accepted"] is (not r["overflow"] and all(grade[k] for k in FLAGS)))
    check(used == set(patches), "unused patch")


def export(base, tasks, registration, partial=False):
    records = []
    patches = {}
    stop = False
    for job in registration["study"]["design"]:
        for arm in job["arms"]:
            path = base / "attempts" / ("%03d-%s.json" % (job["pair"], arm))
            if not path.exists() and partial:
                stop = True
                continue
            check(not stop, "gap in partial run")
            raw = json.loads(path.read_text())
            record, delta = live_record(raw, tasks[raw["case"]], registration)
            check(patches.setdefault(record["version"], delta) == delta)
            records.append(record)
    validate(records, patches, registration, partial=partial)
    return records, patches


def verify_source(records, patches, tasks):
    unique = {}
    for r in records:
        task = tasks[r["case"]]
        check(task.rev == r["source"] and task.key == r["task_hash"])
        bench = workbench.Bench(task, r["arm"])
        check(r["route"] == bench.route["route"] and r["prompt"] == isolated.digest(bench.prompt()))
        changes = apply_diff(task, patches[r["version"]])
        check(isolated.obj_digest(changes) == r["version"])
        if changes != bench.changes:
            check(any(name == "edit" and ok for name, ok, _ in r["calls"]), "no successful edit")
        check(r["grade"]["scope"] == bool(changes and set(changes) <= set(task.targets)))
        check(compact_diff(task.sources, changes) == patches[r["version"]])
        unique.setdefault((task.name, r["version"]), []).append(r)
    return unique


def replay(unique, patches, tasks, counts):
    for (case, version), items in unique.items():
        task = tasks[case]
        changes = apply_diff(task, patches[version])
        grade, detail = study.grade(task, changes, [], counts[case])
        for r in items:
            check(
                all(v == r["grade"][k] for k, v in grade.items() if k != "tested"),
                "grade failed replay",
            )
            for mode, tests in detail.items():
                check(
                    [[t["n"], t["ok"]] for t in tests] == [t[:2] for t in r["verification"][mode]]
                )
        print(case, version[:12], len(items), "reproduced", flush=True)


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--repo", type=Path, required=True)
    a.add_argument("--base", type=Path, required=True)
    a.add_argument("--export", type=Path)
    a.add_argument("--partial", action="store_true")
    a.add_argument("--replay", action="store_true")
    args = a.parse_args()
    base = args.base.resolve()
    reg = json.loads((base / "registration.json").read_text())
    tasks = {name: isolated.Task(base / "plan", args.repo, name) for name in study.CASES}
    check(study.plan(tasks) == reg["study"], "registered configuration has changed")
    if args.export:
        rows, patches = export(base, tasks, reg, args.partial)
    else:
        rows = [json.loads(s) for s in (base / "observations.jsonl").read_text().splitlines()]
        patches = json.loads((base / "patches.json").read_text())
        validate(rows, patches, reg, partial=args.partial)
    unique = verify_source(rows, patches, tasks)
    if args.replay:
        replay(unique, patches, tasks, reg["counts"])
    if args.export:
        args.export.mkdir(parents=True, exist_ok=True)
        opts = dict(ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)
        (args.export / "observations.jsonl").write_text(
            "".join(json.dumps(r, **opts) + "\n" for r in rows)
        )
        (args.export / "patches.json").write_text(json.dumps(patches, **opts) + "\n")
    print(
        "sessions",
        len(rows),
        "unique case patches",
        len(unique),
        "accepted",
        sum(r["accepted"] for r in rows),
    )


if __name__ == "__main__":
    main()
