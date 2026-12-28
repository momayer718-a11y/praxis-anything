"""Extra questions about endpoints, separate from the sealed 80-task study."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import compact
from heldout import sha
from receipts import lookup, pinned_source

# File, fixed argv, user request, answer bindings. Only the scorer reads bindings.
CASES = [
    (
        "src/bin/praxis-next.rs",
        "slice input --lines 7:120",
        '切片的最后一项在源文件中是哪一行？返回 {"row":整数}。',
        {"row": "/lines/-1/line"},
    ),
    (
        "src/atomic.rs",
        "compact input",
        '压缩清单的最后一段起始于第几行，重复了多少次？返回 {"row":整数,"copies":整数}。',
        {"row": "/runs/-1/line", "copies": "/runs/-1/count"},
    ),
    (
        "src/lib.rs",
        "outline input --language rust",
        '列出的最后一个声明叫什么？返回 {"id":字符串}。',
        {"id": "/symbols/-1/name"},
    ),
    (
        "src/slice.rs",
        "outline input --language rust",
        'Give the name and source line of the last declaration. Return {"id":string,"row":integer}.',
        {"id": "/symbols/-1/name", "row": "/symbols/-1/line"},
    ),
    (
        "tests/batch_cli.rs",
        "slice input --lines 9:89",
        'Which original line supplied the last entry? Return {"row":integer}.',
        {"row": "/lines/-1/line"},
    ),
    (
        "src/client_config.rs",
        "compact input",
        '最后一个连续片段从哪一行开始？返回 {"start":整数}。',
        {"start": "/runs/-1/line"},
    ),
    (
        "src/content_digest.rs",
        "slice input --lines 11:31",
        '把最后一项的内容原样抄出，保留缩进。返回 {"s":字符串}。',
        {"s": "/lines/-1/text"},
    ),
    (
        "tests/shell_hook_cli.rs",
        "outline input --language rust",
        '索引中最后一个声明的类型和定义行号分别是什么？返回 {"category":字符串,"row":整数}。',
        {"category": "/symbols/-1/kind", "row": "/symbols/-1/line"},
    ),
    (
        "src/document_markdown.rs",
        "compact input",
        '第一个和最后一个连续片段从原文件的哪两行开始？返回 {"a":整数,"b":整数}。',
        {"a": "/runs/0/line", "b": "/runs/-1/line"},
    ),
    (
        "tests/stats_cli.rs",
        "slice input --lines 21:160",
        '切片的第一项和最后一项对应源文件第几行？返回 {"begin":整数,"end":整数}。',
        {"begin": "/lines/0/line", "end": "/lines/-1/line"},
    ),
    (
        "tests/client_config_cli.rs",
        "outline input --language rust",
        '报告里的第一个和最后一个声明名称是什么？返回 {"a":字符串,"b":字符串}。',
        {"a": "/symbols/0/name", "b": "/symbols/-1/name"},
    ),
    (
        "src/outline.rs",
        "slice input --lines 17:72",
        'Give the line numbers of the first and last items. Return {"start":integer,"end":integer}.',
        {"start": "/lines/0/line", "end": "/lines/-1/line"},
    ),
    (
        "tests/client_config_stage_cli.rs",
        "outline input --language rust",
        '索引首尾两个声明分别位于哪一行？返回 {"start":整数,"end":整数}。',
        {"start": "/symbols/0/line", "end": "/symbols/-1/line"},
    ),
    (
        "src/shell_hook.rs",
        "compact input",
        '压缩清单的第一段和最后一段各自重复了多少次？返回 {"a":整数,"b":整数}。',
        {"a": "/runs/0/count", "b": "/runs/-1/count"},
    ),
    (
        "src/sessions.rs",
        "slice input --lines 7:48",
        '切片首尾两项的原始行号是什么？返回 {"a":整数,"b":整数}。',
        {"a": "/lines/0/line", "b": "/lines/-1/line"},
    ),
    (
        "tests/text_search_cli.rs",
        "outline input --language rust",
        'What are the names of the first and last symbols? Return {"a":string,"b":string}.',
        {"a": "/symbols/0/name", "b": "/symbols/-1/name"},
    ),
]


def freeze(old, folder):
    folder.mkdir()
    manifest = {}
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        assert len({Path(case[0]).stem for case in CASES}) == len(CASES) == 16
        for source, command, _, _ in CASES:
            name = Path(source).stem
            data = pinned_source(source)
            (root / "input").write_bytes(data)
            raw = subprocess.check_output([str(old), *command.split()], cwd=root, timeout=10)
            assert json.loads(raw)["complete"] is True
            (folder / (name + ".json")).write_bytes(raw)
            manifest[name] = {"input": sha(data), "output": sha(raw)}
    assert len({entry["input"] for entry in manifest.values()}) == len(CASES)
    assert len({entry["output"] for entry in manifest.values()}) == len(CASES)
    (folder / "hashes").write_text(compact(manifest) + "\n")


def tasks(folder):
    checks = json.loads((folder / "hashes").read_text())
    assert len(checks) == len(CASES) == 16
    for i, (source, cmd, goal, bindings) in enumerate(CASES):
        name = Path(source).stem
        raw = (folder / (name + ".json")).read_bytes()
        assert sha(raw) == checks[name]["output"]
        obj = json.loads(raw)
        paths = {}
        for key, pointer in bindings.items():
            if "/-1/" in pointer:
                prefix, rest = pointer.split("/-1/")
                arr = lookup(obj, prefix)
                assert isinstance(arr, list) and len(arr) > 2
                pointer = f"{prefix}/{len(arr) - 1}/{rest}"
            paths[key] = pointer
        expected = {k: lookup(obj, v) for k, v in paths.items()}
        assert all(type(v) in [str, int] for v in expected.values())
        yield {
            "kind": name,
            "block": 1 + i // 8,
            "goal": goal,
            "proof": list(paths.values()),
            "expected": expected,
            "sha256": sha(raw),
            "raw": raw.decode("utf-8"),
        }


def regression(folder):
    """All prior held-out questions requiring a final item, including successes."""
    import heldout

    shapes = {
        name: fields
        for name, _, _, _, fields in heldout.CASES
        if any("/-1/" in ptr for ptr in fields.values())
    }
    assert len(shapes) == 4
    for item in heldout.tasks(folder):
        if item["kind"] not in shapes:
            continue
        pair = any("/0/" in ptr for ptr in shapes[item["kind"]].values())
        yield dict(item, block=2 if pair else 1, sha256=sha(item["raw"].encode()))
