"""Cross size/task prefetch with two presentations. Every turn must be bare JSON."""

import argparse
import json
import random
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

import confirmation_inputs
import controlled
import fresh_inputs
import route_brief
import transfer_inputs
import window_host
from bench import parse
from fixtures import compact
from receipts import lookup
from transcript import RecordTurns, fingerprint

ARMS = ("size", "task", "size_brief", "task_brief")
SEEDS = (3181, 10037, 6257, 8269)
BANKS = {
    "fresh": fresh_inputs.BANK,
    "transfer": transfer_inputs.BANK,
    "confirmation": confirmation_inputs.BANK,
}


class Comparison(window_host.Comparison):
    count_from_one = True

    def __init__(self, arm):
        if arm not in ARMS:
            raise ValueError("unknown arm")
        super().__init__("auto" if arm.startswith("task") else "static")
        self.brief = arm.endswith("_brief")

    def unwrap(self, text):
        return text

    def menu(self, path, goal):
        return route_brief.menu() if self.brief else super().menu(path, goal)

    def present(self, receipt):
        if not self.brief:
            return super().present(receipt)
        shown = route_brief.present(self.base, receipt)
        if shown is not None:
            return f"还可查{self.left}次。\n" + shown
        return None


def schedule(work, order, mirror):
    """Williams design: each policy occupies each position once per task."""
    if order not in range(1, 5):
        raise ValueError("use orders 1..4")
    indexed = list(enumerate(work))
    random.Random(SEEDS[order - 1]).shuffle(indexed)
    for index, item in indexed:
        shift = (index + order - 1) % 4
        for step in (0, 1, 3, 2):
            yield item, ARMS[(shift + (-step if mirror else step)) % 4]


def workload(name, folder):
    tasks = [dict(item, ext="json") for item in BANKS[name].tasks(folder)]
    n = 24 if name == "fresh" else 18
    assert len(tasks) == len({x["sha256"] for x in tasks}) == n
    assert len({x["kind"] for x in tasks}) == n
    assert Counter(t["block"] for t in tasks) == {i: n // 6 for i in range(1, 7)}
    for task in tasks:
        assert task["sha256"] == sha256(task["raw"].encode()).hexdigest()
        assert task["requires_last"] is (task["block"] in (1, 2))
        doc = json.loads(task["raw"])
        fields = [lookup(doc, p) for p in task["proof"]]
        assert fingerprint(fields) == fingerprint(list(task["expected"].values()))
    return tasks


def protocol(name):
    return SimpleNamespace(
        __name__=name + "_strict",
        ARMS=ARMS,
        schedule=schedule,
        Comparison=Comparison,
    )


def preflight(work, binary, root):
    for item in work:
        goal = item["goal"]
        path = controlled.confirmation.write_input(root, item)
        for arm in ARMS[:2]:
            normal, brief = Comparison(arm), Comparison(arm + "_brief")
            first = normal.invoke(binary, path, "--hint", goal)
            same = brief.invoke(binary, path, "--hint", goal)
            assert first == same and normal.operations == brief.operations
            assert normal.selection == brief.selection
            assert normal.left == brief.left == 1
            if first.get("complete") is True:
                assert normal.present(first) and brief.present(first)
                op = normal.selection["op"]
                if arm == "size":
                    assert op == ("read" if path.stat().st_size <= 512 else "window")
                req = {"op": op}
                if op == "pick":
                    req["take"] = normal.selection["take"]
                for peer in ARMS:
                    assert Comparison(peer).invoke(binary, path, "--query", compact(req)) == first
            else:
                assert normal.present(first) is None and brief.present(first) is None


def run_model(opts, work, binary, root, suite):
    from prefix import PrefixModel

    loading = perf_counter()
    llm = PrefixModel(opts.model.resolve(strict=True), json_object=True)
    loaded = perf_counter()
    for n in (1, 220, 30):
        llm.run([{"role": "user", "content": "仅回复 OK。" + "历史值=8。" * n}], 16)
    print("load_s", round(loaded - loading, 3), "warmup_s", round(perf_counter() - loaded, 3))
    with opts.out.open("x") as log:
        for item, arm in schedule(work, opts.order, opts.mirror):
            row = controlled.run(
                suite, binary, root, item, arm, opts.order, opts.mirror, RecordTurns(llm)
            )
            for a in row["actions"]:
                ev = a.pop("result")
                a["route"] = ev.get("route") or ev.get("reason") or ev.get("error")
                a["evidence_sha256"] = fingerprint(ev)
            row["decoder"] = "json-object"
            for turn in row["turns"]:
                assert not turn["unwrapped"]
                assert turn["object"] == (parse(turn["reply"]) is not None)
            assert row["strict_passed"] == row["passed"]
            print(compact(row), file=log, flush=True)
            print(
                item["kind"], arm, row["strict_passed"], row["input"] + row["output"], flush=True
            )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bank", choices=BANKS, required=True)
    ap.add_argument("--folder", type=Path, required=True)
    ap.add_argument("--binary", type=Path, required=True)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--freeze-from", type=Path, help="read pinned Git blobs into a new folder")
    mode.add_argument("--model", type=Path)
    mode.add_argument("--replay", type=Path, nargs="+")
    ap.add_argument("--order", type=int, choices=range(1, 5), default=1)
    ap.add_argument("--mirror", action="store_true")
    ap.add_argument("--out", type=Path)
    opts = ap.parse_args()
    if not __debug__ or bool(opts.model) != bool(opts.out):
        ap.error("enable assertions and supply --model and --out together for inference")
    binary = opts.binary.resolve(strict=True)
    if opts.freeze_from:
        BANKS[opts.bank].freeze(binary, opts.folder, repo=opts.freeze_from.resolve())
    work = workload(opts.bank, opts.folder)
    suite = protocol(opts.bank)
    controlled.balanced(suite, work)
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        preflight(work, binary, root)
        print("verified", opts.bank, len(work), BANKS[opts.bank].manifest_sha256)
        if opts.replay:
            for source in opts.replay:
                controlled.replay(suite, binary, root, work, source, require_object=True)
        if opts.model:
            run_model(opts, work, binary, root, suite)


if __name__ == "__main__":
    main()
