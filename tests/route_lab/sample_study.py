"""Compare shallow JSON evidence with the whole-read-first control.

Reuses two documented corpora and adds questions whose answers lie outside
the returned array window. All prompts and inputs stay separate from grading.
"""

import argparse
import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory

from engineering import Host, covers, episode, reference_query
from fixtures import compact
from overview_study import cases, score
from receipts import lookup
from summary import read_rows, summarize
from transfer import digest, tasks

# Outside-window stress tests. One query for each of eight existing receipts.
PROBES = {
    "heading-scan": (
        '目录中排在第三的标题原文是什么？返回 {"label":字符串}。',
        "label",
        "/headings/2/title",
    ),
    "workflow-range": (
        '给出脚本切片中第三项的文字原文。返回 {"s":字符串}。',
        "s",
        "/lines/2/text",
    ),
    "second-symbol": ('第三个声明的名称是什么？返回 {"id":字符串}。', "id", "/symbols/2/name"),
    "compact-config": (
        '第三个连续片段重复了多少次？返回 {"copies":整数}。',
        "copies",
        "/runs/2/count",
    ),
    "first-symbol": ('列表第三个声明叫什么？返回 {"id":字符串}。', "id", "/symbols/2/name"),
    "batch-range": (
        '代码切片第三项对应原始文件第几行？返回 {"row":整数}。',
        "row",
        "/lines/2/line",
    ),
    "compact-prefix": (
        '第三个连续片段从原文件第几行开始？返回 {"row":整数}。',
        "row",
        "/runs/2/line",
    ),
    "text-symbols": (
        '报告里出现的第三个声明是什么类型？返回 {"category":字符串}。',
        "category",
        "/symbols/2/kind",
    ),
}


def engine(arm):
    return Host(
        allow_names=True,
        allow_inline=True,
        allow_small_json=True,
        explicit_stages=True,
        budget_aware=True,
        allow_sample=arm == "auto",
    )


def independent(raw):
    """Reconstruct the bounded result independently from the original tree."""
    frontier = [("", json.loads(raw), 0)]
    fields, skipped, tails = {}, [], []
    while frontier:
        ptr, v, level = frontier.pop()
        if isinstance(v, (dict, list)):
            if level == 3:
                skipped.append(ptr)
                continue
            if isinstance(v, list):
                if len(v) > 2:
                    tails.append(ptr)
                children = enumerate(v[:2])
            else:
                children = v.items()
            for key, child in children:
                part = str(key).replace("~", "~0").replace("/", "~1")
                frontier.append((ptr + "/" + part, child, level + 1))
        elif len(compact(v).encode()) > 128:
            skipped.append(ptr)
        else:
            fields[ptr] = v
    return {
        "complete": True,
        "route": "sample",
        "scope": "sampled_scalars",
        "fields": fields,
        "skipped": sorted(skipped),
        "partial_arrays": sorted(tails),
    }


def prepare(binary, root, scale, folder):
    work = []
    for item in cases(binary, root, scale):
        name = str(item["block"]) + "-" + item["kind"]
        work.append(dict(item, block=1, kind=name, top=item["kind"].startswith("plain")))
    for item in tasks(folder):
        name = item["kind"]
        work.append(dict(item, block=2))
        if name in PROBES:
            goal, key, ptr = PROBES[name]
            raw = item["raw"]
            work.append(
                dict(
                    item,
                    block=3,
                    kind="outside-" + name,
                    goal=goal,
                    proof=[ptr],
                    expected={key: lookup(json.loads(raw), ptr)},
                    top=False,
                )
            )
    path = root / "input.json"
    assert len(work) == len({(i["block"], i["kind"]) for i in work}) == 40
    for item in work:
        raw = item["raw"]
        path.write_text(raw)
        item["sha256"] = digest(path.read_bytes())
        size = path.stat().st_size
        item["tier"] = 1 if size <= 512 else 2 if size <= 4096 else 3
        candidate = engine("auto").invoke(binary, path, "--hint", item["goal"])
        if size <= 512:
            assert candidate["route"] == "inline" and candidate["text"] == raw
        else:
            assert candidate == independent(raw), (item["kind"], candidate.get("reason"))
        proof = covers(item["proof"], [{"result": candidate}])
        assert proof == (item["block"] != 3), item["kind"]
        direct = engine("full").invoke(
            binary, path, "--query", compact(reference_query(item["proof"]))
        )
        assert direct["complete"] and direct["fields"] == dict(
            zip(item["proof"], item["expected"].values())
        )
        if size <= 4096:
            read = engine("full").invoke(binary, path, "--query", compact({"op": "read"}))
            assert read["complete"] and read["text"] == raw
    print("Validated 32 covered requests and 8 outside-window requests")
    return work


