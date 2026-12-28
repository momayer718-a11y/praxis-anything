"""Fresh GPT sessions for single receipts and same-snapshot three-question reports.

Never coalesce requests from different users, approvals or trust domains. Only
the fixed, fully disclosable public research banks in strict_study are accepted.
A report's three tasks have disjoint, independently metered read budgets.
"""

import argparse
import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import astra_session
import controlled
import strict_study
from bench import parse
from fixtures import compact
from route_packet import Report
from transcript import fingerprint

ARMS = ("solo", "size", "task")
FACTORIAL = ("solo", "size_solo", "size", "task")
SINGLES = ("solo", "size_solo")
MODEL = "gpt-6-astra"
WIDTH = 3


class Packet:
    """No reference answer, selector, proof or bank label enters this class."""

    def __init__(self, binary, jobs, arm):
        if arm not in FACTORIAL or len(jobs) != (1 if arm in SINGLES else WIDTH):
            raise ValueError("unexpected report")
        self.binary = binary
        self.jobs = {f"r{i}": job for i, job in enumerate(jobs, 1)}
        self.hosts = {}
        self.calls = []
        self.actions = {k: [] for k in self.jobs}
        parts = []
        for label, (goal, path) in self.jobs.items():
            host = strict_study.Comparison(
                "size_brief" if arm in ("size", "size_solo") else "task_brief"
            )
            self.hosts[label] = host
            ev = host.invoke(binary, path, "--hint", goal)
            shown = host.present(ev) or "No initial evidence."
            self.actions[label].append({"mode": "--hint", "query": None, "result": ev})
            parts.append((goal, shown))
        self.report = Report(parts, allow_shared=True)
        assert self.report.ids == tuple(self.jobs)
        self.prompt, self.tools = self.report.prompt, self.report.tools

    def tool(self, name, args):
        try:
            label, plan = self.report.followup(name, args)
            host = self.hosts[label]
            request = compact(plan)
            path = self.jobs[label][1]
            result = host.invoke(self.binary, path, "--query", request)
            self.actions[label].append({"mode": "--query", "query": request, "result": result})
            shown = host.present(result) or "No additional evidence."
            ok = result.get("complete") is True
        except (KeyError, TypeError, ValueError):
            ok, shown = False, "Read not available."
        self.calls.append({"name": name, "args": args, "ok": ok, "display": fingerprint(shown)})
        return ok, shown


def schedule(work, order, *, factorial=False):
    """Hold triplets fixed, shuffle the triplets, and reverse the policies per triplet."""
    if order not in (1, 2) or len(work) % WIDTH:
        raise ValueError("expected complete triplets and two mirrored orders")
    mixed = list(work)
    random.Random(5417).shuffle(mixed)
    chunks = list(enumerate(mixed[j : j + WIDTH] for j in range(0, len(work), WIDTH)))
    random.Random((1013, 4127)[order - 1]).shuffle(chunks)
    policies = FACTORIAL if factorial else ARMS
    for i, chunk in chunks:
        offset = i % len(policies)
        arms = policies[offset:] + policies[:offset]
        for arm in arms if order == 1 else arms[::-1]:
            if arm in SINGLES:
                for q in chunk if order == 1 else chunk[::-1]:
                    yield i, arm, [q]
            else:
                yield i, arm, chunk


def score(packet, items, trace):
    usage = astra_session.validate(trace)
    assert trace["model"] == MODEL and trace["requested_effort"] == "low"
    assert trace["isolated"] and trace["provider"] == "openai"
    messages = trace["messages"]
    body = None
    if len(messages) == 1 and messages[0]["phase"] == "final_answer":
        body = parse(messages[0]["text"])
    strict = body is not None and set(body) == set(packet.jobs)
    grades = []
    for label, item in zip(packet.jobs, items, strict=True):
        # Each job is checked against its own visible evidence. Sibling
        # questions cannot establish a boundary or supply a missing field.
        actions = packet.actions[label]
        row = {
            "answer": body[label] if strict else None,
            "actions": actions,
            "turns": [{"unwrapped": False, "object": strict}],
        }
        verdict = controlled.grade(None, item, row)
        assert len(packet.hosts[label].operations) <= 2
        grades.append(
            dict(
                kind=item["kind"],
                sha256=item["sha256"],
                block=item["block"],
                evidence=fingerprint(actions),
                **verdict,
            )
        )
    return {
        "input": usage["inputTokens"],
        "output": usage["outputTokens"],
        "cached": usage["cachedInputTokens"],
        "tokens": usage["totalTokens"],
        "fresh": usage["totalTokens"] - usage["cachedInputTokens"],
        "reasoning": usage["reasoningOutputTokens"],
        "bare": strict,
        "grades": grades,
        "prompt": fingerprint([packet.prompt, packet.tools]),
        "calls": packet.calls,
    }


