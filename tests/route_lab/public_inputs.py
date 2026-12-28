"""Freeze and verify 24 reading tasks against an immutable public Git tree."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REVISION = "1d5a2211c55f9282a4b10c25ff0f528eb9d14270"
MANIFEST_SHA256 = "bdb2af1e6b254b223de558070fdb4e4fb590f590054700354d6dceba7c84bf83"
ARRAY = {"digest": "headings", "outline": "symbols", "compact": "runs", "slice": "lines"}
ORDINAL = {"outline": 4, "compact": 33, "slice": 6}

# Each case fixes its reading position and binds output keys in question order.
CASES = {
    "digest": (
        (1, "stats-anchor", "docs/RUN_STATS.md", "", "row=line",
         "我要给目录末尾的章节加跳转链接。回执中最后一个标题在哪一行？"),
        (2, "readme-titles", "README.md", "", "first=title last=title",
         "For a contents preview, copy the first and last titles in the reported headings."),
        (3, "session-title", "docs/SESSION_READINESS.md", "", "heading=title",
         "给文档卡片填写标题，请原样抄录回执中第一个标题的 title。"),
        (6, "search-lines", "docs/TEXT_SEARCH.md", "", "rows=lines_scanned",
         "For a document length check, copy the top-level lines_scanned total from the receipt."),
        (5, "migration-section", "docs/DOCUMENT_MIGRATION.md", "", "title=title row=line",
         "我要抽查目录正中的章节。按 headings 的原顺序，取正中一项的标题和行号。"),
        (6, "guide-volume", "docs/ROUTING.md", "", "scanned=bytes_scanned",
         "For the input volume report, what byte count does the top-level bytes_scanned field show?"),
    ),
    "outline": (
        (1, "bounded-symbol", "src/bounded_text.rs", "--language rust", "symbol=name",
         "For a review bookmark, copy the name of the last entry in the symbols list."),
        (2, "package-span", "tests/package_macos.py", "--language python", "start=line end=line",
         "我要标出声明列表的范围。按 symbols 的返回顺序，首项和末项的行号分别是多少？"),
        (3, "spill-declaration", "src/spill.rs", "--language rust", "kind=kind name=name",
         "For the opening entry of my symbol index, copy the first symbol's kind and name."),
        (4, "outline-location", "src/outline.rs", "--language rust", "row=line",
         "我要跳转到符号列表里的第 4 个声明。从第 1 项起数，它的行号是多少？"),
        (5, "selection-sample", "tests/select_macos.py", "--language python", "symbol=name",
         "For a spot check, copy the name of the middle entry in symbols, keeping the reported order."),
        (4, "artifact-entry", "src/artifact.rs", "--language rust", "symbol=name",
         "我要核对符号索引，从 symbols 第 1 项起数，请抄录第 4 项的 name。"),
    ),
    "compact": (
        (1, "bytes-tail", "tests/run_bytes_cli.rs", "", "row=line",
         "我要检查压缩记录的末段。回执中 runs 最后一项的起始行号 line 是多少？"),
        (2, "manifest-boundaries", "Cargo.toml", "", "first=text last=text",
         "For a round-trip check, copy the text of the first and last runs, including trailing newlines."),
        (3, "search-header", "tests/text_search_cli.rs", "", "header=text",
         "我要检查文件头是否保留了换行。请原样提取 runs 首项的 text，保留末尾换行符。"),
        (4, "batch-record", "tests/batch_cli.rs", "", "text=text",
         "For a restore check, copy the text of the 33rd run, counting from one. Preserve all whitespace."),
        (5, "native-sample", "tests/native_exec_cli.rs", "", "text=text",
         "请抽查 runs 正中间那一项，原样抄录 text，包括行首空格和末尾换行符。"),
        (6, "contract-size", "src/contract.rs", "", "rows=lines_scanned bytes=output_bytes",
         "For the compression log, copy the top-level lines_scanned and output_bytes totals."),
    ),
    "slice": (
        (1, "document-boundary", "src/document.rs", "--lines 3:78", "text=text",
         "I need a bookmark for the end of this excerpt. Copy the text of the last entry in lines."),
        (2, "markdown-span", "src/document_markdown.rs", "--lines 6:88", "start=line end=line",
         "我要为这个摘录标注出处。请取回执中 lines 首项和末项的原始行号。"),
        (3, "compact-opening", "src/compact.rs", "--lines 17:108", "row=line text=text",
         "To label this excerpt, copy the source line number and exact text of the first entry in lines."),
        (4, "search-excerpt", "src/text_search.rs", "--lines 5:64", "text=text",
         "我要核对摘录内容。从回执中 lines 的第 1 项起数，请原样抄录第 6 项的 text。"),
        (5, "digest-sample", "src/content_digest.rs", "--lines 25:97", "text=text",
         "For an indentation check, copy the middle entry's text in lines exactly, including leading spaces."),
        (6, "atomic-read", "src/atomic.rs", "--lines 20:210", "rows=lines_scanned bytes=bytes_scanned",
         "我要登记读取开销，请取回执顶层的 lines_scanned 和 bytes_scanned。"),
    ),
}


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _encode(value):
    # Preserve field order, including the order of answer keys relative to proof.
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def _specs():
    for cmd, cases in CASES.items():
        for block, name, path, flags, fields, prompt in cases:
            yield "public-" + name, block, [cmd, *flags.split(), path], fields, prompt


def _question(spec, data):
    kind, block, argv, fields, prompt = spec
    cmd = argv[0]
    raw = data.decode("utf-8")
    doc = json.loads(raw)
    array = ARRAY[cmd]
    rows = doc[array]
    n = len(rows)
    if not doc["complete"] or not n or len(data) >= 50 * 1024 or (block == 5 and n % 2 == 0):
        raise ValueError(f"Invalid receipt for {kind}")
    indices = {1: [n - 1], 2: [0, n - 1], 3: [0], 5: [n // 2]}
    if block == 4:
        indices[4] = [ORDINAL[cmd] - 1]
    proof, expected, schema = [], {}, []
    english = prompt.isascii()
    for i, binding in enumerate(fields.split()):
        key, field = binding.split("=")
        if block == 6:
            value = doc[field]
            proof.append(f"/{field}")
        else:
            positions = indices[block]
            index = positions[i if block == 2 else 0]
            value = rows[index][field]
            proof.append(f"/{array}/{index}/{field}")
        expected[key] = value
        label = {int: ("整数", "integer"), str: ("字符串", "string")}[type(value)][english]
        schema.append(f'"{key}":{label}')
    goal = prompt + (" Return only JSON " if english else "仅返回 JSON ") + "{" + ",".join(schema)
    goal += "}." if english else "}。"
    return dict(kind=kind, block=block, raw=raw, sha256=_hash(data), requires_last=block in (1, 2),
                proof=proof, expected=expected, goal=goal)


def _entry(task, argv, source_hash):
    return dict(command=argv, source_sha256=source_hash,
                **{k: v for k, v in task.items() if k != "raw"})


def _verify_manifest(data):
    digest = _hash(data)
    if digest != MANIFEST_SHA256:
        raise ValueError(f"Public input manifest mismatch: {digest}")


def freeze(binary, folder, *, repo=Path(__file__).resolve().parent):
    """Create a fresh receipt directory without reading any working-tree input."""
    binary, folder = Path(binary).resolve(strict=True), Path(folder)
    folder.mkdir(parents=True)
    git_env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
    records = []
    with tempfile.TemporaryDirectory() as tmp:
        for spec in _specs():
            kind, _, argv, _, _ = spec
            path = argv[-1]
            src = subprocess.check_output(
                ["git", "cat-file", "blob", REVISION + ":" + path], cwd=repo, env=git_env, timeout=20
            )
            target = Path(tmp) / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(src)
            data = subprocess.check_output([binary, *argv], cwd=tmp, timeout=20)
            (folder / (kind + ".json")).write_bytes(data)
            records.append(_entry(_question(spec, data), argv, _hash(src)))
    manifest = _encode(dict(revision=REVISION, items=records))
    _verify_manifest(manifest)
    (folder / "manifest.json").write_bytes(manifest)
    tasks(folder)
    return MANIFEST_SHA256


def tasks(folder):
    """Verify the entire set before exposing any task, even when only one is requested."""
    folder = Path(folder)
    manifest = (folder / "manifest.json").read_bytes()
    _verify_manifest(manifest)
    records = json.loads(manifest)
    if records["revision"] != REVISION:
        raise ValueError("Unexpected public revision")
    result = []
    for spec, entry in zip(_specs(), records["items"], strict=True):
        kind, _, argv, _, _ = spec
        data = (folder / (kind + ".json")).read_bytes()
        task = _question(spec, data)
        if _encode(_entry(task, argv, entry["source_sha256"])) != _encode(entry):
            raise ValueError(f"Public task mismatch: {kind}")
        result.append(task)
    return result


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python3 -B public_inputs.py BIN NEWDIR")
    print(freeze(*sys.argv[1:]))
