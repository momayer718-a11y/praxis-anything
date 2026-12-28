"""Transfer check on 16 new repository receipts and unmarked questions.

The pinned inputs are public standalone source, tests and documentation.
No question names an input key. The answer key is evaluated outside the
episode. Nothing provided by a model is executed as a shell command.
"""

import argparse
import hashlib
import json
import random
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from engineering import covers, episode, reference_query
from fixtures import compact
from overview_study import host, independent_overview, score
from receipts import lookup, pinned_source
from summary import read_rows, summarize

ARMS = ("manual", "full", "prior", "auto")
# Four small, four medium and eight over the read limit. Within every
# four receipts, two facts require nested evidence and two use root values.
CASES = [
    (
        "hash-doc",
        "LICENSE",
        "hash input",
        '计算摘要时一共处理了多少字节？返回 {"size":整数}。',
        {"size": "/bytes_hashed"},
    ),
    (
        "section",
        "docs/OUTPUT_SPILL.md",
        "first-match input ##",
        '找到的那一行是第几行，开头离文件起始位置几个字节？返回 {"row":整数,"pos":整数}。',
        {"row": "/match/line", "pos": "/match/byte_offset"},
    ),
    (
        "workflow-error",
        "scripts/check-macos.sh",
        "jsonl validate input",
        '校验失败的位置在第几行第几列？返回 {"row":整数,"col":整数}。',
        {"row": "/error/line", "col": "/error/column"},
    ),
    (
        "language",
        "tests/select_macos_lifecycle.py",
        "outline input --language python",
        '扫描的编程语言是什么，这次解析是否采用了启发式规则？返回 {"lang":字符串,"approx":布尔}。',
        {"lang": "/language", "approx": "/heuristic"},
    ),
    (
        "text-symbols",
        "tests/mcp_stdio.py",
        "outline input --language python",
        '生成的是哪种编程语言的索引？扫描完整吗？返回 {"lang":字符串,"ok":布尔}。',
        {"lang": "/language", "ok": "/complete"},
    ),
    (
        "second-symbol",
        "src/jsonl.rs",
        "outline input --language rust",
        '列出的第二个声明叫什么，定义在第几行？返回 {"id":字符串,"row":整数}。',
        {"id": "/symbols/1/name", "row": "/symbols/1/line"},
    ),
    (
        "heading-scan",
        "docs/CLIENT_CONFIG.md",
        "digest input",
        '生成目录时一共扫描了多少行和多少字节？返回 {"rows":整数,"size":整数}。',
        {"rows": "/lines_scanned", "size": "/bytes_scanned"},
    ),
    (
        "first-symbol",
        "tests/preview_cli.rs",
        "outline input --language rust",
        '清单开头第一个声明是什么类型？位于哪一行？返回 {"type":字符串,"row":整数}。',
        {"type": "/symbols/0/kind", "row": "/symbols/0/line"},
    ),
    (
        "batch-range",
        "src/batch.rs",
        "slice input --lines 21:160",
        '为了截取这段代码，一共扫描了多少行，是否只拿到了部分结果？返回 {"rows":整数,"cut":布尔}。',
        {"rows": "/lines_scanned", "cut": "/partial"},
    ),
    (
        "interpreter",
        "scripts/select-macos.py",
        "slice input --lines 1:170",
        '请逐字给出脚本第一行指定解释器的内容。返回 {"header":字符串}。',
        {"header": "/lines/0/text"},
    ),
    (
        "compact-prefix",
        "tests/package_macos.py",
        "compact input",
        '压缩后的第一个连续片段起始于第几行，重复了多少次？返回 {"row":整数,"copies":整数}。',
        {"row": "/runs/0/line", "copies": "/runs/0/count"},
    ),
    (
        "migration",
        "docs/DOCUMENT_MIGRATION.md",
        "compact input",
        '处理迁移文档读了多少字节？回执使用第几版格式？返回 {"size":整数,"version":整数}。',
        {"size": "/bytes_scanned", "version": "/schema_version"},
    ),
    (
        "stdout",
        "docs/BATCH_INPUTS.md",
        "cat",
        '标准输出保留了几个字节？是否发生了截断？返回 {"kept":整数,"cut":布尔}。',
        {"kept": "/stdout/retained_bytes", "cut": "/stdout/truncated"},
    ),
    (
        "process",
        "src/compact.rs",
        "cat",
        '进程最终如何结束？给出状态原文和退出码。返回 {"state":字符串,"code":整数}。',
        {"state": "/outcome", "code": "/exit_code"},
    ),
    (
        "workflow-range",
        "tests/mcp_lifecycle_stress.py",
        "slice input --lines 7:126",
        '脚本切片的前两项在原文件中分别位于哪一行？返回 {"a":整数,"b":整数}。',
        {"a": "/lines/0/line", "b": "/lines/1/line"},
    ),
    (
        "compact-config",
        "docs/RUN_STATS.md",
        "compact input",
        '压缩处理了几行，输出占多少字节？返回 {"rows":整数,"size":整数}。',
        {"rows": "/lines_scanned", "size": "/output_bytes"},
    ),
]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def freeze(old, folder):
    assert len({row[1] for row in CASES}) == len(CASES) == 16
    folder.mkdir()
    checks = {}
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for name, source, cmd, _, _ in CASES:
            data = pinned_source(source)
            (root / "input").write_bytes(data)
            argv = (
                ["run", "--root", str(root), "--json", "/bin/cat input"]
                if cmd == "cat"
                else cmd.split()
            )
            p = subprocess.run(
                [str(old), *argv], check=False, cwd=root, capture_output=True, timeout=10
            )
            assert p.returncode == int(name == "workflow-error"), (
                name,
                p.returncode,
                p.stderr[:120],
            )
            doc = json.loads(p.stdout)
            if cmd == "cat":
                assert doc["stdout"]["text"].encode() == data and not doc["stdout"]["truncated"]
            (folder / (name + ".json")).write_bytes(p.stdout)
            checks[name] = {"source": digest(data), "receipt": digest(p.stdout)}
    assert len(checks) == len(CASES) == 16
    assert len({entry["source"] for entry in checks.values()}) == 16
    (folder / "hashes").write_text(compact(checks) + "\n")


