"""Test an input-side language cue with the same strict output grammar and host.

The cue is a fixed assistant prompt prefix. It is tokenized and charged as input
on every generation. Nothing from the generated stream is stripped or repaired.
"""

import argparse
import random
from pathlib import Path
from tempfile import TemporaryDirectory

import controlled
import public_host
import strict_study
from bench import parse
from fixtures import compact
from summary import read_rows
from transcript import RecordTurns, ReplayTurns, check_turns, fingerprint

ARMS = ("object", "lead")


def schedule(work, order):
    if order not in (1, 2):
        raise ValueError("use orders 1 and 2")
    indices = list(enumerate(work))
    random.Random((9049, 3761)[order - 1]).shuffle(indices)
    for i, item in indices:
        for arm in ARMS if (i + order) % 2 else ARMS[::-1]:
            yield item, arm


def experiment(opts, suite, work, root, *, llm=None, log=None, rows=None):
    if rows is not None:
        assert len(rows) == len(work) * len(ARMS)
    base_arm = "auto" if opts.bank == "public" else "task"
    for j, (item, arm) in enumerate(schedule(work, opts.order)):
        if rows is not None:
            saved = rows[j]
            stream = ReplayTurns(saved["turns"])
        else:
            llm.json_lead = arm == "lead"
            stream = RecordTurns(llm)
        result = controlled.run(suite, opts.binary, root, item, base_arm, opts.order, True, stream)
        result.update(arm=arm, decoder="json-object")
        for turn in result["turns"]:
            assert not turn["unwrapped"] and turn["object"] == (parse(turn["reply"]) is not None)
            if arm == "lead":
                assert 0 < turn["lead_tokens"] < turn["prefilled"]
            else:
                assert "lead_tokens" not in turn
        assert result["strict_passed"] == result["passed"]
        if rows is not None:
            check_turns(saved, result, stream)
            for k in result.keys() - {"actions", "wall_ms", "tool_ms"}:
                assert fingerprint(saved[k]) == fingerprint(result[k]), k
        else:
            for action in result["actions"]:
                ev = action.pop("result")
                action["route"] = ev.get("route") or ev.get("reason") or ev.get("error")
                action["evidence_sha256"] = fingerprint(ev)
            print(compact(result), file=log, flush=True)
            print(
                j + 1, arm, result["strict_passed"], result["input"] + result["output"], flush=True
            )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bank", choices=["public", *strict_study.BANKS], required=True)
    ap.add_argument("--binary", required=True, type=Path)
    ap.add_argument("--folder", required=True, type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--order", type=int, choices=(1, 2), default=1)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--model", type=Path)
    mode.add_argument("--replay", nargs="+", type=Path)
    opts = ap.parse_args()
    if not __debug__ or bool(opts.model) != bool(opts.out):
        ap.error("enable assertions and supply --model together with --out for local runs")
    opts.binary = opts.binary.resolve(strict=True)
    if opts.bank == "public":
        suite = public_host
        work = controlled.workload(suite, opts.folder)
    else:
        suite = strict_study.protocol(opts.bank)
        work = strict_study.workload(opts.bank, opts.folder)
    with TemporaryDirectory() as d:
        root = Path(d).resolve()
        if opts.replay:
            for path in opts.replay:
                rows = read_rows(path)
                opts.order = rows[0]["order"]
                experiment(opts, suite, work, root, rows=rows)
                print("replayed", path.name, len(rows))
        else:
            from prefix import PrefixModel

            lm = PrefixModel(opts.model.resolve(strict=True), json_object=True)
            for n in (1, 220, 30):
                lm.run([{"role": "user", "content": "仅回复 OK。" + "历史值=8。" * n}], 16)
            with opts.out.open("x", encoding="utf-8") as log:
                experiment(opts, suite, work, root, llm=lm, log=log)


if __name__ == "__main__":
    main()
