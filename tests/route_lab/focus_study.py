"""Measure positional follow-up versus static samples and whole-read-first.

Eight development questions, sixteen more positions on the same receipt
family and two small prior tasks. No graded paths are passed to the host.
"""

import argparse
import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory

import receipts
import transfer
from engineering import covers, episode
from fixtures import compact
from overview_study import score
from route_focus import prefetch
from sample_study import PROBES, engine
from summary import read_rows, summarize

# The two new requests for each of eight source files vary position and wording.
# The final pointer in each pair is used only by the independent verifier.
EXTRA = {
    "workflow-range": [
        ('脚本切片第七项的内容原文是什么？返回 {"s":字符串}。', "s", "/lines/6/text"),
        ('Give the text of the 10th entry. Return {"s":string}.', "s", "/lines/9/text"),
    ],
    "compact-config": [
        ('第五个连续片段开始于哪一行？返回 {"row":整数}。', "row", "/runs/4/line"),
        ('第 12 项一共重复了几次？返回 {"n":整数}。', "n", "/runs/11/count"),
    ],
    "second-symbol": [
        (
            'What is the name of the fourth declaration? Return {"id":string}.',
            "id",
            "/symbols/3/name",
        ),
        ('列出的第七个声明出现在第几行？返回 {"row":整数}。', "row", "/symbols/6/line"),
    ],
    "heading-scan": [
        ('第五个标题的完整内容是什么？返回 {"label":字符串}。', "label", "/headings/4/title"),
        ('Where does the sixth heading appear? Return {"row":integer}.', "row", "/headings/5/line"),
    ],
    "first-symbol": [
        ('清单中第十二个声明的行号是多少？返回 {"row":整数}。', "row", "/symbols/11/line"),
        ('Give the identifier of the 21st symbol. Return {"id":string}.', "id", "/symbols/20/name"),
    ],
    "text-symbols": [
        ('返回第八个声明的类型原文。格式 {"category":字符串}。', "category", "/symbols/7/kind"),
        ('Which line contains the 11th symbol? Return {"row":integer}.', "row", "/symbols/10/line"),
    ],
    "batch-range": [
        ('第十个切片条目对应源文件第几行？返回 {"row":整数}。', "row", "/lines/9/line"),
        ('切片的第二十七项原本在哪一行？返回 {"row":整数}。', "row", "/lines/26/line"),
    ],
    "migration": [
        ('压缩后第七段从原文件第几行开始？返回 {"row":整数}。', "row", "/runs/6/line"),
        (
            'How many copies does the ninth run represent? Return {"n":integer}.',
            "n",
            "/runs/8/count",
        ),
    ],
}
ARMS = ("prior", "full", "auto")


class LoggedHost:
    """Log both native reads, exposing only the final receipt to the model."""

    def __init__(self, arm):
        self.base = engine("auto")
        self.focused = arm == "auto"
        self.trace = None

    def __getattr__(self, name):
        return getattr(self.base, name)

    def invoke(self, binary, path, mode, value):
        if self.focused and mode == "--hint":
            evidence, self.trace = prefetch(self.base, binary, path, value)
            return evidence
        return self.base.invoke(binary, path, mode, value)


def questions(folder, small):
    for src in transfer.tasks(folder):
        kind = src["kind"]
        for key, group in [(1, [PROBES[kind]] if kind in PROBES else []), (2, EXTRA.get(kind, []))]:
            for i, (goal, out, ptr) in enumerate(group):
                answer = receipts.lookup(json.loads(src["raw"]), ptr)
                yield dict(
                    src,
                    block=key,
                    kind=f"{kind}-{i}",
                    goal=goal,
                    proof=[ptr],
                    expected={out: answer},
                )
    for src in receipts.tasks(small):
        if src["kind"] in ("compact-detail", "heading"):
            yield dict(src, block=3, sha256=transfer.digest(src["raw"].encode()))


