#!/usr/bin/env python3
"""Check JSON string bindings, channel identity, omission and the capture ceiling."""

import argparse
import json
import shlex
import shutil
import tempfile
from contextlib import ExitStack
from pathlib import Path

from mcp_stdio import MCP


def call(server, jobs, **kwargs):
    reply = server.result("tools/call", dict(name="run_batch", arguments=dict(jobs=jobs, **kwargs)))
    return reply.get("isError", False), json.loads(reply["content"][0]["text"])


def bind(job, stream="stdout", key="/a~1b/~0/0"):
    return dict(job=job, stream=stream, json_string=key)


def emit(value):
    payload = json.dumps({"a/b": {"~": [value]}})
    return "printf '%s' " + shlex.quote(payload)


def check_channels(server):
    a = dict(id="a", cmd=emit("A") + "; " + emit("B") + " >&2")
    b = dict(id="b", cmd=emit("C"))
    sink = dict(
        id="sink",
        cmd='printf \'%s\' "$PRAXIS_INPUT_A" "$PRAXIS_INPUT_B" "$PRAXIS_INPUT_C"',
        inputs={
            "PRAXIS_INPUT_A": bind("a"),
            "PRAXIS_INPUT_B": bind("a", "stderr"),
            "PRAXIS_INPUT_C": bind("b"),
        },
    )
    err, rows = call(server, [sink, a, b], omit_stdout=["a"])
    assert not err and rows[0]["result"]["stdout"]["text"] == "ABC"
    out = rows[1]["result"]["stdout"]
    assert out["omitted"] is True and "text" not in out
    assert out["retained_bytes"] == out["total_bytes"] > 0
    assert "B" in rows[1]["result"]["stderr"]["text"]
    assert "C" in rows[2]["result"]["stdout"]["text"]
    for cmd, flag in [(r"printf 'abcdef'", "truncated"), (r"printf '\377'", "lossy_utf8")]:
        err, rows = call(server, [dict(id="a", cmd=cmd)], omit_stdout=["a"], max_output_bytes=3)
        out = rows[0]["result"]["stdout"]
        assert not err and out[flag] and "text" in out and "omitted" not in out


def check_bindings(server, root):
    source = dict(id="src", cmd="printf marker > started")
    sink = dict(id="sink", cmd="printf '%s' \"$PRAXIS_INPUT_X\"")
    for pointer, omitted in [("/bad~2", []), ("/" + "x" * 4096, []), ("", ["unknown"])]:
        sink["inputs"] = {"PRAXIS_INPUT_X": bind("src", key=pointer)}
        reply = server.request(
            "tools/call",
            dict(name="run_batch", arguments=dict(jobs=[source, sink], omit_stdout=omitted)),
        )
        assert "error" in reply or reply.get("result", {}).get("isError") is True
        assert not (root / "started").exists()
    sink["inputs"] = {"PRAXIS_INPUT_X": bind("src", key="")}
    for value in ["", "root", "quoted ' string\n"]:
        source["cmd"] = "printf '%s' " + shlex.quote(json.dumps(value))
        err, rows = call(server, [source, sink])
        assert not err and rows[0]["result"]["stdout"]["text"] == json.dumps(value)
        assert rows[1]["result"]["stdout"]["text"] == value
    sink["inputs"] = {"PRAXIS_INPUT_X": bind("src")}
    for payload in ["{", "{}", '{"a/b":{"~":[1]}}', json.dumps({"a/b": {"~": ["a\0b"]}})]:
        source["cmd"] = "printf '%s' " + shlex.quote(payload)
        err, rows = call(server, [source, sink], omit_stdout=["src"])
        assert err and rows[1]["state"] == "skipped"
        assert rows[0]["result"]["stdout"]["text"] == payload
    sink["inputs"]["PRAXIS_INPUT_X"]["mode"] = "file"
    sink["cmd"] = 'cat "$PRAXIS_INPUT_X"'
    source["cmd"] = emit("a\0b")
    err, rows = call(server, [source, sink], omit_stdout=["src"])
    assert not err and rows[1]["result"]["stdout"]["text"] == "a\0b"


def check_capture(root, before, after):
    for i in range(10):
        token = "exact-" + str(i)
        (root / "large").write_text(json.dumps({"pad": "z" * 1400000, "token": token}))
        consumer = dict(
            id="read",
            cmd='printf "%s" "$PRAXIS_INPUT_X"',
            inputs={"PRAXIS_INPUT_X": dict(job="src", stream="stdout")},
        )
        jobs = [dict(id="src", cmd="jq -ej .token large"), consumer]
        if before is not None:
            err, rows = call(before, jobs, max_output_bytes=1048576)
            assert not err and rows[-1]["result"]["stdout"]["text"] == token
        err, rows = call(after, jobs, max_output_bytes=1048576, omit_stdout=["src"])
        assert not err and rows[-1]["result"]["stdout"]["text"] == token
        consumer["inputs"]["PRAXIS_INPUT_X"]["json_string"] = "/token"
        err, rows = call(
            after,
            [dict(id="src", cmd="cat large"), consumer],
            max_output_bytes=1048576,
            omit_stdout=["src"],
        )
        assert err and rows[-1]["state"] == "skipped"
        out = rows[0]["result"]["stdout"]
        assert out["truncated"] and "text" in out and "omitted" not in out
    print(
        "Projection and omission checks passed. Oversize: jq 10/10, bounded pointer 0/10, "
        "skipped 10/10." + (" Both binaries checked with jq." if before is not None else "")
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("baseline", type=Path, nargs="?", help="optional baseline for source-side jq")
    ap.add_argument("binary", type=Path, help="praxis-next binary under test")
    args = ap.parse_args()
    if not __debug__ or not shutil.which("jq"):
        ap.error("requires jq on PATH and Python assertions enabled")
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        root = Path(tmp)

        def start(binary):
            server = MCP(binary.resolve(strict=True), root)
            stack.callback(server.close)
            server.result(
                "initialize",
                dict(
                    protocolVersion="2024-11-05",
                    capabilities={},
                    clientInfo=dict(name="edges", version="1"),
                ),
            )
            server.notify("notifications/initialized", {})
            return server

        before = start(args.baseline) if args.baseline else None
        after = start(args.binary)
        check_channels(after)
        check_bindings(after, root)
        check_capture(root, before, after)


if __name__ == "__main__":
    main()