def study(root, opts, work, binary):
    paths = {}
    for i, item in enumerate(work):
        dest = root / str(i)
        dest.mkdir()
        paths[item["kind"]] = controlled.confirmation.write_input(dest, item)
    for j, (group, arm, members) in enumerate(
        schedule(work, opts.order, factorial=opts.bank == "confirmation")
    ):
        key = [opts.bank, opts.order, group, arm, [q["kind"] for q in members]]
        jobs = [(q["goal"], paths[q["kind"]]) for q in members]
        yield j, key, arm, members, jobs


def process(opts, work, binary, log, saved):
    with TemporaryDirectory() as tmp:
        for j, key, arm, members, jobs in study(Path(tmp).resolve(), opts, work, binary):
            start = perf_counter()
            packet = Packet(binary, jobs, arm)
            if j < len(saved):
                row = saved[j]
                assert row["key"] == key
                for call in row["calls"]:
                    packet.tool(call["name"], call["args"])
                trace = row["trace"]
                result = score(packet, members, trace)
                assert fingerprint(result) == fingerprint({k: row[k] for k in result})
                assert row["wall_ms"] + 0.01 >= trace["session_ms"] > 0
            elif log is not None:
                trace = astra_session.run(
                    opts.codex, packet.prompt, packet.tools, packet.tool, model=MODEL
                )
                elapsed = round(1000 * (perf_counter() - start), 3)
                row = {"key": key, "wall_ms": elapsed, "trace": trace}
                try:
                    row.update(score(packet, members, trace))
                except Exception:
                    with opts.out.with_suffix(f".{j}.error.json").open("x") as failure:
                        print(compact(row), file=failure)
                    raise
                print(compact(row), file=log, flush=True)
                print(
                    j + 1,
                    arm,
                    sum(q["strict_passed"] for q in row["grades"]),
                    len(members),
                    row["tokens"],
                    round(elapsed),
                    flush=True,
                )
            elif opts.replay:
                raise ValueError("missing sessions")
            else:
                assert all(h.left == 1 for h in packet.hosts.values())
                for label, (goal, path) in packet.jobs.items():
                    assert packet.tool("read_receipt", {"id": label, "take": "window"})[0]
                    assert not packet.tool("read_receipt", {"id": label, "take": "meta"})[0]
                    assert goal in packet.prompt and not packet.hosts[label].left
        assert len(saved) <= j + 1
        assert j + 1 == len(work) // WIDTH * (
            (WIDTH * 2 if opts.bank == "confirmation" else WIDTH) + 2
        )
        print("checked", opts.bank, opts.order, j + 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bank", choices=strict_study.BANKS, required=True)
    ap.add_argument("--binary", type=Path, required=True)
    ap.add_argument("--folder", type=Path, required=True)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--codex", type=Path, help="start live GPT sessions with this Codex binary")
    mode.add_argument("--replay", type=Path, nargs="+")
    ap.add_argument("--order", type=int, choices=(1, 2), default=1)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--resume", action="store_true")
    opts = ap.parse_args()
    if not __debug__ or bool(opts.codex) != bool(opts.out) or (opts.resume and not opts.out):
        ap.error("enable assertions and supply --codex and --out together for live inference")
    binary = opts.binary.resolve(strict=True)
    work = strict_study.workload(opts.bank, opts.folder)
    if opts.replay:
        for src in opts.replay:
            with src.open(encoding="utf-8") as stream:
                saved = [json.loads(line) for line in stream]
            opts.order = saved[0]["key"][1]
            process(opts, work, binary, None, saved)
    elif opts.codex:
        opts.codex = opts.codex.resolve(strict=True)
        saved = []
        if opts.resume:
            with opts.out.open(encoding="utf-8") as stream:
                saved = [json.loads(line) for line in stream]
        with opts.out.open("a" if opts.resume else "x", encoding="utf-8") as log:
            process(opts, work, binary, log, saved)
    else:
        process(opts, work, binary, None, [])


if __name__ == "__main__":
    main()