def schedule(work, reverse):
    order = random.Random(41137)
    for block in (1, 2, 3):
        for tier in (1, 2, 3):
            group = [i for i in work if i["block"] == block and i["tier"] == tier]
            assert len(group) % 2 == 0
            order.shuffle(group)
            for j, item in enumerate(group):
                arms = ["auto", "full"]
                if (j + block + tier + reverse) % 2:
                    arms.reverse()
                for arm in arms:
                    yield item, arm


def replay(binary, work, path, source):
    rows = read_rows(source)
    assert len(rows) == 80 and set(summarize(rows)["metrics"]) == {"full", "auto"}
    for row, (item, arm) in zip(rows, schedule(work, rows[0]["reverse"]), strict=True):
        assert row["reverse"] == rows[0]["reverse"] and row["arm"] == arm
        assert (row["seed"], row["kind"], row["tier"], row["top"]) == (
            item["block"],
            item["kind"],
            item["tier"],
            item["top"],
        )
        path.write_text(item["raw"])
        assert row["sha256"] == digest(path.read_bytes()) and path.stat().st_size == row["size"]
        if arm == "auto" or row["size"] <= 4096:
            assert row["actions"]
        if arm == "full" and row["size"] <= 4096:
            assert json.loads(row["actions"][0]["query"]) == {"op": "read"}
        for num, a in enumerate(row["actions"]):
            hint = arm == "auto" and num == 0
            assert a["mode"] == ("--hint" if hint else "--query")
            ev = engine(arm).invoke(binary, path, a["mode"], item["goal"] if hint else a["query"])
            assert a["route"] == (ev.get("route") or ev.get("reason") or ev.get("error"))
            a["result"] = ev
        assert all(row[k] == v for k, v in score(row, item).items())
        if item["block"] == 3 and arm == "auto" and row["proof"]:
            assert len(row["actions"]) > 1
    print(source.name, len(rows), "verified")


def main():
    ap = argparse.ArgumentParser()
    for key in ("binary", "scale", "folder"):
        ap.add_argument("--" + key, required=True, type=Path)
    ap.add_argument("--model", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--replay", nargs="+", type=Path)
    args = ap.parse_args()
    binary = args.binary.resolve(strict=True)
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        work = prepare(binary, root, args.scale, args.folder)
        path = root / "input.json"
        if args.replay:
            for f in args.replay:
                replay(binary, work, path, f)
            return
        if not args.model:
            return
        if not args.out:
            ap.error("model runs require --out")
        from prefix import PrefixModel

        llm = PrefixModel(args.model.resolve(strict=True))
        for n in (1, 220, 30):
            llm.run([{"role": "user", "content": "仅回复 OK。" + "历史值=8。" * n}], 16)
        with args.out.open("x") as log:
            for item, arm in schedule(work, args.reverse):
                path.write_text(item["raw"])
                row = episode(binary, path, item["goal"], arm, llm, engine(arm))
                assert digest(path.read_bytes()) == item["sha256"]
                row.update(score(row, item))
                row.update(
                    seed=item["block"],
                    kind=item["kind"],
                    tier=item["tier"],
                    top=item["top"],
                    sha256=item["sha256"],
                    size=path.stat().st_size,
                    reverse=args.reverse,
                    staged=True,
                    aware=True,
                    hit=item["block"] != 3,
                )
                for a in row["actions"]:
                    e = a.pop("result")
                    a["route"] = e.get("route") or e.get("reason") or e.get("error")
                print(compact(row), file=log, flush=True)
                print(
                    row["seed"],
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
