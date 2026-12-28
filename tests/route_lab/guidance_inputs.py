"""Public offline holdout, Python 3.11+. Run freeze from the repository checkout.

python3 -B guidance_inputs.py BINARY NEW_FOLDER
python3 -B guidance_inputs.py --check FOLDER

The binary receives only a fixed command and a public blob named input.
No prompt, answer, task identifier or proof is ever passed to it.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
from tempfile import TemporaryDirectory
import tomllib

PIN = "a8baa96a19b7bb58329f931492867830a43778f5"
MANIFEST = "020bc8fb8c6a00426cb0d2453541cbdd8880dd1cccd9b849dcb911f6831920f2"
# Six per group. Pipe delimiters become backticks in the final question.
# Bindings are output:source pairs, typed predicates, or raw-text extractors.
CASES = (
    ("nav", "docs/BATCH_INPUTS.md", "digest",
     "给目录链接补锚点，提取 |/headings/2/title| 和 |/headings/2/line|。",
     "label:/headings/2/title row:/headings/2/line"),
    ("atomic", "src/atomic.rs", "outline --language rust",
     "Check the index entry at |/symbols/5/name| and report its |/symbols/5/kind| as well.",
     "id:/symbols/5/name category:/symbols/5/kind"),
    ("hook", "src/shell_hook.rs", "slice --lines 7:35",
     "对照源码切片，逐字抄录 |/lines/5/text|，同时给出 |/lines/5/line|。",
     "content:/lines/5/text row:/lines/5/line"),
    ("offset", "src/first_match.rs", "first-match 'pub fn'",
     "For an editor jump, retrieve byte_offset and line inside the match object.",
     "position:/match/byte_offset row:/match/line"),
    ("hashed", "src/slice.rs", "hash",
     "请从这份哈希回执中读取 bytes_hashed。",
     "size:/bytes_hashed"),
    ("inventory", "src/lib.rs", "compact",
     "Read lines_scanned and bytes_scanned from the compaction receipt.",
     "rows:/lines_scanned bytes:/bytes_scanned"),

    ("depth", "docs/ROUTING_CONTROLS.md", "digest",
     "统计目录中满足 |/headings/*/level == 2| 的条目总数。",
     ("/headings", "/level", 2, "")),
    ("constants", "src/contract.rs", "outline --language rust",
     'Count entries matching |/symbols/*/kind == "const"|. Also report |/language|.',
     ("/symbols", "/kind", "const", "lang:/language")),
    ("empty", "src/document.rs", "slice --lines 1:130",
     '统计 lines 数组中 text 恰好等于空字符串 "" 的记录数。',
     ("/lines", "/text", "", "")),
    ("blank", "LICENSE", "compact",
     r'Count runs matching |/runs/*/text == "\n"|. Each matching run counts once.',
     ("/runs", "/text", "\n", "")),
    ("structures", "src/mcp.rs", "outline --language rust",
     '这份声明索引的 symbols 数组里，kind 字段为字符串 "struct" 的项共有多少个？',
     ("/symbols", "/kind", "struct", "")),
    ("braces", "src/jsonl.rs", "slice --lines 21:280",
     'Count |/lines/*/text == "}"| in this excerpt and include |/lines_scanned|.',
     ("/lines", "/text", "}", "rows:/lines_scanned")),

    ("jump", "src/content_digest.rs", "first-match 'pub '",
     "首次命中位于源文件第几行？匹配串开头离文件起点有几个字节？",
     "row:/match/line distance:/match/byte_offset"),
    ("chapter", "docs/FILE_HASH.md", "digest",
     "What is the second heading in this table of contents, and what is its heading level?",
     "caption:/headings/1/title depth:/headings/1/level"),
    ("opening", "src/document_markdown.rs", "outline --language rust",
     "按索引里的顺序，第一项声明叫什么？它在源文件的哪一行？",
     "identifier:/symbols/0/name row:/symbols/0/line"),
    ("lock", "Cargo.lock", "slice --lines 27:173",
     "Copy the second line of this lockfile excerpt verbatim and include its original file line number.",
     "entry:/lines/1/text row:/lines/1/line"),
    ("volume", "docs/FIRST_MATCH.md", "compact",
     "这次生成压缩记录扫描了原文几行、共几字节？",
     "rows:/lines_scanned size:/bytes_scanned"),
    ("format", "docs/OUTPUT_SPILL.md", "digest",
     "Which document format is recorded in this outline and how many lines were scanned?",
     "source_format:/format rows:/lines_scanned"),

    ("types", "src/sessions.rs", "first",
     "Find the first physical line containing |pub struct|. Report the line number and the declared type name.",
     ("pub struct", "type_name")),
    ("methods", "src/readiness.rs", "first",
     "定位首次出现 |pub fn| 的那一行，给出从 1 开始的行号与该函数的标识符。",
     ("pub fn", "function")),
    ("limit", "src/spill.rs", "first",
     "Copy the first line containing |pub const| exactly, excluding the line terminator.",
     ("pub const", "")),
    ("pattern", "docs/TEXT_SEARCH.md", "excerpt 3:3",
     "按文档说明，搜索模式允许的最小和最大 UTF-8 字节数分别是多少？",
     "range"),
    ("build", "Cargo.toml", "excerpt 11:16",
     "Read the library name and the binary target's source path from this manifest excerpt.",
     "targets"),
    ("fields", "src/compact.rs", "excerpt 9:14",
     "这段 Rust 声明里的结构体叫什么？其中 text 成员的类型如何拼写？",
     "member"),
)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pack(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def lookup(doc, pointer):
    for key in pointer.split("/")[1:]:
        doc = doc[int(key)] if isinstance(doc, list) else doc[key]
    return doc


def evaluate(cmd, binding, text):
    if cmd == "first":
        literal, key = binding
        hits = [(i, s) for i, s in enumerate(text.splitlines(), 1) if literal in s]
        require(len(hits) >= 2, "expected repeated literal")
        n, line = hits[0]
        value = re.search(re.escape(literal) + r"\s+(\w+)", line)[1]
        answer = {"row": n, key: value} if key else {"content": line}
        return "log", answer, {"first": literal}
    if cmd.startswith("excerpt "):
        if binding == "range":
            lower, upper = re.search(r"(\d+)–(\d+) UTF-8 bytes", text).groups()
            answer = {"min": int(lower), "max": int(upper)}
        elif binding == "targets":
            d = tomllib.loads(text)
            answer = {"library": d["lib"]["name"], "source": d["bin"][0]["path"]}
        else:
            answer = {"name": re.search(r"struct (\w+)", text)[1],
                      "field_type": re.search(r"text: (\w+)", text)[1]}
        return "txt", answer, ["*"]
    doc = json.loads(text)
    require(doc["schema_version"] == 2 and doc.get("complete", cmd == "hash") is True,
            "incomplete or unsupported receipt")
    require(doc.get("output_bytes", len(text.encode())) == len(text.encode()), "invalid byte count")
    answer, predicate = {}, None
    if isinstance(binding, tuple):
        array, field, equals, binding = binding
        rows = lookup(doc, array)
        predicate = [array, field, equals]
        answer["n"] = sum(pack(lookup(row, field)) == pack(equals) for row in rows)
        require(0 < answer["n"] < len(rows), "degenerate count")
    fields = []
    for pair in binding.split():
        name, path = pair.split(":")
        answer[name] = lookup(doc, path)
        fields.append(path)
    return "json", answer, (dict(eq=predicate, fields=fields) if predicate else fields)


def make(i, data):
    name, src, cmd, ask, binding = CASES[i]
    raw = data.decode("utf-8")
    ext, expected, proof = evaluate(cmd, binding, raw)
    cn = bool(re.search(r"[\u4e00-\u9fff]", ask))
    types = {int: "整数", str: "字符串"} if cn else {int: "integer", str: "string"}
    shape = ",".join(f'"{k}":{types[type(v)]}' for k, v in expected.items())
    goal = ask.replace("|", chr(96)) + (" 只返回 JSON " if cn else " Return only JSON ") + "{" + shape + "}"
    require(1 <= len(expected) <= 2 and all(type(v) in types for v in expected.values()), name)
    require(len(data) <= 4096 or len(data) not in expected.values(), "size cue would match answer")
    return dict(kind="guide-" + name, block=1 + i // 6, ext=ext, raw=raw, sha256=sha(data),
                goal=goal, proof=proof, expected=expected)



def metadata(i, item, source_sha):
    return dict(commit=PIN, source=CASES[i][1], source_sha256=source_sha, operation=CASES[i][2],
                **{k: item[k] for k in ("block", "ext", "sha256", "goal", "expected", "proof")},
                proof_sha256=sha(pack(item["proof"]).encode()))


def tasks(folder: Path):
    folder = Path(folder)
    serialized = (folder / "hashes").read_bytes()
    require(sha(serialized) == MANIFEST, "unexpected manifest digest")
    stored = json.loads(serialized)
    batch = []
    for i, case in enumerate(CASES):
        kind = "guide-" + case[0]
        item = make(i, (folder / (kind + ".input")).read_bytes())
        expected = metadata(i, item, stored[kind]["source_sha256"])
        require(pack(stored[kind]) == pack(expected), kind)
        batch.append(item)
    require(len(stored) == len(batch) == len({t["sha256"] for t in batch}) == 24,
            "wrong or duplicate inputs")
    require(len({t["goal"] for t in batch}) == 24, "duplicate question")
    yield from batch


def freeze(binary: Path, folder: Path):
    binary, folder = Path(binary).resolve(strict=True), Path(folder)
    if folder.exists() or folder.is_symlink():
        raise FileExistsError(folder)
    folder.parent.mkdir(parents=True, exist_ok=True)
    data, meta = {}, {}
    with TemporaryDirectory(dir=folder.parent) as tmp:
        root = Path(tmp)
        for i, (_, src, cmd, _, _) in enumerate(CASES):
            blob = subprocess.check_output(["git", "show", f"{PIN}:{src}"],
                                           env=dict(os.environ, GIT_NO_LAZY_FETCH="1"), timeout=10)
            if cmd == "first":
                raw = blob
            elif cmd.startswith("excerpt "):
                lo, hi = map(int, cmd.split()[1].split(":"))
                raw = b"".join(blob.splitlines(keepends=True)[lo - 1:hi])
                require(0 < len(raw) <= 512, "invalid short excerpt")
            else:
                op, *flags = shlex.split(cmd)
                (root / "input").write_bytes(blob)
                raw = subprocess.check_output([str(binary), op, "input", *flags], cwd=root,
                                              stdin=subprocess.DEVNULL, timeout=10)
            if cmd == "hash":
                d = json.loads(raw)
                require(d["sha256"] == sha(blob) and d["bytes_hashed"] == len(blob), "source hash")
            item = make(i, raw)
            data[item["kind"]] = raw
            meta[item["kind"]] = metadata(i, item, sha(blob))
    serialized = (pack(meta) + "\n").encode()
    require(sha(serialized) == MANIFEST, "unexpected frozen corpus")
    folder.mkdir()
    for key, raw in data.items():
        (folder / (key + ".input")).write_bytes(raw)
    (folder / "hashes").write_bytes(serialized)
    require(len(list(tasks(folder))) == 24, "failed readback")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check == bool(args.binary):
        parser.error("supply BINARY NEW_FOLDER or --check FOLDER")
    if not args.check:
        freeze(args.binary, args.folder)
    print(len(list(tasks(args.folder))), sha((args.folder / "hashes").read_bytes()))
