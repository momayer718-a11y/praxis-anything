"""Paired independent GPT sessions on a pinned public tree. Offline unless --codex."""

import argparse
import json
import random
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

import astra_session
import engineering_cases
import evaluation_cases
import mixed_cases
import symbol_cases
import validation_cases
from bench import parse
from fixtures import compact
from source_view import (
    ARMS,
    LIMIT,
    Reader,
    physical_lines,
    prepare,
    select_adaptive,
    select_symbol,
)
from transcript import fingerprint

BANKS = {
    "engineering": engineering_cases.BANK,
    "evaluation": evaluation_cases.BANK,
    "validation": validation_cases.BANK,
    "symbols": symbol_cases.BANK,
    "mixed": mixed_cases.BANK,
}
SEEDS = (2503, 6197, 9413)
MODEL = "gpt-6-astra"


def load(bank, repo):
    # Verify the pinned Git blobs once outside any measurement. No live working tree.
    module = BANKS[bank]
    raw = module.sources(repo)
    work = module.checked_cases(raw)
    if bank == "symbols":
        assert len(work) == len({item["kind"] for item in work}) == len(raw) == 8
        # One previously seen counterexample travels with the eight new tasks.
        # Keep the two populations separate in the paired report.
        previous = validation_cases.BANK.sources(repo)
        (known,) = (
            q
            for q in validation_cases.BANK.checked_cases(previous)
            if q["kind"] == "lookup-streams"
        )
        assert not set(raw) & set(previous)
        combined = {**raw, **scope(known, previous)}
        assert len(combined) == len({q["kind"] for q in [known, *work]}) == 9
        return [known, *work], {p: data.decode("utf-8") for p, data in combined.items()}
    assert len(work) == len({item["kind"] for item in work}) == 12
    assert Counter(item["kind"].split("-")[0] for item in work) == {
        "lookup": 4,
        "inspect": 4,
        "cross": 4,
    }
    assert len(raw) == sum(len(item["files"]) for item in work) == 16
    return work, {p: blob.decode("utf-8") for p, blob in raw.items()}


def arms_for(bank):
    if bank == "mixed":
        return ("model", "whole", "auto")
    if bank == "symbols":
        return ("model", "adaptive", "symbol")
    return ("model", "task", "adaptive") if bank == "validation" else ARMS


def reader_for(bank, goal, files):
    advanced = select_adaptive if bank in ("validation", "symbols") else None
    named = select_symbol if bank == "symbols" else None
    return Reader(goal, files, adaptive=advanced, symbol=named, auto=bank == "mixed")


def schedule(work, order, bank="engineering"):
    arms = arms_for(bank)
    if order not in (1, 2, 3):
        raise ValueError("use orders 1..3")
    indexed = list(enumerate(work))
    random.Random(SEEDS[order - 1]).shuffle(indexed)
    for i, item in indexed:
        for j in range(3):
            yield item, arms[(i + order - 1 + (j if i % 2 else -j)) % 3]


def scope(item, files):
    return {p: files[p] for p in item["files"]}


def coverage(item, files, calls):
    missing = []
    lines = {path: physical_lines(text) for path, text in files.items()}
    for j, ref in enumerate(item["proof"]):
        path, line = ref["path"], ref["line"]
        assert ref["quote"] in lines[path][line - 1]
        if not any(a <= line <= b for c in calls if c["ok"] for a, b in c["spans"].get(path, [])):
            missing.append(j)
    return missing


def metrics(item, files, calls, trace):
    usage = astra_session.validate(trace)
    assert trace["model"] == MODEL and trace["requested_effort"] == "low"
    assert trace["isolated"] and trace["provider"] == "openai"
    messages = trace["messages"]
    final = [m for m in messages if m["phase"] == "final_answer"]
    answer = parse(final[0]["text"]) if len(final) == 1 else None
    bare = answer is not None and len(messages) == 1
    exact = fingerprint(answer) == fingerprint(item["expected"])
    missing = coverage(item, files, calls)
    return {
        "input": usage["inputTokens"],
        "output": usage["outputTokens"],
        "cached": usage["cachedInputTokens"],
        "reasoning": usage["reasoningOutputTokens"],
        "tokens": usage["totalTokens"],
        "fresh": usage["totalTokens"] - usage["cachedInputTokens"],
        "correct": exact,
        "bare": bare,
        "missing": missing,
        "proof": not missing,
        "strict_passed": bare and exact and not missing and len(calls) <= LIMIT,
        "followups": sum(c["origin"] == "model" for c in calls),
    }


def replay_one(row, item, files, arm):
    reader = reader_for(row["key"][0], item["goal"], scope(item, files))
    prompt, schema = reader.begin(arm)
    assert row["prompt"] == fingerprint([prompt, schema])
    assert row["files"] == fingerprint(reader.files)
    for call in row["calls"]:
        if call["origin"] == "model":
            reader.tool(call["name"], call["args"])
    assert fingerprint(reader.calls) == fingerprint(row["calls"])
    recomputed = metrics(item, files, reader.calls, row["trace"])
    assert fingerprint({k: row[k] for k in recomputed}) == fingerprint(recomputed)
    assert row["wall_ms"] + 0.01 >= row["trace"]["session_ms"] > 0


