"""One Codex process per order, still one new empty thread per report.

Use exactly the single-task and three-task arms of the confirmation trial.
Reuse no prompt history, tool budgets or replies across threads.
"""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import astra_session as api
import receipt_packets as packets
from fixtures import compact
from transcript import fingerprint


def elapsed(t):
    return round(1000 * (perf_counter() - t), 3)


class Client:
    def __init__(self, child):
        self.child = child
        self.retired = set()
        init = api.Session(child, None)
        with api.deadline():
            init.initialize()
        self.sequence = init.request_id

    def run(self, packet):
        start = perf_counter()
        session = api.Session(self.child, packet.tool, retired=self.retired)
        session.request_id = self.sequence
        with api.deadline():
            session.start(packet.tools, packets.MODEL, "low")
            session.complete(packet.prompt)
            status = session.request("thread/unsubscribe", threadId=session.thread_id)["status"]
        if status != "unsubscribed" or not session.thread_id:
            raise ValueError("unexpected thread lifecycle")
        self.retired.add(session.thread_id)
        self.sequence = session.request_id
        session.trace.update(
            thread_stamp=fingerprint(session.thread_id),
            client_index=len(self.retired),
            unsubscribed=True,
            session_ms=elapsed(start),
        )
        return session.trace


def plan(opts, root, binary):
    work = packets.strict_study.workload(opts.bank, opts.folder)
    return [
        (key, arm, items, jobs)
        for _, key, arm, items, jobs in packets.study(root, opts, work, binary)
        if arm in ("solo", "task")
    ]


def measure(opts, root, binary):
    planned = plan(opts, root, binary)
    assert len(planned) == 24
    summary = opts.out.with_suffix(".client.json")
    if summary.exists():
        raise FileExistsError(summary)
    with opts.out.open("x", encoding="utf-8") as log:
        start = perf_counter()
        with api.process(opts.codex) as child:
            client = Client(child)
            launch_ms = elapsed(start)
            for i, (key, arm, members, jobs) in enumerate(planned, 1):
                trial_start = perf_counter()
                packet = packets.Packet(binary, jobs, arm)
                trace = client.run(packet)
                row = {"key": key, "wall_ms": elapsed(trial_start), "trace": trace}
                try:
                    row.update(packets.score(packet, members, trace))
                except Exception:
                    with opts.out.with_suffix(f".{i}.error.json").open("x", encoding="utf-8") as f:
                        print(compact(row), file=f)
                    raise
                print(compact(row), file=log, flush=True)
                passed = sum(g["strict_passed"] for g in row["grades"])
                print(
                    i, arm, passed, len(members), row["tokens"], round(row["wall_ms"]), flush=True
                )
            stopping = perf_counter()
        data = {
            "startup_ms": launch_ms,
            "shutdown_ms": elapsed(stopping),
            "process_ms": elapsed(start),
            "process_exit": child.returncode,
            "threads": len(client.retired),
        }
    data["sha256"] = sha256(opts.out.read_bytes()).hexdigest()
    with summary.open("x", encoding="utf-8") as f:
        print(compact(data), file=f)
    assert child.returncode == 0 and data["threads"] == len(planned)


def check(file, opts, root, binary):
    info = json.loads(file.with_suffix(".client.json").read_bytes())
    assert info["sha256"] == sha256(file.read_bytes()).hexdigest()
    assert info["process_exit"] == 0 and info["threads"] == 24
    with file.open(encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    assert len(rows) == 24
    opts.order = rows[0]["key"][1]
    planned = plan(opts, root, binary)
    ready = info["startup_ms"] + info["shutdown_ms"]
    assert 0 <= ready < info["process_ms"]
    assert ready + sum(r["wall_ms"] for r in rows) <= info["process_ms"] + 0.04
    stamps = set()
    for i, ((key, arm, members, jobs), row) in enumerate(zip(planned, rows, strict=True), 1):
        assert row["key"] == key
        trace = row["trace"]
        assert trace["unsubscribed"] and trace["client_index"] == i
        assert 0 < trace["session_ms"] <= row["wall_ms"] + 0.01
        stamps.add(trace["thread_stamp"])
        packet = packets.Packet(binary, jobs, arm)
        for call in row["calls"]:
            packet.tool(call["name"], call["args"])
        rebuilt = packets.score(packet, members, trace)
        assert fingerprint(rebuilt) == fingerprint({k: row[k] for k in rebuilt})
    assert len(stamps) == len(planned)
    print("verified", file.name, len(rows), "threads")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.set_defaults(bank="confirmation")
    ap.add_argument("--folder", type=Path, required=True)
    ap.add_argument("--binary", type=Path, required=True)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--replay", nargs="+", type=Path)
    mode.add_argument("--codex", type=Path, help="use a real metered OpenAI account")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--order", type=int, choices=(1, 2), default=1)
    opts = ap.parse_args()
    if not __debug__ or bool(opts.out) != bool(opts.codex):
        ap.error("enable assertions and supply --out and --codex together for live inference")
    binary = opts.binary.resolve(strict=True)
    if opts.replay:
        for file in opts.replay:
            with TemporaryDirectory() as root:
                check(file, opts, Path(root).resolve(), binary)
    else:
        opts.codex = opts.codex.resolve(strict=True)
        with TemporaryDirectory() as root:
            measure(opts, Path(root).resolve(), binary)


if __name__ == "__main__":
    main()
