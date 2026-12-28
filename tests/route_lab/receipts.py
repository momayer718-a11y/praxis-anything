"""Freeze 24 file-reading tasks from actual local Praxis command receipts.

Run once before inference. The fixed commands only inspect repository inputs
or emit known test strings. No model output is used to build a command.
"""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import compact

# Read the standalone tree from local history, independent of the current branch.
# Disable object fetching for partial clones. A full clone contains this revision.
SOURCE = "462cc70153482dd7ee61dd8d10b2525166189c6a"
HERE = Path(__file__).resolve().parent


def pinned_source(path):
    try:
        return subprocess.check_output(
            ["git", "cat-file", "blob", SOURCE + ":" + path],
            cwd=HERE,
            stderr=subprocess.PIPE,
            env=dict(os.environ, GIT_NO_LAZY_FETCH="1"),
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(
            f"Missing public source {SOURCE}:{path}. Use a full clone with this revision."
        ) from exc


# Task text is written independently of values. Only the verifier uses paths.
# Tuples below contain a name, fixed argv, expected exit, task, output bindings.
CASES = [
    (
        "hash-size",
        ["hash", "Cargo.toml"],
        0,
        '读取 bytes_hashed。返回 {"bytes":整数}。',
        {"bytes": "/bytes_hashed"},
    ),
    (
        "digest-scan",
        ["digest", "docs/TEXT_SEARCH.md"],
        0,
        '请给出 lines_scanned 和 bytes_scanned。返回 {"lines":整数,"size":整数}。',
        {"lines": "/lines_scanned", "size": "/bytes_scanned"},
    ),
    (
        "match-offset",
        ["first-match", "Cargo.toml", "version ="],
        0,
        '查看 match 对象中的 byte_offset 与 line。返回 {"offset":整数,"row":整数}。',
        {"offset": "/match/byte_offset", "row": "/match/line"},
    ),
    (
        "stdout-clipped",
        ["run", "--json", "--max-output-bytes", "12", "/usr/bin/printf 12345678901234567890"],
        0,
        'stdout 对象里的 retained_bytes 和 total_bytes 分别是什么？返回 {"kept":整数,"total":整数}。',
        {"kept": "/stdout/retained_bytes", "total": "/stdout/total_bytes"},
    ),
    (
        "slice-ending",
        ["slice", "Cargo.toml", "--lines", "2:4"],
        0,
        'Get complete and stop_reason. Return {"ok":boolean,"reason":string}.',
        {"ok": "/complete", "reason": "/stop_reason"},
    ),
    (
        "declaration",
        ["outline", "tests/run_bytes_cli.rs", "--language", "rust"],
        0,
        '哪一行首次声明了函数？同时给出函数名。返回 {"line":整数,"fn":字符串}。',
        {"line": "/symbols/0/line", "fn": "/symbols/0/name"},
    ),
    (
        "invalid-record",
        ["jsonl", "validate", "Cargo.toml"],
        1,
        '这次逐行校验为什么失败？给出异常类型和出错行号。返回 {"kind":字符串,"row":整数}。',
        {"kind": "/error/kind", "row": "/error/line"},
    ),
    (
        "short-output",
        ["run", "--json", "/usr/bin/printf ready"],
        0,
        '命令在标准输出写了什么？仅返回 {"text":字符串}。',
        {"text": "/stdout/text"},
    ),
    (
        "grep-absent",
        ["first-match", "Cargo.toml", "no-such-key-praxis"],
        0,
        '请查询 stop_reason 和 lines_scanned，返回 {"stop":字符串,"lines":整数}。',
        {"stop": "/stop_reason", "lines": "/lines_scanned"},
    ),
    (
        "partial-slice",
        ["slice", "Cargo.toml", "--lines", "2:9", "--max-scan-bytes", "60"],
        3,
        '读取 partial、bytes_scanned 及 lines_scanned。返回 {"cut":布尔,"size":整数,"lines":整数}。',
        {"cut": "/partial", "size": "/bytes_scanned", "lines": "/lines_scanned"},
    ),
    (
        "compile-meta",
        ["outline", "tests/native_exec_cli.rs", "--language", "rust"],
        0,
        'language 与 heuristic 分别是什么？返回 {"lang":字符串,"heuristic":布尔}。',
        {"lang": "/language", "heuristic": "/heuristic"},
    ),
    (
        "process-error",
        ["run", "--json", "/usr/bin/false"],
        1,
        '读取 outcome 和 exit_code，返回 {"status":字符串,"code":整数}。',
        {"status": "/outcome", "code": "/exit_code"},
    ),
    (
        "compact-detail",
        ["compact", "toolchain.toml"],
        0,
        '第二个连续片段从原文件的第几行开始？返回 {"start":整数}。',
        {"start": "/runs/1/line"},
    ),
    (
        "heading",
        ["digest", "docs/MACOS_PACKAGE.md"],
        0,
        '把第二个标题的名称和所在行告诉我。返回 {"heading":字符串,"line":整数}。',
        {"heading": "/headings/1/title", "line": "/headings/1/line"},
    ),
    (
        "short-exit",
        ["run", "--json", "/usr/bin/printf warning >&2; exit 17"],
        17,
        '返回错误输出的文字及进程退出码。格式 {"error":字符串,"status":整数}。',
        {"error": "/stderr/text", "status": "/exit_code"},
    ),
    (
        "bounded-search",
        ["first-match", "Cargo.toml", "license", "--max-scan-bytes", "35"],
        3,
        'Get bytes_scanned and complete. Output {"bytes":integer,"done":boolean}.',
        {"bytes": "/bytes_scanned", "done": "/complete"},
    ),
    (
        "error-shape",
        ["jsonl", "count", "toolchain.toml"],
        1,
        '读取 error 对象里的 kind 和 column。只返回 {"kind":字符串,"col":整数}。',
        {"kind": "/error/kind", "col": "/error/column"},
    ),
    (
        "summary-cap",
        ["digest", "docs/SHELL_HOOK.md", "--max-scan-bytes", "370"],
        3,
        '请提取 stop_reason 与 complete，返回 {"reason":字符串,"all":布尔}。',
        {"reason": "/stop_reason", "all": "/complete"},
    ),
    (
        "tool-versions",
        ["hash", "toolchain.toml"],
        0,
        'schema_version 和 bytes_hashed 分别是多少？返回 {"version":整数,"bytes":整数}。',
        {"version": "/schema_version", "bytes": "/bytes_hashed"},
    ),
    (
        "nested-flags",
        ["run", "--json", "/usr/bin/printf shell"],
        0,
        '获取 stdout 对象的 truncated 和 lossy_utf8。返回 {"trunc":布尔,"loss":布尔}。',
        {"trunc": "/stdout/truncated", "loss": "/stdout/lossy_utf8"},
    ),
    (
        "compact-scan",
        ["compact", "docs/TEXT_SEARCH.md"],
        0,
        'Read lines_scanned and output_bytes. Return {"rows":integer,"bytes":integer}.',
        {"rows": "/lines_scanned", "bytes": "/output_bytes"},
    ),
    (
        "version-line",
        ["slice", "Cargo.toml", "--lines", "3:5"],
        0,
        '把切片的首行原文完整抄出，保留空格和引号，返回 {"line":字符串}。',
        {"line": "/lines/0/text"},
    ),
    (
        "last-line",
        ["first-match", "toolchain.toml", "components"],
        0,
        '从命中的原文推断组件列表里第二个元素是什么，返回 {"component":字符串}。',
        {"component": "/match/text"},
    ),
    (
        "raw-stop",
        ["digest", "docs/MACOS_PACKAGE.md", "--max-scan-bytes", "140"],
        3,
        '这次扫描提前停下来的具体原因是什么？抄录原因代码。返回 {"reason":字符串}。',
        {"reason": "/stop_reason"},
    ),
]


def lookup(doc, path):
    for key in path[1:].split("/"):
        doc = doc[int(key)] if isinstance(doc, list) else doc[key]
    return doc


def freeze(binary, dest):
    # Independently reconstruct the expected values from saved bytes.
    assert len(CASES) == len({c[0] for c in CASES}) == 24
    dest.mkdir()
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for name, argv, expected_rc, _, fields in CASES:
            if argv[0] != "run":
                source = argv[2] if argv[0] == "jsonl" else argv[1]
                target = root / source
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if source == "toolchain.toml":
                        target.write_bytes((HERE / "fixtures" / source).read_bytes())
                    else:
                        target.write_bytes(pinned_source(source))
            p = subprocess.run(
                [str(binary), *argv], cwd=root, capture_output=True, timeout=10
            )
            assert p.returncode == expected_rc, (name, p.returncode, p.stderr[:150])
            result = json.loads(p.stdout)
            assert all(type(lookup(result, s)) in (int, str, bool) for s in fields.values())
            assert len(p.stdout) < 3800
            (dest / (name + ".json")).write_bytes(p.stdout)
    manifest = {
        f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(dest.glob("*.json"))
    }
    assert len(manifest) == len(set(manifest.values())) == len(CASES)
    (dest / "hashes").write_text(compact(manifest) + "\n")
    print("Frozen", len(manifest), "receipts")


def tasks(dest):
    import tomllib

    manifest = json.loads((dest / "hashes").read_text())
    assert set(manifest) == {c[0] + ".json" for c in CASES}
    for index, (name, _, _, goal, fields) in enumerate(CASES):
        path = dest / (name + ".json")
        assert hashlib.sha256(path.read_bytes()).hexdigest() == manifest[path.name]
        raw = path.read_text()
        result = json.loads(raw)
        answers = {k: lookup(result, v) for k, v in fields.items()}
        if name == "last-line":
            answers["component"] = tomllib.loads(answers["component"])["components"][1]
        assert chr(96) not in goal
        yield dict(
            block=index // 8 + 1,
            kind=name,
            ext="json",
            raw=raw,
            goal=goal,
            expected=answers,
            proof=list(fields.values()),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("binary", type=Path)
    p.add_argument("dest", type=Path)
    args = p.parse_args()
    freeze(args.binary.resolve(strict=True), args.dest)
    assert len(list(tasks(args.dest))) == 24