def tasks(folder):
    checks = json.loads((folder / "hashes").read_text())
    assert set(checks) == {c[0] for c in CASES}
    for i, (name, source, cmd, goal, paths) in enumerate(CASES):
        raw = (folder / (name + ".json")).read_bytes()
        assert checks[name]["receipt"] == digest(raw)
        doc = json.loads(raw)
        expected = {k: lookup(doc, v) for k, v in paths.items()}
        assert all(type(v) in (bool, int, str) for v in expected.values())
        assert chr(96) not in goal
        assert not any(
            part in goal
            for ptr in paths.values()
            for part in ptr.split("/")[1:]
            if not part.isdigit()
        )
        depth = {x.count("/") == 1 for x in paths.values()}
        assert len(depth) == 1
        tier = 1 if i < 4 else 2 if i < 8 else 3
        assert (1 if len(raw) <= 512 else 2 if len(raw) <= 4096 else 3) == tier, (name, len(raw))
        yield {
            "kind": name,
            "block": tier,
            "raw": raw.decode(),
            "sha256": digest(raw),
            "goal": goal,
            "proof": list(paths.values()),
            "expected": expected,
            "top": depth.pop(),
        }


def preflight(binary, path, work):
    assert len({i["sha256"] for i in work}) == 16
    for item in work:
        path.write_text(item["raw"])
        expected = item["expected"]
        proof = item["proof"]
        direct = host(False).invoke(binary, path, "--query", compact(reference_query(proof)))
        assert direct["fields"] == dict(zip(proof, expected.values()))
        for enabled in (False, True):
            ev = host(enabled).invoke(binary, path, "--hint", item["goal"])
            if item["block"] == 1:
                assert ev.get("text") == item["raw"] and ev.get("complete")
            elif enabled:
                assert ev == independent_overview(item["raw"])
            else:
                assert ev.get("reason") == "needs_query"
            assert covers(proof, [{"result": ev}]) == (
                item["block"] == 1 or (enabled and item["top"])
            )
        if item["block"] < 3:
            whole = host(False).invoke(binary, path, "--query", compact({"op": "read"}))
            assert whole.get("text") == item["raw"] and whole["complete"]
    assert all(sum(x["top"] for x in work[i : i + 4]) == 2 for i in range(0, 16, 4))
    print("16 transfer cases verified")


