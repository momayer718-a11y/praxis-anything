"""Paired stress test of unmarked requests on medium and large JSON.

A top-level question and a nested question share the exact same receipt.
All named and small cases must still return identical CLI evidence in both
modes. Candidate evidence is checked by a second parser before any inference.
"""

import argparse
import hashlib
import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory

from bench import exact
from engineering import Host, covers, episode, reference_query
from fixtures import compact
from receipts import lookup
from scale import tasks
from summary import read_rows, summarize

NESTED = {
    "exit": (
        '命令的标准输出一共写入多少字节？返回 {"bytes":整数}。',
        {"bytes": "/stdout/total_bytes"},
    ),
    "select": ('筛出的第二条记录来自原文件哪一行？返回 {"row":整数}。', {"row": "/records/1/line"}),
    "slice": ('切片里第一项在源文件里是第几行？返回 {"row":整数}。', {"row": "/lines/0/line"}),
    "compact": ('第一个连续片段重复了多少次？返回 {"copies":整数}。', {"copies": "/runs/0/count"}),
}


def host(enabled):
    return Host(
        allow_inline=True,
        allow_names=True,
        allow_small_json=True,
        explicit_stages=True,
        budget_aware=True,
        allow_overview=enabled,
    )


def independent_overview(raw):
    fields, containers = {}, []
    for key, value in json.loads(raw).items():
        ptr = "/" + key.replace("~", "~0").replace("/", "~1")
        if isinstance(value, (list, dict)):
            containers.append(ptr)
        else:
            fields[ptr] = value
    return dict(
        complete=True,
        route="overview",
        scope="top_level_scalars",
        fields=fields,
        containers=sorted(containers),
    )


def cases(binary, root, folder):
    path = root / "input.json"
    result = []
    for original in tasks(folder):
        path.write_text(original["raw"])
        name = original["kind"]
        before = host(False).invoke(binary, path, "--hint", original["goal"])
        after = host(True).invoke(binary, path, "--hint", original["goal"])
        if name.startswith("named-") or original["block"] == 1:
            assert before == after and after.get("complete") is True
            continue
        assert before.get("reason") == "needs_query"
        expected = independent_overview(original["raw"])
        assert after == expected
        cmd = name.split("-", 1)[1]
        ask, queries = NESTED[cmd]
        doc = json.loads(original["raw"])
        nested = dict(
            original,
            kind="nested-" + cmd,
            goal=ask,
            proof=list(queries.values()),
            expected={k: lookup(doc, v) for k, v in queries.items()},
        )
        for item in (original, nested):
            mode = host(True).invoke(binary, path, "--hint", item["goal"])
            assert mode == expected
            assert (
                host(False).invoke(binary, path, "--hint", item["goal"]).get("reason")
                == "needs_query"
            )
            claim = covers(item["proof"], [dict(result=mode, mode="--hint", query=None)])
            assert claim == (item is original)
            reference = host(False).invoke(
                binary, path, "--query", compact(reference_query(item["proof"]))
            )
            assert reference["complete"] is True
            result.append(item)
    assert len(result) == 16
    return result


def score(row, item, *, replay_9435f7f=False):
    correct = exact(row["answer"], item["expected"])
    proof = covers(item["proof"], row["actions"], item["raw"], replay_9435f7f=replay_9435f7f)
    return dict(
        correct=correct,
        proof=proof,
        passed=correct and proof,
        strict_passed=correct and proof and not any(t["unwrapped"] for t in row["turns"]),
    )


def replay(binary, work, root, source):
    rows = read_rows(source)
    summary = summarize(rows)
    assert len(rows) == 32 and set(summary["metrics"]) == {"prior", "auto"}
    lookup_cases = {(i["block"], i["kind"]): i for i in work}
    path = root / "input.json"
    for row in rows:
        item = lookup_cases[row["seed"], row["kind"]]
        path.write_text(item["raw"])
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]
        engine = host(row["arm"] == "auto")
        for n, a in enumerate(row["actions"]):
            assert a["mode"] == ("--hint" if n == 0 else "--query")
            ev = engine.invoke(binary, path, a["mode"], item["goal"] if n == 0 else a["query"])
            assert a["route"] == (ev.get("route") or ev.get("reason") or ev.get("error"))
            a["result"] = ev
        assert all(row[k] == v for k, v in score(row, item).items())
    print(source.name, len(rows), "verified")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", type=Path, required=True)
    ap.add_argument("--scale", type=Path, required=True)
    ap.add_argument("--model", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--replay", nargs="+", type=Path)
    args = ap.parse_args()
    binary = args.binary.resolve(strict=True)
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        work = cases(binary, root, args.scale)
        if args.replay:
            for log in args.replay:
                replay(binary, work, root, log)
            return
        if not args.model:
            print("16 conditional tests, 16 unchanged controls validated")
            return
        if not args.out:
            ap.error("model runs require --out")
        from prefix import PrefixModel

        llm = PrefixModel(args.model.resolve(strict=True))
        for n in (1, 220, 30):
            llm.run([dict(role="user", content="仅回复 OK。" + "历史值=8。" * n)], 16)
        order = random.Random(8791)
        with args.out.open("x") as log:
            for size in [2, 3]:
                block = [i for i in work if i["block"] == size]
                order.shuffle(block)
                for pos, item in enumerate(block):
                    path = root / "input.json"
                    path.write_text(item["raw"])
                    digest = hashlib.sha256(path.read_bytes()).hexdigest()
                    arms = ["prior", "auto"]
                    if (pos + size + args.reverse) % 2:
                        arms.reverse()
                    for arm in arms:
                        row = episode(binary, path, item["goal"], "auto", llm, host(arm == "auto"))
                        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
                        row.update(score(row, item))
                        row.update(
                            arm=arm,
                            seed=size,
                            kind=item["kind"],
                            sha256=digest,
                            size=path.stat().st_size,
                            staged=True,
                            aware=True,
                            hit=item["kind"].startswith("plain-"),
                        )
                        for a in row["actions"]:
                            ev = a.pop("result")
                            a["route"] = ev.get("route") or ev.get("reason") or ev.get("error")
                        print(compact(row), file=log, flush=True)
                        print(
                            size,
                            item["kind"],
                            arm,
                            row["passed"],
                            row["input"] + row["output"],
                            round(row["wall_ms"]),
                            flush=True,
                        )


if __name__ == "__main__":
    main()
