"""Paired, warm stdio, local macOS measurements. No models or network."""

import hashlib
import json
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path
from mcp_stdio import MCP

before, after = (Path(a).resolve() for a in sys.argv[1:3])
arms = ["legacy", "fused", "unchanged", "pointer", "lean"]
jq = """jq -sej 'if length==1 and (.[0].meta.token|type)=="string" then .[0].meta.token else error("invalid") end'"""


def request(arm, cap=524288, source="cat input", mode="file"):
    first = dict(id="source", cmd=source, timeout_ms=30 if "sleep" in source else 3000)
    jobs = [first]
    field = dict(job="source", stream="stdout", mode="file")
    if arm == "fused":
        first["cmd"] = "set -o pipefail; ( " + source + " ) | " + jq
    elif arm in ("legacy", "unchanged"):
        jobs.append(
            dict(id="select", cmd=jq + ' "$PRAXIS_INPUT_DOC"', inputs={"PRAXIS_INPUT_DOC": field})
        )
        field = dict(job="select", stream="stdout", mode=mode)
    else:
        field["json_string"] = "/meta/token"
    field["mode"] = mode
    read = (
        'cat "$PRAXIS_INPUT_VALUE"' if mode == "file" else """printf '%s' "$PRAXIS_INPUT_VALUE" """
    )
    jobs.append(
        dict(id="consume", cmd="echo x >> started; " + read, inputs={"PRAXIS_INPUT_VALUE": field})
    )
    args = dict(jobs=jobs, max_output_bytes=cap)
    if arm == "lean":
        args["omit_stdout"] = ["source"]
    return {"name": "run_batch", "arguments": args}


def invoke(client, args):
    t = time.perf_counter_ns()
    result = client.result("tools/call", args)
    raw = result["content"][0]["text"]
    assert raw.startswith("["), (args, raw[:300])
    rows = json.loads(raw)
    dt = (time.perf_counter_ns() - t) / 1e6
    return rows, result.get("isError", False), dt, len(raw.encode())


def trial(arm, data, expected, source="cat input", cap=524288, mode="file"):
    path.write_bytes(data)
    marker.unlink(missing_ok=True)
    rows, error, ms, size = invoke(
        old if arm in ("legacy", "fused") else new, request(arm, cap, source, mode)
    )
    last = rows[-1]
    started = marker.read_text() if marker.exists() else ""
    if expected is None:
        ok = bool(error and last["state"] == "skipped" and not started)
        if arm == "lean":
            assert "text" in rows[0]["result"]["stdout"]
    else:
        ok = bool(
            not error
            and started == "x\n"
            and last["state"] == "completed"
            and last["result"]["exit_code"] == 0
            and last["result"]["stdout"]["text"] == expected
        )
        if arm == "lean":
            out = rows[0]["result"]["stdout"]
            assert out["omitted"] and "text" not in out and out["total_bytes"] == len(data)
    return dict(arm=arm, ok=ok, ms=ms, bytes=size, started=bool(started), state=last["state"])


def doc(value, n=0):
    return json.dumps({"meta": {"token": value}, "pad": "z" * n}).encode()


def bench():
    for arm in arms:
        assert trial(arm, doc("warm"), "warm")["ok"]
    rng = random.Random(711)
    for round_id in range(3):
        for seed in range(10):
            token = f"中文 $(echo inert) {rng.getrandbits(64)}\n"
            order = arms.copy()
            rng.shuffle(order)
            for n in (1024, 32768, 262144):
                data = doc(token, n)
                for arm in order:
                    row = trial(arm, data, token)
                    assert row["ok"], row
                    samples.append(dict(row, round=round_id, seed=seed, padding=n))
            cases = [
                ("missing", b"{}"),
                ("null", doc(None)),
                ("number", doc(seed)),
                ("broken", doc(token)[:-1]),
                ("multi", doc(token) + doc(token)),
                ("cut", doc(token, 4096)),
                ("failed", doc(token)),
                ("invalid_utf8", b"\xff"),
                ("nul_text", doc(token + "\0")),
                ("nul_file", doc(token + "\0")),
                ("empty", doc("")),
                ("timeout", doc(token)),
            ]
            for name, data in cases:
                expected = {"nul_file": token + "\0", "empty": ""}.get(name)
                source = {"failed": "cat input; exit 37", "timeout": "sleep 0.15; cat input"}.get(
                    name, "cat input"
                )
                for arm in ("legacy", "lean"):
                    row = trial(
                        arm,
                        data,
                        expected,
                        source,
                        128 if name == "cut" else 524288,
                        "text" if name == "nul_text" else "file",
                    )
                    faults.append(dict(row, round=round_id, seed=seed, case=name))
    for key in ("omit_stdout", "json_string"):
        args = request("lean", source="touch forbidden")
        if key == "omit_stdout":
            args["arguments"][key] = ["unknown"]
        else:
            args["arguments"]["jobs"][-1]["inputs"]["PRAXIS_INPUT_VALUE"][key] = "/bad~2"
        response = new.request("tools/call", args)
        assert "error" in response or response["result"]["isError"]
        assert not (root / "forbidden").exists()


samples, faults = [], []
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    path, marker = root / "input", root / "started"
    old, new = MCP(before, root), MCP(after, root)
    try:
        for server in (old, new):
            server.result(
                "initialize",
                dict(
                    protocolVersion="2024-11-05",
                    capabilities={},
                    clientInfo=dict(name="paired", version="1"),
                ),
            )
            server.notify("notifications/initialized", {})
        bench()
    finally:
        old.close()
        new.close()
summary = {}
for n in sorted(set(r["padding"] for r in samples)):
    for arm in arms:
        rows = [r for r in samples if r["padding"] == n and r["arm"] == arm]
        times = sorted(r["ms"] for r in rows)
        summary[f"{n}-{arm}"] = [
            round(statistics.median(times), 3),
            round(times[28], 3),
            statistics.median(r["bytes"] for r in rows),
        ]
print(
    json.dumps(
        dict(
            summary=summary,
            samples=samples,
            faults=faults,
            binaries=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (before, after)],
        )
    )
)
