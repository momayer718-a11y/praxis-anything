"""One source, multiple field bindings. Contrast one jq projection with repeated pointers."""

import json
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path
from mcp_stdio import MCP


def measure(server, fields, native, expected):
    source = dict(id="src", cmd="cat input")
    consumer = dict(id="consume", inputs={})
    args = dict(jobs=[source, consumer], max_output_bytes=262144)
    if native:
        args["omit_stdout"] = ["src"]
        for name in fields:
            consumer["inputs"]["PRAXIS_INPUT_" + name] = dict(
                job="src", stream="stdout", json_string="/" + name
            )
        consumer["cmd"] = "printf '%s' " + " ".join(
            '"$PRAXIS_INPUT_' + name + '"' for name in fields
        )
    else:
        source["cmd"] = "jq -ej '" + ",".join("." + name for name in fields) + "' input"
        consumer["inputs"]["PRAXIS_INPUT_DOC"] = dict(job="src", stream="stdout")
        consumer["cmd"] = """printf '%s' "$PRAXIS_INPUT_DOC" """
    start = time.perf_counter_ns()
    out = server.result("tools/call", dict(name="run_batch", arguments=args))
    rows = json.loads(out["content"][0]["text"])
    elapsed = (time.perf_counter_ns() - start) / 1e6
    assert not out.get("isError") and rows[-1]["result"]["stdout"]["text"] == expected
    return elapsed


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    servers = [MCP(Path(p).resolve(), root) for p in sys.argv[1:]]
    rng = random.Random(77501)
    report = []
    try:
        for server in servers:
            server.result(
                "initialize",
                dict(
                    protocolVersion="2024-11-05",
                    capabilities={},
                    clientInfo=dict(name="fields", version="1"),
                ),
            )
            server.notify("notifications/initialized", {})
        for seed in range(-1, 30):
            data = {c: str(rng.getrandbits(64)) + "-" for c in "ABCD"}
            data["pad"] = [rng.randrange(100000) for _ in range(35000)]
            payload = json.dumps(data, separators=(",", ":"))
            assert len(payload) < 262144
            (root / "input").write_text(payload)
            for k in [1, 2, 4]:
                order = list(range(len(servers)))
                rng.shuffle(order)
                fields = "ABCD"[:k]
                for i in order:
                    t = measure(servers[i], fields, i != 0, "".join(data[c] for c in fields))
                    if seed >= 0:
                        report.append(dict(seed=seed, fields=k, arm=i, ms=t))
    finally:
        for s in servers:
            s.close()
    for k in [1, 2, 4]:
        print(
            k,
            [
                round(
                    statistics.median(
                        r["ms"] for r in report if r["fields"] == k and r["arm"] == i
                    ),
                    3,
                )
                for i in range(len(servers))
            ],
            file=sys.stderr,
        )
    print(json.dumps(report))
