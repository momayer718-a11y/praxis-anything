#!/usr/bin/env python3
"""Warm stdio benchmark: eight independent commands, validated per sample."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import random
import statistics
import subprocess
import tempfile
import time

from mcp_stdio import MCP, check_run_schema, exact_stream, exited


JOBS = 8
WARMUPS = 5
SAMPLES = 40


def measure(binary, root):
    native_env = {k: v for k, v in os.environ.items() if k not in {"BASH_ENV", "ENV"}}
    jobs = []
    for i in range(JOBS):
        line = f"item-{i}\n"
        err = f"trace-{i}\n"
        cmd = f"printf 'item-{i}\\n'; printf 'trace-{i}\\n' >&2"
        jobs.append((f"job-{i}", cmd, line, err))

    def native_job(job):
        _, cmd, _, _ = job
        return subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", cmd],
                              cwd=root, env=native_env, capture_output=True, timeout=5)

    def native_serial():
        return [native_job(job) for job in jobs]

    def check_native(results):
        assert len(results) == len(jobs)
        for result, (_, _, line, err) in zip(results, jobs):
            assert (result.returncode, result.stdout, result.stderr) == (0, line.encode(), err.encode())

    def check_mcp(results):
        assert len(results) == len(jobs)
        for result, (_, _, line, err) in zip(results, jobs):
            check_run_schema(result)
            exited(result)
            exact_stream(result, "stdout", line)
            exact_stream(result, "stderr", err)

    client = MCP(binary, root)
    pool = ThreadPoolExecutor(max_workers=4)
    try:
        init = client.result("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                           "clientInfo": {"name": "praxis-warm-bench", "version": "1"}})
        assert "tools" in init["capabilities"], init
        client.notify("notifications/initialized", {})

        def call(name, arguments):
            envelope = client.result("tools/call", {"name": name, "arguments": arguments})
            assert envelope.get("isError") is not True, envelope
            content = envelope["content"]
            assert len(content) == 1 and content[0]["type"] == "text", envelope
            return json.loads(content[0]["text"])

        def sequential():
            return [call("run", {"cmd": cmd}) for _, cmd, _, _ in jobs]

        def batch(concurrency):
            return call("run_batch", {"jobs": [{"id": ident, "cmd": cmd} for ident, cmd, _, _ in jobs],
                                      "max_concurrency": concurrency})

        def check_batch(rows):
            assert [row["id"] for row in rows] == [ident for ident, _, _, _ in jobs], rows
            assert all(row["state"] == "completed" for row in rows), rows
            check_mcp([row["result"] for row in rows])

        variants = {
            "native_bash_serial": (native_serial, check_native),
            "native_bash_4": (lambda: list(pool.map(native_job, jobs)), check_native),
            "warm_mcp_run_serial": (sequential, check_mcp),
            "warm_mcp_batch_1": (lambda: batch(1), check_batch),
            "warm_mcp_batch_4": (lambda: batch(4), check_batch),
        }
        timings = {name: [] for name in variants}
        rng = random.Random(2701)
        for iteration in range(WARMUPS + SAMPLES):
            order = list(variants)
            rng.shuffle(order)
            for name in order:
                invoke, check = variants[name]
                start = time.perf_counter_ns()
                results = invoke()
                elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000
                check(results)
                if iteration >= WARMUPS:
                    timings[name].append(elapsed_ms)
        assert client.proc.poll() is None, "MCP server exited before benchmark completed"
    finally:
        try:
            pool.shutdown()
        finally:
            client.close()
    assert client.proc.returncode == 0, client.diagnostics
    return {
        name: {"median_ms": statistics.median(values), "p95_ms": sorted(values)[math.ceil(0.95 * len(values)) - 1], "samples_ms": values}
        for name, values in timings.items()
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New JSON evidence path")
    args = parser.parse_args()
    if not __debug__:
        parser.error("validation requires assertions; do not use -O")
    if args.output.exists() or args.output.is_symlink():
        parser.error("output already exists")
    binary = args.binary.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="praxis-warm-bench-") as temp:
        timings = measure(binary, Path(temp))
    report = {
        "scope": "one warm stdio connection and one warm native Python thread pool; excludes startup and model latency; no legacy MCP",
        "platform": platform.platform(), "python": platform.python_version(),
        "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
        "native_parallel_workers": 4, "shuffle_seed": 2701,
        "jobs_per_sample": JOBS, "warmups": WARMUPS, "samples_per_variant": SAMPLES, "timings": timings,
    }
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2)
        file.write("\n")
    print(json.dumps({name: stats["median_ms"] for name, stats in timings.items()}, indent=2))


if __name__ == "__main__":
    main()