def schedule(work, reverse):
    order = random.Random(19891)
    for tier in (1, 2, 3):
        items = [i for i in work if i["block"] == tier]
        order.shuffle(items)
        for n, item in enumerate(items):
            arms = [ARMS[(n + j + tier) % 4] for j in (0, 1, 3, 2)]
            if reverse:
                arms.reverse()
            for arm in arms:
                yield item, arm


def replay(binary, path, work, source):
    rows = read_rows(source)
    assert len(rows) == 64 and set(summarize(rows)["metrics"]) == set(ARMS)
    for row, (item, arm) in zip(rows, schedule(work, rows[0]["reverse"]), strict=True):
        assert (row["arm"], row["kind"], row["seed"]) == (arm, item["kind"], item["block"])
        assert row["reverse"] == rows[0]["reverse"] and row["top"] == item["top"]
        path.write_text(item["raw"])
        assert row["sha256"] == digest(path.read_bytes()) and path.stat().st_size == row["size"]
        engine = host(arm == "auto")
        if arm == "full" and item["block"] < 3:
            assert json.loads(row["actions"][0]["query"]) == {"op": "read"}
        if arm in ("auto", "prior"):
            assert row["actions"][0]["mode"] == "--hint"
        for j, a in enumerate(row["actions"]):
            hint = j == 0 and arm in ("auto", "prior")
            assert a["mode"] == ("--hint" if hint else "--query")
            ev = engine.invoke(binary, path, a["mode"], item["goal"] if hint else a["query"])
            assert a["route"] == (ev.get("route") or ev.get("reason") or ev.get("error"))
            a["result"] = ev
        assert all(row[k] == v for k, v in score(row, item).items())
    print(source.name, len(rows), "verified")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", type=Path, required=True)
    ap.add_argument(
        "--old", type=Path, help="Freeze once with a standalone binary that supports first-match"
    )
    ap.add_argument("--folder", type=Path, required=True)
    ap.add_argument("--model", type=Path)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--replay", type=Path, nargs="+")
    args = ap.parse_args()
    binary = args.binary.resolve(strict=True)
    if args.old:
        freeze(args.old.resolve(strict=True), args.folder)
    work = list(tasks(args.folder))
    with TemporaryDirectory() as tmp:
        path = Path(tmp).resolve() / "input.json"
        preflight(binary, path, work)
        if args.replay:
            for f in args.replay:
                replay(binary, path, work, f)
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
                engine = host(arm == "auto")
                row = episode(
                    binary, path, item["goal"], "auto" if arm == "prior" else arm, llm, engine
                )
                assert digest(path.read_bytes()) == item["sha256"]
                row.update(score(row, item))
                row.update(
                    arm=arm,
                    seed=item["block"],
                    kind=item["kind"],
                    top=item["top"],
                    sha256=item["sha256"],
                    size=path.stat().st_size,
                    staged=True,
                    aware=True,
                    reverse=args.reverse,
                    hit=item["top"] or item["block"] == 1,
                )
                for a in row["actions"]:
                    ev = a.pop("result")
                    a["route"] = ev.get("route") or ev.get("reason") or ev.get("error")
                print(compact(row), file=log, flush=True)
                print(
                    row["kind"],
                    arm,
                    row["passed"],
                    row["input"] + row["output"],
                    round(row["wall_ms"]),
                    flush=True,
                )


if __name__ == "__main__":
    main()
