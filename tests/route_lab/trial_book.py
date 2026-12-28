"""Read or build the numeric trial ledger. No model, Git checkout or network needed."""

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from astra_session import validate
from bench import parse

DOCS = Path(__file__).resolve().parents[2] / "docs"
COLS = [
    "study",
    "bank",
    "model",
    "order",
    "step",
    "arm",
    "cases",
    "bare",
    "correct",
    "evidence",
    "passed",
    "input",
    "cached",
    "output",
    "reasoning",
    "wall_us",
    "reads",
    "events",
    "choices",
    "abstain",
    "fallback",
    "source_match",
]
SMALL, MEDIUM, ASTRA = "1.5B", "4B", "gpt-6-astra"
LOCAL = ("size", "task", "size_brief", "task_brief")
COPY = ("task", "matched", "literal", "reference")
CONFIRM = ("size", "task", "literal", "reference")
SOURCE = ("model", "whole", "task")
FINAL = ("model", "task", "adaptive")
PACKETS = ("solo", "size", "task")
CROSSED = ("solo", "size_solo", "size", "task")
SINGLES = {"solo", "size_solo"}


@dataclass(frozen=True)
class Run:
    study: str
    bank: str
    model: str
    order: int
    size: int
    arms: tuple
    file: str

    @property
    def key(self):
        return self.study, self.bank, self.model, self.order

    @property
    def joint(self):
        return self.study in ("packets", "warm")

    @property
    def width(self):
        if self.joint:
            return sum(3 if arm in SINGLES else 1 for arm in self.arms)
        return len(self.arms)

    @property
    def sessions(self):
        return self.width * (self.size // 3 if self.joint else self.size)


def design():
    for bank, n in (("remind", 80), ("check", 24), ("public", 24)):
        arms = ("static" if bank == "public" else "manual", "auto")
        yield Run("greedy", bank, SMALL, 2, n, arms, f"repeat-{bank}-2.jsonl")
        for order in (1, 2):
            yield Run("object", bank, SMALL, order, n, arms, f"decoder-{bank}-{order}.jsonl")
    for bank, n in (("public", 24), ("fresh", 24), ("transfer", 18)):
        for order in (1, 2):
            yield Run(
                "cue", bank, SMALL, order, n, ("object", "lead"), f"lead-{bank}-{order}.jsonl"
            )
    for bank, n in (("fresh", 24), ("transfer", 18)):
        for model, local in ((SMALL, "small"), (MEDIUM, "model")):
            for i in range(1, 5):
                yield Run("strict", bank, model, i, n, LOCAL, f"strict-{bank}-{local}-{i}.jsonl")
            for i in (1, 2):
                yield Run("copy", bank, model, i, n, COPY, f"copy-{bank}-{local}-{i}.jsonl")
        for i in (1, 2):
            yield Run("packets", bank, ASTRA, i, n, PACKETS, f"packet-{bank}-{i}.jsonl")
    for i in (1, 2):
        yield Run(
            "packets", "confirmation", ASTRA, i, 18, CROSSED, f"packet-confirmation-{i}.jsonl"
        )
        yield Run(
            "warm", "confirmation", ASTRA, i, 18, ("solo", "task"), f"warm-confirmation-{i}.jsonl"
        )
    for model, local in ((SMALL, "small"), (MEDIUM, "model")):
        for i in range(1, 5):
            yield Run(
                "copy",
                "confirmation",
                model,
                i,
                18,
                CONFIRM,
                f"copy-confirmation-{local}-{i}.jsonl",
            )
    for model, local in ((SMALL, "small"), (MEDIUM, "model")):
        for i in (1, 2, 3):
            yield Run(
                "guard",
                "confirmation",
                model,
                i,
                18,
                ("size", "task", "guarded"),
                f"guard-confirmation-{local}-{i}.jsonl",
            )
    for bank in ("engineering", "evaluation", "validation"):
        prefix, labels = ("verify", FINAL) if bank == "validation" else ("gpt", SOURCE)
        for i in range(1, 4):
            yield Run("source", bank, ASTRA, i, 12, labels, f"{prefix}-{bank}-{i}.jsonl")
    for i in range(1, 4):
        yield Run("source", "review", ASTRA, i, 9, SOURCE, f"review-review-{i}.jsonl")
        yield Run(
            "source", "mixed", ASTRA, i, 12, ("model", "whole", "auto"), f"auto-mixed-{i}.jsonl"
        )
        for bank, n in (("recheck", 9), ("unseen", 6)):
            yield Run(
                "source",
                bank,
                ASTRA,
                i,
                n,
                ("model", "whole", "joined"),
                f"joined-{bank}-{i}.jsonl",
            )
        yield Run(
            "source",
            "symbols",
            ASTRA,
            i,
            9,
            ("model", "adaptive", "symbol"),
            f"symbol-symbols-{i}.jsonl",
        )


def bits(values):
    assert values and all(type(x) is bool for x in values)
    return "".join("1" if x else "0" for x in values)


def local_reuse(turns):
    """An exact shared prefix is bounded by both adjacent turns."""
    assert turns
    available = reused = 0
    for turn in turns:
        assert all(type(turn[k]) is int for k in ("input", "output", "prefilled", "reused"))
        assert 0 <= turn["reused"] <= available
        assert turn["prefilled"] > 0 and turn["output"] > 0
        assert turn["input"] == turn["reused"] + turn["prefilled"]
        available = turn["input"] + turn["output"]
        reused += turn["reused"]
    return reused


def sample(run, step, r):
    """Translate private transcripts into a per-session numeric record."""
    choices = abstain = fallback = 0
    source_match = "-"
    if run.model != ASTRA:
        suite = {
            "remind": "reminder_fair_host",
            "check": "reminder_independent_host",
            "public": "public_host",
        }.get(run.bank, run.bank + ("_strict" if run.study in ("strict", "cue") else ""))
        assert r["suite"] == suite
        if run.study == "greedy":
            assert r["passed"] is (r["correct"] and r["proof"])
        if run.study not in ("copy", "guard"):
            assert r.get("decoder") == (None if run.study == "greedy" else "json-object")
        turns = r["turns"]
        arm = r["arm"]
        assert r["order"] == run.order and r["mirror"] is (run.model == SMALL)
        cases = [str(r["seed"]) + "-" + r["kind"]]
        if run.study == "cue":
            assert all((t.get("lead_tokens", 0) > 0) == (arm == "lead") for t in turns)
        valid = all(parse(t["reply"]) is not None for t in turns)
        assert valid == all(t["object"] and not t["unwrapped"] for t in turns)
        cached = local_reuse(turns)
        reasoning = 0
        assert sum(t["input"] for t in turns) == r["input"]
        assert sum(t["output"] for t in turns) == r["output"]
        assert r["wall_ms"] + 0.02 >= r["model_ms"] + r["tool_ms"]
        reads = len(r["native_calls"] if "native_calls" in r else r["reads"])
        events = len(turns)
        if run.study in ("copy", "guard"):
            fallback = int(r["encoding_failed"])
            if r["constrained"]:
                choices = r["choices"]
                abstain = int(r["abstained"])
                if arm == "reference":
                    assert type(r["source_correct"]) is bool
                    source_match = str(int(r["source_correct"]))
        grades = [r]
    else:
        trace = r["trace"]
        assert trace["isolated"] is True and trace["status"] == "completed"
        assert trace["model"] == ASTRA and trace["provider"] == "openai"
        assert trace["settings"][-1] == [ASTRA, "low"]
        if run.study == "warm":
            assert trace["unsubscribed"] is True and trace["client_index"] == step
        else:
            assert trace["process_exit"] == 0
        assert r["key"][:2] == [run.bank, run.order]
        if run.study == "source":
            cases, arm, grades = [r["key"][2]], r["key"][3], [r]
            reads = len(r["calls"])
        else:
            arm, cases, grades = r["key"][3], r["key"][4], r["grades"]
            assert cases == [x["kind"] for x in grades]
            reads = len(cases) + len(r["calls"])
        valid, cached, reasoning = r["bare"], r["cached"], r["reasoning"]
        updates = trace["usage"]
        events = len(updates)
        last = validate(trace)
        assert r["input"] + r["output"] == last["totalTokens"] == r["tokens"]
        for k, count in (
            ("inputTokens", r["input"]),
            ("outputTokens", r["output"]),
            ("cachedInputTokens", cached),
            ("reasoningOutputTokens", reasoning),
        ):
            assert last[k] == count
        assert r["wall_ms"] + 0.01 >= trace["session_ms"] > 0
    values = [
        *run.key,
        step,
        arm,
        "|".join(cases),
        bits([valid] * len(grades)),
        *(bits([g[k] for g in grades]) for k in ("correct", "proof", "strict_passed")),
        r["input"],
        cached,
        r["output"],
        reasoning,
        round(r["wall_ms"] * 1000),
        reads,
        events,
        choices,
        abstain,
        fallback,
        source_match,
    ]
    return dict(zip(COLS, map(str, values), strict=True))


def check_run(run, rows):
    assert rows and len(rows) == run.sessions
    arms = defaultdict(set)
    previous = []
    for j, row in enumerate(rows, 1):
        assert set(row) == set(COLS)
        assert tuple(row[k] for k in COLS[:4]) == tuple(map(str, run.key))
        assert row["step"] == str(j)
        arm, ids = row["arm"], row["cases"].split("|")
        assert arm in run.arms
        n = 3 if run.joint and arm not in SINGLES else 1
        assert len(ids) == len(set(ids)) == n and all(ids)
        assert not arms[arm].intersection(ids)
        arms[arm].update(ids)
        flags = [row[k] for k in ("bare", "correct", "evidence", "passed")]
        assert all(len(v) == n and set(v) <= {"0", "1"} for v in flags)
        assert len(set(row["bare"])) == 1
        for k in COLS[11:-1]:
            assert row[k].isascii() and row[k].isdigit() and str(int(row[k])) == row[k]
        in_budget = run.study != "source" or int(row["reads"]) <= 4
        for bare, correct, evidence, passed in zip(*flags, strict=True):
            assert (passed == "1") == (bare == correct == evidence == "1" and in_budget)
        if run.model != ASTRA:
            assert 0 <= int(row["reads"]) <= 2 and int(row["events"]) <= 3
            assert int(row["reasoning"]) == 0
            assert int(row["input"]) - int(row["cached"]) >= int(row["events"])
            assert int(row["output"]) >= int(row["events"])
            if row["events"] == "1":
                assert row["cached"] == "0"
        if run.joint:
            assert int(row["reads"]) >= n
        assert int(row["input"]) > 0 and 0 <= int(row["cached"]) <= int(row["input"])
        assert int(row["output"]) > 0 and 0 <= int(row["reasoning"]) <= int(row["output"])
        assert int(row["wall_us"]) > 0 and int(row["events"]) >= 1
        assert not int(row["choices"]) or (
            run.study in ("copy", "guard")
            and arm in ("literal", "reference", "guarded")
            and 1 <= int(row["choices"]) <= 255
        )
        assert row["abstain"] in ("0", "1") and row["fallback"] in ("0", "1")
        if row["abstain"] == "1":
            assert int(row["choices"]) and row["passed"] == "0"
        if row["fallback"] == "1":
            assert (
                run.study in ("copy", "guard")
                and arm in ("literal", "reference", "guarded")
                and row["choices"] == "0"
            )
        if arm == "reference" and int(row["choices"]):
            assert row["source_match"] in ("0", "1")
            if row["source_match"] == "0":
                assert row["evidence"] == "0"
        else:
            assert row["source_match"] == "-"
        if not run.joint:
            previous.append((row["cases"], arm))
            if len(previous) == len(run.arms):
                assert len({x[0] for x in previous}) == 1
                assert {x[1] for x in previous} == set(run.arms)
                previous = []
    assert set(arms) == set(run.arms)
    ids = arms[run.arms[0]]
    assert len(ids) == run.size and all(group == ids for group in arms.values())
    if run.bank == "symbols":
        # Uniqueness per arm above makes this exactly one regression per policy.
        assert "lookup-streams" in ids
    return ids


def check_rotations(runs):
    """A complete rotation balances positions and, for four arms, predecessors."""
    slots, adjacent = defaultdict(Counter), defaultdict(Counter)
    width = len(runs)
    for records in runs:
        for j, row in enumerate(records):
            case, arm = row["cases"], row["arm"]
            slots[case, arm][j % width] += 1
            if width == 4 and j % width:
                adjacent[case][records[j - 1]["arm"], arm] += 1
    for places in slots.values():
        assert len(places) == width and set(places.values()) == {1}
    for pairs in adjacent.values():
        assert len(pairs) == width * (width - 1) and set(pairs.values()) == {1}


def check(rows, *, complete=True):
    specs = {run.key: run for run in design()}
    grouped = defaultdict(list)
    for row in rows:
        group = row["study"], row["bank"], row["model"], int(row["order"])
        grouped[group].append(row)
    if complete:
        assert grouped.keys() == specs.keys()
    assert grouped and grouped.keys() <= specs.keys()
    banks = {}
    blocks, triples, mirrored = {}, {}, {}
    for key, records in grouped.items():
        run = specs[key]
        ids = check_run(run, records)
        if run.study in ("greedy", "warm"):
            # Warm filters the cold schedule. The greedy repeat keeps all of order 2.
            control = "object" if run.study == "greedy" else "packets"
            other = grouped.get((control, *key[1:]))
            if other is not None:
                assert [(r["arm"], r["cases"]) for r in records] == [
                    (r["arm"], r["cases"]) for r in other if r["arm"] in run.arms
                ]
        if run.bank in ("fresh", "transfer", "confirmation") and run.model != ASTRA:
            for v in ids:
                block, kind = v.split("-", 1)
                assert block.isascii() and block.isdigit() and kind
                assert block == blocks.setdefault((run.bank, kind), block)
            ids = {v.split("-", 1)[1] for v in ids}
            assert len(ids) == run.size
        if run.study == "copy" and run.bank != "confirmation":
            for j in range(0, len(records), 4):
                group = records[j : j + 4]
                tags = tuple(x["arm"] for x in group)
                if run.order == 2:
                    tags = tags[::-1]
                ident = (*key[:3], group[0]["cases"])
                assert tags == mirrored.setdefault(ident, tags)
        if run.joint:
            for j in range(0, len(records), run.width):
                group = records[j : j + run.width]
                for which in SINGLES.intersection(run.arms):
                    slots_used = [i for i, x in enumerate(group) if x["arm"] == which]
                    assert len(slots_used) == 3 and slots_used[-1] == slots_used[0] + 2
                solo = [x["cases"] for x in group if x["arm"] == "solo"]
                if "size_solo" in run.arms:
                    assert solo == [x["cases"] for x in group if x["arm"] == "size_solo"]
                if run.order == 2:
                    solo = solo[::-1]
                assert len(solo) == 3
                grouped_rows = [x for x in group if x["arm"] not in SINGLES]
                assert {x["arm"] for x in grouped_rows} == set(run.arms) - SINGLES
                assert all(x["cases"].split("|") == solo for x in grouped_rows)
                for case in solo:
                    assert solo == triples.setdefault((run.bank, case), solo)
                tags = tuple(x["arm"] for x in group)
                if run.order == 2:
                    tags = tags[::-1]
                ident = (*key[:3], tuple(solo))
                assert tags == mirrored.setdefault(ident, tags)
        assert ids == banks.setdefault(run.bank, ids)
    for key in grouped:
        run = specs[key]
        if run.order == 1 and (
            run.study in ("strict", "object", "source", "cue", "guard")
            or (run.study == "copy" and run.bank == "confirmation")
        ):
            # A live ledger may have only some of the orders for this bank and model.
            orders = [(*key[:3], i) for i in range(1, len(run.arms) + 1)]
            if all(order in grouped for order in orders):
                check_rotations([grouped[order] for order in orders])
    return rows


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        data = csv.DictReader(f, delimiter="\t")
        assert data.fieldnames == COLS
        return list(data)


def check_client(meta, rows, seen):
    """Bind the warm timing envelope to distinct new threads across all orders."""
    assert type(meta["process_exit"]) is int and meta["process_exit"] == 0
    assert meta["threads"] == len(rows)
    for key in ("startup_ms", "shutdown_ms", "process_ms"):
        assert type(meta[key]) in (float, int) and 0 <= meta[key] < float("inf")
    total = meta["startup_ms"] + meta["shutdown_ms"] + sum(r["wall_ms"] for r in rows)
    assert total <= meta["process_ms"] + 0.04
    stamps = {r["trace"]["thread_stamp"] for r in rows}
    assert all(
        type(v) is str and len(v) == 64 and all(x in "0123456789abcdef" for x in v) for v in stamps
    )
    assert len(stamps) == len(rows) and stamps.isdisjoint(seen)
    seen.update(stamps)


def build(folder, *, complete=True):
    out = []
    seen = set()
    for run in design():
        src = folder / run.file
        if not complete and not src.exists():
            continue
        raw = src.read_text(encoding="utf-8").removesuffix("\n").split("\n")
        n = run.sessions
        if not complete and len(raw) < n:
            continue
        rows = [json.loads(line) for line in raw]
        if run.study == "warm":
            file = src.with_suffix(".client.json")
            if not complete and not file.exists():
                continue
            meta = json.loads(file.read_bytes())
            assert meta["sha256"] == hashlib.sha256(src.read_bytes()).hexdigest()
            check_client(meta, rows, seen)
        out.extend(sample(run, i, row) for i, row in enumerate(rows, 1))
    return check(out, complete=complete)


def write(rows, dest):
    with dest.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    assert read(dest) == rows


def stats(group):
    def total(k):
        return sum(int(r[k]) for r in group)

    return {
        "sessions": len(group),
        "attempts": sum(len(r["passed"]) for r in group),
        "passed": sum(r["passed"].count("1") for r in group),
        "bare": sum(r["bare"].count("1") for r in group),
        "tokens": total("input") + total("output"),
        "cached": total("cached"),
        "fresh": total("input") + total("output") - total("cached"),
        "seconds": total("wall_us") / 1_000_000,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--record", type=Path, help="private log directory")
    ap.add_argument("--out", type=Path, help="new public TSV")
    ap.add_argument("--check", type=Path, default=DOCS / "routing-trials.tsv")
    args = ap.parse_args()
    if not __debug__ or bool(args.record) != bool(args.out):
        ap.error("enable assertions and provide --record with --out")
    if args.record:
        rows = build(args.record)
        write(rows, args.out)
        path = args.out
    else:
        path = args.check
        rows = check(read(path))
    print("verified", len(rows), "sessions", hashlib.sha256(path.read_bytes()).hexdigest())
    grouped = defaultdict(list)
    for r in rows:
        grouped[tuple(r[k] for k in ("study", "bank", "model", "arm"))].append(r)
    print("study bank model policy sessions attempts strict bare total cached fresh seconds")
    for key, values in sorted(grouped.items()):
        data = stats(values)
        data["seconds"] = round(data["seconds"], 3)
        print(*key, *data.values())


if __name__ == "__main__":
    main()
