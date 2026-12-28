"""Replay saved engineering tool calls, regrade answers and verify pair coverage.

Uses only model-provided typed JSON as data for route on the frozen file.
A model never chooses an executable, a filename or a command line.
"""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from artifacts import tasks as project_tasks
from bench import exact
from engineering import Host, covers, reference_query, request
from fixtures import compact
from receipts import tasks as receipt_tasks
from summary import read_rows, summarize


def replay(binary, rows, work, enhanced):
    details = {(i["block"], i["kind"]): i for i in work}
    assert len(details) == len(work)
    assert {(r["seed"], r["kind"]) for r in rows} == set(details)
    positions = Counter()
    with TemporaryDirectory() as tmp:
        for r in rows:
            k = r["seed"], r["kind"]
            positions[k] += 1
            item = details[k]
            path = Path(tmp) / ("input." + item["ext"])
            path.write_text(item["raw"])
            assert hashlib.sha256(path.read_bytes()).hexdigest() == r["sha256"]
            assert path.stat().st_size == r["size"]
            direct = request(binary, path, "--query", compact(reference_query(item["proof"])))
            assert direct["complete"] is True
            host = Host(allow_names=True, allow_inline=True, allow_small_json=r["arm"] != "names")
            calls = []
            for a in r["actions"]:
                mode = a["mode"]
                assert mode in ("--hint", "--query")
                if mode == "--hint":
                    assert not calls and r["arm"] in ("auto", "names")
                    arg = item["goal"]
                else:
                    arg = a["query"]
                    assert isinstance(json.loads(arg), dict)
                ev = (host.invoke if enhanced else request)(binary, path, mode, arg)
                assert (ev.get("route") or ev.get("reason") or ev.get("error")) == a["route"]
                if ev.get("complete") is True and ev.get("route") == "inline":
                    assert ev["text"] == item["raw"]
                elif mode == "--hint" and ev.get("reason") != "needs_query":
                    assert ev == direct
                calls.append(dict(a, result=ev))
            proof = covers(item["proof"], calls, item["raw"])
            expected = {
                k: int(v) if type(v) is float and v.is_integer() else v
                for k, v in item["expected"].items()
            }
            good = exact(r["answer"], expected)
            assert proof == r["proof"] and good == r["correct"] and r["passed"] == (proof and good)
            if enhanced:
                assert r["strict_passed"] == (
                    proof and good and not any(t["unwrapped"] for t in r["turns"])
                )
            assert r["wall_ms"] + 0.02 >= r["model_ms"] + r["tool_ms"]
            assert abs(sum(t["model_ms"] for t in r["turns"]) - r["model_ms"]) < 0.01
            assert abs(sum(t["ms"] for t in calls) - r["tool_ms"]) < 0.01
            assert hashlib.sha256(path.read_bytes()).hexdigest() == r["sha256"]
    assert len(set(positions.values())) == 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", type=Path, required=True)
    ap.add_argument("--receipts", type=Path)
    ap.add_argument("--scale", type=Path)
    ap.add_argument("--base", type=Path, default=Path("."))
    ap.add_argument("--enhanced", action="store_true")
    ap.add_argument("logs", type=Path, nargs="+")
    args = ap.parse_args()
    if args.scale:
        from scale import tasks as controlled

        assert not args.receipts
        work = list(controlled(args.scale))
    else:
        work = list(
            receipt_tasks(args.receipts) if args.receipts else project_tasks(args.base.resolve())
        )
    for log in args.logs:
        data = read_rows(log)
        aware = bool(data[0].get("aware"))
        assert all(bool(r.get("aware")) == aware for r in data)
        staged = bool(data[0].get("staged"))
        assert all(bool(r.get("staged")) == staged for r in data)
        arms = (
            {"auto", "manual", "names", "full"}
            if args.receipts or (staged and not aware)
            else {"auto", "manual"}
        )
        if staged:
            for r in data:
                if r["arm"] == "full" and r["size"] > 4096:
                    if not r.get("speculative_read_fix"):
                        raise ValueError(
                            "rerun the oversized control with explicit speculative read tracking"
                        )
        result = summarize(data)
        assert set(result["metrics"]) == arms
        assert len(data) == len(arms) * len(work)
        replay(args.binary.resolve(strict=True), data, work, args.enhanced)
        print(
            log.name, len(data), "attempts verified", hashlib.sha256(log.read_bytes()).hexdigest()
        )


if __name__ == "__main__":
    main()
