"""Run with python3 tests/first_match.py target/debug/praxis-next."""

import json
import random
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

binary = Path(sys.argv[1]).resolve()


def run(*args, code=0):
    p = subprocess.run(args, capture_output=True, timeout=10)
    if p.returncode != code:
        raise RuntimeError((args, p.returncode, p.stderr))
    return p.stdout


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "日志 1"

    def check(data, status, reason, *args):
        path.write_bytes(data)
        raw = run(binary, "first-match", path, "err[", *args, code=status)
        doc = json.loads(raw)
        assert doc["stop_reason"] == reason and doc["complete"] == (status == 0)
        assert (doc["match"] is None) == (reason != "match")
        return doc["match"]

    assert check("a\r\n中err[x]\r\nerr[y]".encode(), 0, "match") == dict(
        line=2, byte_offset=6, text="中err[x]\r\n"
    )
    assert check(b"err[", 0, "match")["text"] == "err["
    check(b"missing", 0, "eof")
    check(b"err[x]", 3, "scan_limit", "--max-scan-bytes", "5")
    check(b"err[" + b"\0" * 100 + b"\nerr[y]", 3, "output_limit", "--max-output-bytes", "512")
    check(b"err[x]", 1, "line_limit", "--max-line-bytes", "3")
    check(b"\xff\nerr[x]", 1, "invalid_utf8")
    run(binary, "first-match", path, "", code=2)
    print("8 boundary checks passed")

# A failing producer is run once. Searching its saved log never re-executes it.
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    for seed in range(10):
        rng = random.Random(seed)
        source = root / "producer.txt"
        log = root / "build output.log"
        marker = root / "invocations"
        prefix = ("编译中\n" * rng.randint(1, 31)).encode()
        expected = f"error[{rng.randrange(1000)}] first\r\n".encode()
        source.write_bytes(prefix + expected + b"error[second]\n" + b"x" * 9000)
        cmd = (
            "echo called >> "
            + shlex.quote(str(marker))
            + "; /bin/cat "
            + shlex.quote(str(source))
            + " > "
            + shlex.quote(str(log))
            + "; exit 37"
        )
        receipt = json.loads(run(binary, "run", "--root", root, "--json", cmd, code=37))
        assert receipt["exit_code"] == 37 and receipt["outcome"] == "exited"
        report = json.loads(run(binary, "first-match", log, "error["))
        assert report["match"] == dict(
            line=prefix.count(b"\n") + 1, byte_offset=len(prefix), text=expected.decode()
        )
        assert report["complete"] and report["bytes_scanned"] == len(prefix) + len(expected)
        assert marker.read_text().splitlines() == ["called"] * (seed + 1)
    print("10 single-execution producer checks passed")