def attempt(codex, goal, files, arm, bank):
    # No item identifier, category, reference values or proof lines supplied here.
    start = perf_counter()
    reader = reader_for(bank, goal, files)
    prompt, schema = reader.begin(arm)
    selected = perf_counter()
    trace = astra_session.run(codex, prompt, schema, reader.tool, model=MODEL)
    return {
        "wall_ms": round(1000 * (perf_counter() - start), 3),
        "select_ms": round(1000 * (selected - start), 3),
        "calls": reader.calls,
        "prompt": fingerprint([prompt, schema]),
        "files": fingerprint(files),
        "trace": trace,
    }


def check(work, files, bank):
    positions = Counter()
    for order in range(1, 4):
        for j, (item, arm) in enumerate(schedule(work, order, bank)):
            positions[item["kind"], arm, j % 3] += 1
    assert len(positions) == len(work) * 9 and set(positions.values()) == {1}
    for item in work:
        selected = scope(item, files)
        for policy in arms_for(bank)[1:]:
            prefetched = reader_for(bank, item["goal"], selected)
            _, tools = prefetched.begin(policy)
            chosen = reader_for(bank, item["goal"], selected)
            assert chosen.begin("model")[1] == tools
            assert chosen.tool("read_source", {"view": policy})[0]
            assert chosen.calls == [dict(prefetched.calls[0], origin="model")]
            if policy == "whole":
                assert not coverage(item, files, chosen.calls)
    print("Verified", len(work), "questions,", sum(len(i["proof"]) for i in work), "citations")


def run(opts, work, files):
    # Append only on explicit resume, after verification. A normally completed
    # session always remains in the denominator, including any failed answer.
    path = opts.out
    done = []
    if opts.resume:
        with path.open(encoding="utf-8") as stream:
            done = [json.loads(line) for line in stream]
        if len(done) > len(work) * 3:
            raise ValueError("unexpected log length")
    with path.open("a" if opts.resume else "x", encoding="utf-8") as log:
        for j, (item, arm) in enumerate(schedule(work, opts.order, opts.bank)):
            key = [opts.bank, opts.order, item["kind"], arm]
            if j < len(done):
                assert done[j]["key"] == key
                replay_one(done[j], item, files, arm)
                continue
            now = datetime.now(UTC).isoformat()
            row = attempt(opts.codex, item["goal"], scope(item, files), arm, opts.bank)
            row.update(key=key, utc=now)
            try:
                row.update(metrics(item, files, row["calls"], row["trace"]))
                replay_one(row, item, files, arm)
            except Exception:
                with path.with_suffix(f".{j}.error.json").open("x") as failure:
                    print(compact(row), file=failure)
                raise
            print(compact(row), file=log, flush=True)
            print(
                j + 1,
                arm,
                row["strict_passed"],
                row["correct"],
                row["proof"],
                row["tokens"],
                round(row["wall_ms"]),
                row["followups"],
                flush=True,
            )


def first_views(work, files, bank):
    """Check all pinned citations before any model follow-up. Never score a model."""
    questions = [q for q in work if bank != "symbols" or q["kind"] != "lookup-streams"]
    result = {}
    for policy in ("task", "adaptive", "symbol", "auto"):
        misses = {}
        sent = nquotes = 0
        for item in questions:
            scoped = scope(item, files)
            view = prepare({"goal": item["goal"], "files": scoped}, policy)
            rows = [{"ok": True, "spans": view["ranges"]}]
            unseen = coverage(item, scoped, rows)
            if unseen:
                misses[item["kind"]] = len(unseen)
            sent += len(view["view"].encode("utf-8"))
            nquotes += len(item["proof"])
        result[policy] = {
            "questions": len(questions),
            "fully_covered": len(questions) - len(misses),
            "citations": nquotes,
            "missing_citations": misses,
            "view_bytes": sent,
        }
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bank", choices=BANKS, required=True)
    ap.add_argument("--repo", type=Path, required=True)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--codex", type=Path, help="start real GPT sessions with this Codex binary")
    mode.add_argument("--replay", type=Path, nargs="+")
    mode.add_argument("--coverage", action="store_true", help="inspect first reads offline")
    ap.add_argument("--order", type=int, choices=(1, 2, 3), default=1)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--resume", action="store_true")
    opts = ap.parse_args()
    if not __debug__ or bool(opts.out) != bool(opts.codex) or (opts.resume and not opts.out):
        ap.error("enable assertions and supply --codex and --out together for live sessions")
    work, files = load(opts.bank, opts.repo)
    check(work, files, opts.bank)
    if opts.coverage:
        print(json.dumps(first_views(work, files, opts.bank), indent=2))
    if opts.replay:
        for path in opts.replay:
            with path.open(encoding="utf-8") as stream:
                rows = [json.loads(line) for line in stream]
            order = rows[0]["key"][1]
            for row, (item, arm) in zip(rows, schedule(work, order, opts.bank), strict=True):
                assert row["key"] == [opts.bank, order, item["kind"], arm]
                replay_one(row, item, files, arm)
            print("replayed", path.name, len(rows))
    if opts.codex:
        opts.codex = opts.codex.resolve(strict=True)
        run(opts, work, files)


if __name__ == "__main__":
    main()
