"""Equal-access controls and a separate mixed receipt study. Local inference only."""

import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import candidate_host
import confirmation
import counting_host
import defer_host
import fair_host
import guidance
import mixed_grade
import mixed_host
import mixed_inputs
import position_host
import prompt_order
import public_host
import signature_host
import window_host
from bench import parse
from engineering import episode
from fixtures import compact
from heldout import sha
from receipts import lookup
from summary import read_rows
from transcript import RecordTurns, ReplayTurns, check_turns, fingerprint


def inputs(suite):
    if suite is public_host:
        import public_inputs

        return public_inputs
    if suite is window_host:
        import field_inputs

        return field_inputs
    if suite is position_host:
        import position_inputs

        return position_inputs
    return mixed_inputs


def workload(suite, folder):
    suite = getattr(suite, "original", suite)
    if suite is counting_host:
        return [x for x in workload(public_host, folder) if x["block"] == 4]
    if suite is signature_host:
        return [x for x in workload(candidate_host, folder) if x["block"] != 7]
    if suite is candidate_host:
        import defer_inputs
        import large_inputs

        old = [item for item in defer_inputs.tasks() if item["block"] == 7]
        fresh = list(large_inputs.tasks())
        items = old + fresh
        assert len(old) == 8 and len(fresh) == 24
        assert Counter(x["block"] for x in items) == {7: 8, 8: 8, 9: 8, 10: 8}
        assert len({x["sha256"] for x in items}) == len({x["kind"] for x in items}) == 32
        for x in items:
            content = x["raw"].encode("utf-8")
            assert sha(content) == x["sha256"] and 4096 < len(content) <= 4 * 1024 * 1024
            assert x["ext"] == "json"
            obj = json.loads(x["raw"])
            values = [large_inputs.read_pointer(obj, ptr) for ptr in x["proof"]]
            assert fingerprint(values) == fingerprint(list(x["expected"].values()))
        return items
    if suite is defer_host:
        import defer_inputs

        original = workload(fair_host, folder)
        previous = {
            (1, "cargo-package"), (1, "compact-test-release"), (2, "declaration"),
            (4, "license-name"), (4, "package-title"), (4, "diff-final"),
        }
        regressions = [x for x in original if (x["block"], x["kind"]) in previous]
        assert len(regressions) == len(previous)
        fresh = list(defer_inputs.tasks())
        assert len(fresh) == len({x["kind"] for x in fresh}) == 24
        assert Counter(x["block"] for x in fresh) == {5: 8, 6: 8, 7: 8}
        assert len({x["sha256"] for x in fresh}) == 24
        assert not {x["sha256"] for x in fresh}.intersection(x["sha256"] for x in original)
        for x in fresh:
            content = x["raw"].encode("utf-8")
            assert sha(content) == x["sha256"]
            assert x["block"] == 5 + (len(content) > 512) + (len(content) > 4096)
            assert x["kind"].startswith("defer-") and x["ext"] == "json"
            expected = [lookup(json.loads(x["raw"]), p) for p in x["proof"]]
            assert fingerprint(expected) == fingerprint(list(x["expected"].values()))
        return regressions + fresh
    if getattr(suite, "independent", False):
        import guidance_inputs

        tasks = list(guidance_inputs.tasks(folder))
        assert len(tasks) == len({x["kind"] for x in tasks}) == 24
        assert Counter(x["block"] for x in tasks) == {i: 6 for i in range(1, 5)}
        assert len({x["sha256"] for x in tasks}) == 24
        for item in tasks:
            assert item["kind"].startswith("guide-")
            assert item["ext"] in ("json", "jsonl", "ndjson", "log", "txt", "md")
            assert item["sha256"] == sha(item["raw"].encode())
        return tasks
    suite = getattr(suite, "scoring", suite)
    if suite is not fair_host:
        bank = inputs(suite)
        tasks = [dict(item, ext="json") for item in bank.tasks(folder)]
        has_extras = suite in (mixed_host, position_host)
        extras = list(bank.extra(folder)) if has_extras else []
        count = {mixed_host: 24, position_host: 32, window_host: 36, public_host: 24}[suite]
        assert len(extras) == (16 if has_extras else 0)
        assert len(tasks) == len({x["sha256"] for x in tasks}) == count
        assert len({x["kind"] for x in tasks + extras}) == count + len(extras)
        if suite in (mixed_host, public_host):
            assert Counter(t["block"] for t in tasks) == {n: 4 for n in range(1, 7)}
        if suite in (mixed_host, window_host):
            assert Counter(
                1 + (len(t["raw"].encode()) > 512) + (len(t["raw"].encode()) > 4096) for t in tasks
            ) == {j: count // 3 for j in (1, 2, 3)}
        for item in tasks:
            doc = json.loads(item["raw"])
            assert fingerprint([lookup(doc, p) for p in item["proof"]]) == fingerprint(
                list(item["expected"].values())
            )
            assert item["requires_last"] == (item["block"] in (1, 2))
        return tasks
    return confirmation.workload(
        SimpleNamespace(
            base=Path(__file__).resolve().parents[2],
            receipts=folder / "receipts",
            folder=folder / "transfer",
            heldout=folder / "heldout",
        )
    )


def center_supported(item, actions):
    """A guessed middle index needs an independent proof of the array length."""
    doc = json.loads(item["raw"])
    path = item["proof"][0].split("/")
    root = "/" + path[1]
    assert len(doc[path[1]]) == 2 * int(path[2]) + 1
    for call in actions:
        try:
            fields, length = mixed_grade._visible(doc, item["raw"], call)
        except mixed_grade.INVALID:
            continue
        if root == length or root in fields or "" in fields:
            return True
    return False


def grade(suite, item, row):
    if suite is fair_host:
        return fair_host.evaluate(item, row)
    verdict = mixed_grade.grade(item, row)
    # Report the locked verdict as well as an extra check for middle items.
    if item["block"] == 5 and not center_supported(item, row["actions"]):
        verdict.update(proof=False, passed=False, strict_passed=False)
    return verdict


def balanced(suite, work):
    n = len(suite.ARMS)
    questions = Counter((item["block"], item["kind"]) for item in work)
    for mirror in (False, True):
        positions = Counter()
        adjacent = Counter()
        for order in range(1, n + 1):
            rows = list(suite.schedule(work, order, mirror))
            assert len(rows) == len(work) * n
            # A fresh question key can conceal missing pairs in aggregate counts.
            assert Counter((q["block"], q["kind"]) for q, _ in rows[::n]) == questions
            within = Counter()
            for j, (item, arm) in enumerate(rows):
                key = item["block"], item["kind"]
                assert item is rows[j - j % n][0] and arm in suite.ARMS
                if j % n:
                    previous = rows[j - 1][1]
                    assert previous != arm
                    adjacent[key, previous, arm] += 1
                positions[key, arm, j % n] += 1
                within[arm, j % n] += 1
            # The 18-task transfer set has four or five uses of each slot.
            # For divisible sets this still requires exact equality.
            lo = len(work) // n
            hi = (len(work) + n - 1) // n
            assert len(within) == n * n and set(within.values()) == {lo, hi}
        assert len(positions) == n * n * len(work) and set(positions.values()) == {1}
        if n == 4:
            assert len(adjacent) == n * (n - 1) * len(work)
            assert set(adjacent.values()) == {1}


def preflight(suite, work, binary, folder, root):
    balanced(suite, work)
    if hasattr(suite, "original"):
        preflight(suite.original, work, binary, folder, root)
        return
    equal_native = getattr(suite, "scoring", suite) is fair_host
    if equal_native:
        confirmation.precheck(binary, root, work)
    elif suite in (mixed_host, position_host):
        rejected = []
        for item in inputs(suite).extra(folder):
            path = confirmation.write_input(root, dict(item, ext="json"))
            ev = suite.Comparison("auto").invoke(binary, path, "--hint", item["goal"])
            if ev.get("complete") is not True:
                rejected.append(item["kind"])
        print("Negative deferrals", len(rejected), "of 16", rejected)
    initial = Counter()
    for item in work:
        path = confirmation.write_input(root, item)
        goal = item["goal"]
        hosts = {arm: suite.Comparison(arm) for arm in suite.ARMS}
        if suite in (candidate_host, signature_host):
            ev = suite.precheck(hosts, binary, path, goal)
            initial[ev.get("route") or ev.get("reason") or ev.get("error")] += 1
            assert sha(path.read_bytes()) == item["sha256"]
            continue
        assert len({host.menu(path, goal) for host in hosts.values()}) == 1
        if suite is public_host:
            # The two policies differ only in the first read. The task cannot
            # influence the size baseline. Check that both menus can request it.
            fixed = hosts["static"]
            first = fixed.invoke(binary, path, "--hint", goal)
            op = fixed.selection["op"]
            assert op == ("read" if path.stat().st_size <= 512 else "window")
            assert len(fixed.operations) == 1
            for name in suite.ARMS:
                peer = suite.Comparison(name)
                other = peer.invoke(binary, path, "--query", compact({"op": op}))
                if first.get("complete") is True:
                    assert first == other and peer.present(other) == fixed.present(first)
                else:
                    assert peer.present(other) is None
                assert peer.left == fixed.left == 1
        auto = hosts["auto"]
        ev = auto.invoke(binary, path, "--hint", goal)
        initial[ev.get("route") or ev.get("reason") or ev.get("error")] += 1
        if equal_native:
            if suite is defer_host:
                assert ev == {"complete": False, "reason": "needs_query"}
                assert len(auto.meter.calls) == 1
                for label in ("prior", "fixed"):
                    assert hosts[label].invoke(binary, path, "--hint", goal) == ev
                    assert hosts[label].meter.calls == auto.meter.calls
                planning = []
                for host in hosts.values():
                    messages = []
                    host.start(messages, False, path)
                    planning.append(fingerprint(messages))
                assert len(set(planning)) == 3
            else:
                manual = hosts["manual"]
                other = manual.invoke(binary, path, "--query", compact({"op": "focus"}))
                assert fingerprint(other) == fingerprint(ev)
                assert auto.meter.calls == manual.meter.calls and 1 <= len(auto.meter.calls) <= 2
        else:
            sel = auto.selection
            if ev.get("complete") is True:
                op = sel.get("op", "pick")
                req = compact({"op": op, "take": sel["take"]} if op == "pick" else {"op": op})
                for arm in suite.ARMS:
                    planner = suite.Comparison(arm)
                    assert ev == planner.invoke(binary, path, "--query", req)
                    assert planner.present(ev) == auto.present(ev)
            else:
                assert all(h.present(ev) is None for h in hosts.values())
        assert sha(path.read_bytes()) == item["sha256"]
    print("Validated", len(work), "questions", dict(initial))


def run(suite, binary, root, item, arm, order, mirror, model):
    path = confirmation.write_input(root, item)
    host = suite.Comparison(arm)
    row = episode(binary, path, item["goal"], "manual" if arm == "manual" else "auto", model, host)
    assert sha(path.read_bytes()) == item["sha256"]
    row.update(
        arm=arm,
        kind=item["kind"],
        seed=item["block"],
        order=order,
        mirror=mirror,
        sha256=item["sha256"],
        size=path.stat().st_size,
        staged=True,
        aware=True,
        suite=suite.__name__,
    )
    if hasattr(suite, "original"):
        row["reordered"] = host.reordered
        suite = suite.original
    suite = getattr(suite, "scoring", suite)
    row.update(grade(suite, item, row))
    if suite is fair_host:
        row.update(native_calls=host.meter.calls, budget=host.events)
        assert 0 <= len(host.meter.calls) <= 2
        assert sum(s["charged"] for s in host.events) == len(host.meter.calls)
        assert len(host.events) == len(row["actions"])
    else:
        row.update(
            selection=host.selection,
            extra_read=host.trace,
            original_grade=mixed_grade.grade(item, row),
        )
        if isinstance(host, position_host.Comparison):
            row["reads"] = host.operations
            assert len(host.operations) <= 2
    return row


def replay(suite, binary, root, work, source, *, require_object=False):
    saved = read_rows(source)
    decoder = saved[0].get("decoder")
    assert decoder in (None, "json-object") and (not require_object or decoder)
    assert all(row.get("decoder") == decoder for row in saved)
    if decoder:
        for row in saved:
            assert all(
                not turn["unwrapped"] and turn["object"] == (parse(turn["reply"]) is not None)
                for turn in row["turns"]
            )
    order, mirror = saved[0]["order"], saved[0]["mirror"]
    assert type(order) is int and 1 <= order <= len(suite.ARMS) and type(mirror) is bool
    for data, (item, arm) in zip(saved, suite.schedule(work, order, mirror), strict=True):
        log = ReplayTurns(data["turns"])
        actual = run(suite, binary, root, item, arm, order, mirror, log)
        check_turns(data, actual, log)
        for k, v in actual.items():
            if k not in ("wall_ms", "tool_ms", "actions"):
                assert fingerprint(data[k]) == fingerprint(v), k
    print(source.name, len(saved), "verified")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    suites = {
        "candidates": candidate_host,
        "signature": signature_host,
        "defer": defer_host,
        "fair": fair_host,
        "independent": fair_host,
        "mixed": mixed_host,
        "position": position_host,
        "public": public_host,
        "counting": counting_host,
        "window": window_host,
    }
    ap.add_argument("--suite", choices=suites, required=True)
    ap.add_argument("--binary", type=Path, required=True)
    ap.add_argument("--folder", type=Path, required=True)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--replay", nargs="+", type=Path)
    mode.add_argument("--model", type=Path)
    ap.add_argument("--order", type=int, default=1)
    ap.add_argument("--mirror", action="store_true")
    ap.add_argument(
        "--json-object",
        action="store_true",
        help="Constrain local Qwen output to one JSON object at each turn. No answer schema.",
    )
    ap.add_argument(
        "--guidance",
        choices=guidance.MODES,
        default="plain",
        help="Test a planning example and an optional answer reminder on fair or independent.",
    )
    ap.add_argument(
        "--prompt-order",
        action="store_true",
        help="Compare identical messages in two orders on fair or window.",
    )
    ap.add_argument("--out", type=Path)
    opts = ap.parse_args()
    suite = suites[opts.suite]
    if opts.prompt_order:
        if opts.suite not in ("fair", "window") or opts.guidance != "plain":
            ap.error("--prompt-order requires fair or window without added guidance")
        suite = prompt_order.comparison(suite)
    elif suite is fair_host:
        suite = guidance.comparison(opts.guidance, independent=opts.suite == "independent")
    elif opts.guidance != "plain":
        ap.error("--guidance applies to fair or independent")
    if not __debug__ or opts.order not in range(1, len(suite.ARMS) + 1):
        ap.error("use assertions and one of the balanced orders for this suite")
    if bool(opts.model) != bool(opts.out):
        ap.error("--model and --out are required together")
    binary = opts.binary.resolve(strict=True)
    work = workload(suite, opts.folder)
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        preflight(suite, work, binary, opts.folder, root)
        if opts.replay:
            for source in opts.replay:
                replay(suite, binary, root, work, source, require_object=opts.json_object)
        if not opts.model:
            return
        from prefix import PrefixModel

        llm = PrefixModel(opts.model.resolve(strict=True), json_object=opts.json_object)
        for n in (1, 220, 30):
            llm.run([{"role": "user", "content": "仅回复 OK。" + "历史值=8。" * n}], 16)
        with opts.out.open("x") as log:
            for item, arm in suite.schedule(work, opts.order, opts.mirror):
                row = run(suite, binary, root, item, arm, opts.order, opts.mirror, RecordTurns(llm))
                if opts.json_object:
                    row["decoder"] = "json-object"
                for a in row["actions"]:
                    ev = a.pop("result")
                    a["route"] = ev.get("route") or ev.get("reason") or ev.get("error")
                    a["evidence_sha256"] = fingerprint(ev)
                print(compact(row), file=log, flush=True)
                print(
                    row["kind"],
                    arm,
                    row["proof"],
                    row["correct"],
                    row["input"] + row["output"],
                    round(row["wall_ms"]),
                    flush=True,
                )


if __name__ == "__main__":
    main()
