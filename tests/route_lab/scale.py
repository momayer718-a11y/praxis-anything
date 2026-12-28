"""A 4 x 2 x 3 design on controlled inputs and real Praxis receipts.

Within a command, the answer is constant across three payload sizes and two
question wordings. Only the grader has the bindings. All CLI commands are
fixed here. The model cannot provide shell text or choose an executable.
"""

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from fixtures import compact

# Two ways to ask about the same values, with the same output contract.
QUESTIONS = {
    "exit": (
        "提取 exit_code 和 outcome",
        "进程的退出码和结束状态原文是什么",
        '{"code":整数,"state":字符串}',
        {"code": "exit_code", "state": "outcome"},
        {"code": 23, "state": "exited"},
    ),
    "slice": (
        "读取 lines_scanned 和 stop_reason",
        "一共扫描了多少行，停止原因的原文是什么",
        '{"rows":整数,"why":字符串}',
        {"rows": "lines_scanned", "why": "stop_reason"},
        {"rows": 2, "why": "range_end"},
    ),
    "select": (
        "取 records_scanned 与 records_matched",
        "一共扫描了多少条记录，其中多少条符合筛选条件",
        '{"rows":整数,"hits":整数}',
        {"rows": "records_scanned", "hits": "records_matched"},
        {"rows": 4, "hits": 3},
    ),
    "compact": (
        "给出 lines_scanned 和 complete",
        "原始数据读了几行，是否处理完毕",
        '{"rows":整数,"done":布尔}',
        {"rows": "lines_scanned", "done": "complete"},
        {"rows": 5, "done": True},
    ),
}
SIZES = (12, 1550, 12500)


def capture(binary, cwd, command, size):
    path = cwd / "input"
    pad = ("stage ready region alpha 2025 absent summary " * (size // 32 + 2))[:size]
    if command == "exit":
        path.write_text(pad)
        argv = ["run", "--root", str(cwd), "--json", "/bin/cat input; exit 23"]
    elif command == "slice":
        path.write_text(pad + "\nfooter\ntail\n")
        argv = ["slice", "input", "--lines", "1:2"]
    elif command == "select":
        path.write_text(
            "".join(
                compact(dict(flag=i != 1, value=pad if i == 0 else str(i))) + "\n" for i in range(4)
            )
        )
        argv = [
            "jsonl",
            "select",
            "input",
            "--match-pointer",
            "/flag",
            "--match-json",
            "true",
            "--pointer",
            "/value",
        ]
    elif command == "compact":
        path.write_text((pad + "\n") * 4 + "end\n")
        argv = ["compact", "input"]
    else:
        raise ValueError("unknown producer")
    p = subprocess.run([str(binary), *argv], cwd=cwd, capture_output=True, timeout=10)
    assert p.returncode == (23 if command == "exit" else 0), (command, p.stderr[:160])
    check(command, p.stdout)
    return p.stdout


def check(command, raw):
    doc = json.loads(raw)
    bindings, expected = QUESTIONS[command][-2:]
    for key, path in bindings.items():
        assert type(doc[path]) is type(expected[key]) and doc[path] == expected[key], (
            command,
            key,
            doc[path],
        )
    if command == "exit":
        assert not doc["stdout"]["truncated"]
    else:
        assert doc["complete"] is True


def freeze(binary, dest):
    dest.mkdir()
    manifest = {}
    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp).resolve()
        for block, size in enumerate(SIZES, 1):
            for command in QUESTIONS:
                raw = capture(binary, cwd, command, size)
                filename = f"{block}-{command}.json"
                envelope = compact(
                    dict(complete=True, route="inline", text=raw.decode("utf-8"))
                ).encode()
                assert (len(envelope) <= 512) == (block == 1)
                assert (len(envelope) <= 4096) == (block <= 2)
                (dest / filename).write_bytes(raw)
                manifest[filename] = hashlib.sha256(raw).hexdigest()
                print(filename, len(raw), len(envelope))
    (dest / "hashes").write_text(compact(manifest) + "\n")


def tasks(dest):
    manifest = json.loads((dest / "hashes").read_text())
    assert len(manifest) == len(SIZES) * len(QUESTIONS)
    for block in range(1, len(SIZES) + 1):
        for command, (named, plain, formatting, bindings, expected) in QUESTIONS.items():
            filename = f"{block}-{command}.json"
            raw = (dest / filename).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == manifest[filename]
            check(command, raw)
            for label, question in [("named", named), ("plain", plain)]:
                yield dict(
                    block=block,
                    kind=label + "-" + command,
                    ext="json",
                    raw=raw.decode("utf-8"),
                    goal=question + "。返回 " + formatting + "。",
                    expected=expected,
                    proof=["/" + v for v in bindings.values()],
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("dest", type=Path)
    opts = parser.parse_args()
    freeze(opts.binary.resolve(strict=True), opts.dest)
    assert len(list(tasks(opts.dest))) == 24
