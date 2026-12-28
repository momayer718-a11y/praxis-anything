"""Sixteen held-out requests on new source files at the same pinned revision.

The questions, bindings and file set are fixed before inference. Keep
failures including items not in the initial sample. The source snapshot
contains no model replies, user files or generated logs.
"""

import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import compact
from receipts import lookup, pinned_source

# No selector markup. A trailing -1 in an array path means the last
# element to the grader. The host never gets these bindings.
CASES = [
    (
        "hash-version",
        "docs/FILE_HASH.md",
        "hash input",
        '这次计算摘要的文件多大？回执使用第几版格式？返回 {"size":整数,"version":整数}。',
        {"size": "/bytes_hashed", "version": "/schema_version"},
    ),
    (
        "spill-location",
        "src/spill.rs",
        "first-match input pub",
        '目标第一次命中在原文件第几行，行首离文件开头几个字节？返回 {"row":整数,"offset":整数}。',
        {"row": "/match/line", "offset": "/match/byte_offset"},
    ),
    (
        "validate-doc",
        "docs/SESSION_READINESS.md",
        "jsonl validate input",
        '校验器在哪里报错？给出原因代号和所在行。返回 {"cause":字符串,"row":整数}。',
        {"cause": "/error/kind", "row": "/error/line"},
    ),
    (
        "license-name",
        "scripts/package-macos.py",
        "outline input --language python",
        '请给出清单中第一个声明的名称与类型，保留原文。返回 {"id":字符串,"type":字符串}。',
        {"id": "/symbols/0/name", "type": "/symbols/0/kind"},
    ),
    (
        "package-title",
        "docs/MIGRATION_STATUS.md",
        "digest input",
        '第3个标题的行号和名称是什么？返回 {"row":整数,"label":字符串}。',
        {"row": "/headings/2/line", "label": "/headings/2/title"},
    ),
    (
        "mcp-last",
        "README.md",
        "digest input",
        '最后一个标题是什么？返回 {"label":字符串}。',
        {"label": "/headings/-1/title"},
    ),
    (
        "doctor-excerpt",
        "src/doctor.rs",
        "slice input --lines 1:30",
        '代码切片的第九项文本是什么？保留开头空格。返回 {"s":字符串}。',
        {"s": "/lines/8/text"},
    ),
    (
        "document-info",
        "src/document.rs",
        "outline input --language rust",
        '索引对应什么语言？是不是只产出了部分结果？返回 {"lang":字符串,"cut":布尔}。',
        {"lang": "/language", "cut": "/partial"},
    ),
    (
        "bounded-meta",
        "src/bounded_text.rs",
        "compact input",
        '压缩时一共检查了几行？生成回执的字节数是多少？返回 {"rows":整数,"size":整数}。',
        {"rows": "/lines_scanned", "size": "/output_bytes"},
    ),
    (
        "ready-copy",
        "src/readiness.rs",
        "cat",
        'How many bytes were retained in standard output? Was it clipped? Return {"kept":integer,"cut":boolean}.',
        {"kept": "/stdout/retained_bytes", "cut": "/stdout/truncated"},
    ),
    (
        "process-tail",
        "src/process.rs",
        "slice input --lines 70:140",
        '切片最后一项对应源文件哪一行？返回 {"row":整数}。',
        {"row": "/lines/-1/line"},
    ),
    (
        "agent-declaration",
        "src/stats.rs",
        "outline input --language rust",
        'Return the identifier and source line of the sixth declaration as {"id":string,"row":integer}.',
        {"id": "/symbols/5/name", "row": "/symbols/5/line"},
    ),
    (
        "provision-fragment",
        "tests/benchmark_mcp.py",
        "compact input",
        '第十三段从原始文件的第几行起，重复了几次？返回 {"row":整数,"copies":整数}。',
        {"row": "/runs/12/line", "copies": "/runs/12/count"},
    ),
    (
        "artifact-diagnostic",
        "src/artifact.rs",
        "cat",
        '这次执行标准错误总计写了几字节，有发生截断吗？返回 {"size":整数,"cut":布尔}。',
        {"size": "/stderr/total_bytes", "cut": "/stderr/truncated"},
    ),
    (
        "mcp-range",
        "src/mcp.rs",
        "slice input --lines 11:110",
        '切片的第一项和最后一项在源文件中分别是第几行？返回 {"start":整数,"end":整数}。',
        {"start": "/lines/0/line", "end": "/lines/-1/line"},
    ),
    (
        "diff-final",
        "src/text_search.rs",
        "outline input --language rust",
        'Give the name and type of the last declaration. Return {"id":string,"type":string}.',
        {"id": "/symbols/-1/name", "type": "/symbols/-1/kind"},
    ),
]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def freeze(old, folder):
    assert len(CASES) == len({r[1] for r in CASES}) == 16
    folder.mkdir()
    manifest = {}
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for name, source, cmd, _, _ in CASES:
            src = pinned_source(source)
            (root / "input").write_bytes(src)
            argv = (
                [
                    "run",
                    "--root",
                    str(root),
                    "--max-output-bytes",
                    "65536",
                    "--json",
                    "/bin/cat input",
                ]
                if cmd == "cat"
                else cmd.split()
            )
            p = subprocess.run(
                [str(old), *argv], cwd=root, capture_output=True, timeout=10, check=False
            )
            assert p.returncode == int(name == "validate-doc"), (name, p.returncode, p.stderr[:90])
            doc = json.loads(p.stdout)
            if cmd == "cat":
                assert doc["stdout"]["text"].encode() == src and not doc["stdout"]["truncated"]
            (folder / (name + ".json")).write_bytes(p.stdout)
            manifest[name] = {"input": sha(src), "output": sha(p.stdout)}
    (folder / "hashes").write_text(compact(manifest) + "\n")
    assert len({item["input"] for item in manifest.values()}) == 16
    assert len({item["output"] for item in manifest.values()}) == 16
    assert len(list(tasks(folder))) == 16


def tasks(folder):
    manifest = json.loads((folder / "hashes").read_text())
    assert set(manifest) == {v[0] for v in CASES}
    for name, _, _, goal, bindings in CASES:
        raw = (folder / (name + ".json")).read_bytes()
        assert sha(raw) == manifest[name]["output"]
        doc = json.loads(raw)
        paths = {}
        for key, binding in bindings.items():
            if "/-1/" in binding:
                array, tail = binding.split("/-1/")
                items = lookup(doc, array)
                assert type(items) is list and items
                binding = f"{array}/{len(items) - 1}/{tail}"
            paths[key] = binding
        expected = {k: lookup(doc, v) for k, v in paths.items()}
        assert all(type(v) in (int, str, bool) for v in expected.values())
        assert chr(96) not in goal
        yield {
            "ext": "json",
            "kind": name,
            "raw": raw.decode(),
            "goal": goal,
            "proof": list(paths.values()),
            "expected": expected,
        }