def preflight(binary, path, work):
    assert [sum(t["block"] == k for t in work) for k in (1, 2, 3)] == [8, 16, 2]
    for item in work:
        path.write_text(item["raw"])
        assert transfer.digest(path.read_bytes()) == item["sha256"]
        prior = LoggedHost("prior").invoke(binary, path, "--hint", item["goal"])
        assert covers(item["proof"], [{"result": prior}]) == (item["block"] == 3)
        active = LoggedHost("auto")
        answer = active.invoke(binary, path, "--hint", item["goal"])
        assert active.trace and active.trace["status"] == "project", item["kind"]
        assert covers(item["proof"], [{"result": answer}])
        selected = answer["fields"]
        assert len(selected) == 1
        ptr = next(iter(selected))
        assert selected[ptr] == receipts.lookup(json.loads(item["raw"]), ptr)
        assert len(compact(answer).encode()) <= 512
    print("26 focused requests checked independently")


def schedule(work, reverse):
    rng = random.Random(72481)
    for group in (1, 2, 3):
        items = [x for x in work if x["block"] == group]
        rng.shuffle(items)
        for index, item in enumerate(items):
            order = [ARMS[(index + group + i) % 3] for i in range(3)]
            for arm in order[::-1] if reverse else order:
                yield item, arm


def replay(binary, path, work, source):
    rows = read_rows(source)
    assert len(rows) == 78 and set(summarize(rows)["metrics"]) == set(ARMS)
    for row, (item, arm) in zip(rows, schedule(work, rows[0]["reverse"]), strict=True):
        assert row["reverse"] == rows[0]["reverse"] and row["arm"] == arm
        assert (row["seed"], row["kind"]) == (item["block"], item["kind"])
        path.write_text(item["raw"])
        assert (
            row["sha256"] == transfer.digest(path.read_bytes())
            and row["size"] == path.stat().st_size
        )
        host = LoggedHost(arm)
        if arm != "full" or row["size"] <= 4096:
            assert row["actions"]
        if arm == "full" and row["size"] <= 4096:
            assert json.loads(row["actions"][0]["query"]) == {"op": "read"}
        for j, a in enumerate(row["actions"]):
            hint = j == 0 and arm != "full"
            assert a["mode"] == ("--hint" if hint else "--query")
            value = item["goal"] if hint else a["query"]
            ev = host.invoke(binary, path, a["mode"], value)
            assert a["route"] == (ev.get("route") or ev.get("reason") or ev.get("error"))
            a["result"] = ev
        assert host.trace == row["extra_read"]
        assert (host.trace is not None) == (arm == "auto")
        assert all(row[k] == v for k, v in score(row, item).items())
    print(source.name, len(rows), "verified")


def main():
    ap = argparse.ArgumentParser()
    for name in ("binary", "folder", "receipts"):
        ap.add_argument("--" + name, type=Path, required=True)
    ap.add_argument("--model", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--replay", type=Path, nargs="+")
    opts = ap.parse_args()
    binary = opts.binary.resolve(strict=True)
    work = list(questions(opts.folder, opts.receipts))
    with TemporaryDirectory() as tmp:
        path = Path(tmp).resolve() / "input.json"
        preflight(binary, path, work)
        if opts.replay:
            for source in opts.replay:
                replay(binary, path, work, source)
            return
        if not opts.model:
            return
        if not opts.out:
            ap.error("--model requires --out")
        from prefix import PrefixModel

        llm = PrefixModel(opts.model.resolve(strict=True))
        for n in (1, 220, 30):
            llm.run([{"role": "user", "content": "仅回复 OK。" + "历史值=8。" * n}], 16)
        with opts.out.open("x") as log:
            for item, arm in schedule(work, opts.reverse):
                path.write_text(item["raw"])
                active = LoggedHost(arm)
                row = episode(
                    binary, path, item["goal"], "full" if arm == "full" else "auto", llm, active
                )
                assert transfer.digest(path.read_bytes()) == item["sha256"]
                row.update(score(row, item))
                row.update(
                    arm=arm,
                    seed=item["block"],
                    kind=item["kind"],
                    sha256=item["sha256"],
                    size=path.stat().st_size,
                    staged=True,
                    aware=True,
                    reverse=opts.reverse,
                    extra_read=active.trace,
                )
                for action in row["actions"]:
                    ev = action.pop("result")
                    action["route"] = ev.get("route") or ev.get("reason") or ev.get("error")
                print(compact(row), file=log, flush=True)
                print(
                    row["seed"],
                    row["kind"],
                    arm,
                    row["passed"],
                    row["input"] + row["output"],
                    round(row["wall_ms"]),
                    flush=True,
                )


if __name__ == "__main__":
    main()
