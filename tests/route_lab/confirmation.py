"""Frozen three-policy confirmation, including an unseen file cohort.

Use the same extracted binary for every arm. Every task occupies each
position once across three orders. Keep the first arm fixed and swap the other two for the second model.
"""

import argparse
import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory

import artifacts
import heldout
import receipts
import transfer
from engineering import episode, reference_query
from fixtures import compact
from focus_study import LoggedHost
from overview_study import score
from sample_study import independent
from summary import read_rows, summarize
from transcript import RecordTurns, ReplayTurns, fingerprint, check_turns

ARMS = ("manual", "full", "auto")
SETS = ("project", "receipts", "transfer", "heldout")


def workload(opts):
    groups = [
        artifacts.tasks(opts.base.resolve()),
        receipts.tasks(opts.receipts),
        transfer.tasks(opts.folder),
        heldout.tasks(opts.heldout),
    ]
    items = []
    for block, group in enumerate(groups, 1):
        for item in group:
            item["block"] = block
            if block == 3:
                item["ext"] = "json"
            item["sha256"] = heldout.sha(item["raw"].encode())
            # Same normalization as the original project comparison.
            item["expected"] = {
                k: (int(v) if type(v) is float and v.is_integer() else v)
                for k, v in item["expected"].items()
            }
            items.append(item)
    assert [sum(i["block"] == b for i in items) for b in range(1, 5)] == [24, 24, 16, 16]
    assert len({(i["block"], i["kind"]) for i in items}) == 80
    original = {i["sha256"] for i in items if i["block"] < 4}
    fresh = {i["sha256"] for i in items if i["block"] == 4}
    assert len(fresh) == 16 and original.isdisjoint(fresh)
    return items


def write_input(root, item):
    path = root / ("input." + item["ext"])
    path.write_text(item["raw"])
    assert heldout.sha(path.read_bytes()) == item["sha256"]
    return path


def precheck(binary, root, work):
    for item in work:
        path = write_input(root, item)
        host = LoggedHost("auto")
        ev = host.invoke(binary, path, "--hint", item["goal"])
        reference = host.base.invoke(
            binary, path, "--query", compact(reference_query(item["proof"]))
        )
        assert reference.get("complete") is True, item["kind"]
        if ev.get("reason") == "needs_query":
            continue
        if host.trace:
            assert ev["route"] == "project"
            for ptr, val in ev["fields"].items():
                assert receipts.lookup(json.loads(item["raw"]), ptr) == val
        elif ev.get("route") == "sample":
            assert ev == independent(item["raw"])
        elif ev.get("route") == "inline":
            assert ev["text"] == item["raw"]
        else:
            assert ev == reference, item["kind"]
    print("80 questions and independent references checked, 16 new unique receipt hashes")


def schedule(work, order, mirror):
    # The three rotations balance arm positions. Alternate orientation
    # equally often within each even-sized set. Shuffle the tasks as well.
    keyed = list(enumerate(work))
    random.Random((1831, 9377, 65011)[order - 1]).shuffle(keyed)
    for idx, item in keyed:
        direction = -1 if (idx + mirror) % 2 else 1
        for j in range(3):
            yield item, ARMS[(idx + order - 1 + direction * j) % 3]


def replay(binary, root, work, source, *, replay_9435f7f=False):
    from fair_host import evaluate

    rows = read_rows(source)
    assert len(rows) == 240 and set(summarize(rows)["metrics"]) == set(ARMS)
    first = rows[0]
    assert first["order"] in (1, 2, 3) and type(first["mirror"]) is bool
    supplementary = {
        a: dict(original=0, stronger=0, recorded_proof=0, current_proof=0) for a in ARMS
    }
    for row, (item, arm) in zip(rows, schedule(work, first["order"], first["mirror"]), strict=True):
        assert (row["mirror"], row["order"]) == (first["mirror"], first["order"])
        assert (row["arm"], row["seed"], row["kind"]) == (arm, item["block"], item["kind"])
        path = write_input(root, item)
        assert item["sha256"] == row["sha256"] and row["size"] == path.stat().st_size
        active = LoggedHost(arm)
        if arm == "auto":
            assert row["actions"][0]["mode"] == "--hint"
        if arm == "full" and row["size"] <= 4096:
            assert row["actions"][0]["query"] == compact({"op": "read"})
        transcript = ReplayTurns(row["turns"])
        rebuilt = episode(binary, path, item["goal"], arm, transcript, active)
        check_turns(row, rebuilt, transcript)
        assert active.trace == row["extra_read"]
        recorded = score(row, item, replay_9435f7f=replay_9435f7f)
        assert all(row[k] == v for k, v in recorded.items())
        # Report the later relationship checks separately. Keep the locked
        # scores intact, including failures with and without evidence.
        check = evaluate(item, row)
        counts = supplementary[arm]
        counts["original"] += row["passed"]
        counts["stronger"] += check["passed"]
        counts["recorded_proof"] += row["proof"]
        counts["current_proof"] += check["proof"]
        assert row["wall_ms"] + 0.02 >= row["tool_ms"] + row["model_ms"]
        assert heldout.sha(path.read_bytes()) == row["sha256"]
    print(source.name, len(rows), "verified")
    print("Supplementary evidence checks", compact(supplementary))


def main():
    ap = argparse.ArgumentParser()
    for key in ("binary", "receipts", "folder", "heldout"):
        ap.add_argument("--" + key, type=Path, required=True)
    ap.add_argument(
        "--old", type=Path, help="Freeze the extra 16 inputs once from the original binary."
    )
    ap.add_argument("--base", type=Path, default=Path("."))
    ap.add_argument("--model", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--order", type=int, choices=[1, 2, 3], default=1)
    ap.add_argument("--mirror", action="store_true")
    ap.add_argument("--replay", type=Path, nargs="+")
    ap.add_argument(
        "--replay-9435f7f",
        action="store_true",
        help="Verify the original line-based grades from 9435f7f and print the current checks.",
    )
    opts = ap.parse_args()
    if opts.replay_9435f7f and (not opts.replay or opts.model or opts.out):
        ap.error("--replay-9435f7f is only for replaying logs from that revision")
    binary = opts.binary.resolve(strict=True)
    if opts.old:
        heldout.freeze(opts.old.resolve(strict=True), opts.heldout)
    work = workload(opts)
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        precheck(binary, root, work)
        if opts.replay:
            for source in opts.replay:
                replay(binary, root, work, source, replay_9435f7f=opts.replay_9435f7f)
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
            for item, arm in schedule(work, opts.order, opts.mirror):
                path = write_input(root, item)
                active = LoggedHost(arm)
                row = episode(binary, path, item["goal"], arm, RecordTurns(llm), active)
                assert heldout.sha(path.read_bytes()) == item["sha256"]
                row.update(score(row, item))
                row.update(
                    seed=item["block"],
                    kind=item["kind"],
                    sha256=item["sha256"],
                    size=path.stat().st_size,
                    staged=True,
                    aware=True,
                    order=opts.order,
                    mirror=opts.mirror,
                    extra_read=active.trace,
                )
                for action in row["actions"]:
                    ev = action.pop("result")
                    action["evidence_sha256"] = fingerprint(ev)
                    action["route"] = ev.get("route") or ev.get("reason") or ev.get("error")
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
