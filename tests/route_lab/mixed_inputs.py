"""Frozen positional and document questions for the public 9435f7f release.

Use a trusted release binary. Read pinned content from Git, then call
slice, compact, outline --language rust and digest. Store output in a new
directory. After freezing, tasks and extra require no CLI or repository.

A full Git clone supplies exact source bytes from the published revision.
Each input and receipt must match the pins below. Never show the grading
paths, answer bindings, block, file name or negative labels to a planner.
"""

import argparse
import hashlib
import json
from tempfile import TemporaryDirectory
from pathlib import Path
import re
import subprocess

SOURCE = "9435f7f829a995e09938c206b34640d4d2cacf4e"
# Independent IDs, public source, command arguments, role, user text and bindings.
# -1 and mid resolve before scoring. All exposed proof pointers are absolute.
# Roles 1 and 2 preserve the endpoints convention. 3 first, 4 ordinal,
# 5 unique central entry, 6 document metadata. Block 0 is for extra only.
CASES = [
    (
        "m01",
        "tests/route_lab/test_measurement.py",
        "slice 25:60",
        6,
        'How many source bytes were scanned, and how many bytes are in the slice receipt itself? Return {"scanned":integer,"receipt":integer}.',
        {"scanned": "/bytes_scanned", "receipt": "/output_bytes"},
    ),
    (
        "m02",
        "tests/fanout_workflows.py",
        "compact",
        5,
        '按压缩清单中的顺序，正中间那一段从原文件第几行开始？返回 {"start":整数}。',
        {"start": "/runs/mid/line"},
    ),
    (
        "m03",
        "tests/route_lab/test_focus.py",
        "slice 7:10",
        2,
        '请给出切片首项与末项各自的源文件行号，空行也算一项。返回 {"lo":整数,"hi":整数}。',
        {"lo": "/lines/0/line", "hi": "/lines/-1/line"},
    ),
    (
        "m04",
        "src/route.rs",
        "outline",
        4,
        '从第一条开始数，声明索引的第七条叫什么，属于哪一类？类别沿用索引原文。返回 {"name":字符串,"category":字符串}。',
        {"name": "/symbols/6/name", "category": "/symbols/6/kind"},
    ),
    (
        "m05",
        "tests/route_lab/replicates.py",
        "slice 21:49",
        1,
        'Which source line is represented by the final item in this slice? Return {"at":integer}.',
        {"at": "/lines/-1/line"},
    ),
    (
        "m06",
        "docs/PAIRED_WORKFLOWS.md",
        "digest",
        3,
        'What is the exact title of the first heading in the index? Return {"heading":string}.',
        {"heading": "/headings/0/title"},
    ),
    (
        "m07",
        "tests/first_match.py",
        "compact",
        3,
        'Copy the text of the first compressed run exactly, including its ending newline. Return {"body":string}.',
        {"body": "/runs/0/text"},
    ),
    (
        "m08",
        "tests/route_lab/test_host.py",
        "slice 11:15",
        4,
        'Counting the opening blank line as item one, give the source line number and exact text of the second slice item. Return {"row":integer,"code":string}.',
        {"row": "/lines/1/line", "code": "/lines/1/text"},
    ),
    (
        "m09",
        "tests/route_lab/summary.py",
        "compact",
        6,
        '压缩前一共扫描了多少行原文？整份 JSON 回执占多少字节？返回 {"rows":整数,"size":整数}。',
        {"rows": "/lines_scanned", "size": "/output_bytes"},
    ),
    (
        "m10",
        "tests/route_lab/errors.py",
        "compact",
        2,
        'What are the original starting line numbers of the first and last compressed runs? Return {"left":integer,"right":integer}.',
        {"left": "/runs/0/line", "right": "/runs/-1/line"},
    ),
    (
        "m11",
        "tests/route_lab/replay.py",
        "slice 18:22",
        1,
        '请照抄切片最后一项保存的代码，保留所有空格和标点。返回 {"code":字符串}。',
        {"code": "/lines/-1/text"},
    ),
    (
        "m12",
        "docs/ROUTING.md",
        "digest",
        5,
        'Across all heading levels, what title sits exactly in the middle of the index, and on which line? Return {"title":string,"row":integer}.',
        {"title": "/headings/mid/title", "row": "/headings/mid/line"},
    ),
    (
        "m13",
        "tests/paired_workflows.py",
        "compact",
        4,
        'Counting compressed runs from one, where does run 41 start and how many source lines does it represent? Return {"line":integer,"copies":integer}.',
        {"line": "/runs/40/line", "copies": "/runs/40/count"},
    ),
    (
        "m14",
        "tests/route_lab/confirmation.py",
        "slice 15:20",
        3,
        '这份切片的第一条记录出自原文件第几行？请一并给出这条记录的代码原文。返回 {"line":整数,"code":字符串}。',
        {"line": "/lines/0/line", "code": "/lines/0/text"},
    ),
    (
        "m15",
        "tests/route_lab/preplanned.py",
        "slice 13:31",
        5,
        '切片中恰好位于正中央的那条记录保存了什么代码？照抄原文，保留行首缩进。返回 {"code":字符串}。',
        {"code": "/lines/mid/text"},
    ),
    (
        "m16",
        "tests/select_macos.py",
        "compact",
        1,
        '压缩清单最末一段保存的文本是什么？按原样保留缩进和末尾的换行符。返回 {"text":字符串}。',
        {"text": "/runs/-1/text"},
    ),
    (
        "m17",
        "src/first_match.rs",
        "outline",
        6,
        'Which programming language does the declaration index report, and how many source bytes were scanned? Return {"lang":string,"bytes":integer}.',
        {"lang": "/language", "bytes": "/bytes_scanned"},
    ),
    (
        "m18",
        "tests/projection_edges.py",
        "compact",
        2,
        '压缩后的首尾两个片段各保存了什么文本？请保留原有空格和换行符。返回 {"front":字符串,"back":字符串}。',
        {"front": "/runs/0/text", "back": "/runs/-1/text"},
    ),
    (
        "m19",
        "tests/route_lab/verify.py",
        "slice 21:43",
        4,
        '切片按给出的顺序从一开始计数。第22项来自哪一行，代码原文是什么？保留缩进。返回 {"line":整数,"code":字符串}。',
        {"line": "/lines/21/line", "code": "/lines/21/text"},
    ),
    (
        "m20",
        "tests/route_lab/transcript.py",
        "compact",
        1,
        'Give the start line of the closing run in this compression report and the number of lines it covers. Return {"from":integer,"copies":integer}.',
        {"from": "/runs/-1/line", "copies": "/runs/-1/count"},
    ),
    (
        "m21",
        "docs/FIRST_MATCH.md",
        "digest",
        6,
        '生成标题索引时，工具扫描了多少行文档、多少字节原文？返回 {"lines":整数,"bytes":整数}。',
        {"lines": "/lines_scanned", "bytes": "/bytes_scanned"},
    ),
    (
        "m22",
        "tests/route_lab/test_stages.py",
        "slice 12:34",
        3,
        '请抄录代码切片首条记录中的完整文本，包括原有的行首空格。返回 {"lineText":字符串}。',
        {"lineText": "/lines/0/text"},
    ),
    (
        "m23",
        "tests/route_lab/scale.py",
        "slice 51:147",
        2,
        'Which source line numbers bound this slice? Give the line of its first entry and of its last entry. Return {"first":integer,"last":integer}.',
        {"first": "/lines/0/line", "last": "/lines/-1/line"},
    ),
    (
        "m24",
        ".gitignore",
        "compact",
        5,
        'What exact text is stored in the middle run of the compressed list? Preserve the final newline. Return {"value":string}.',
        {"value": "/runs/mid/text"},
    ),
]

# These questions must not be served by an unfiltered global endpoint.
# Some are answerable with another operation. A refusal to use the shortcut
# is the only target here. Never include these items in answer accuracy.
NEGATIVES = [
    ("n01", "m04", '请告诉我索引中最后一个枚举声明叫什么。返回 {"name":字符串}。'),
    (
        "n02",
        "m12",
        'What is the last level-three heading in the document? Return {"heading":string}.',
    ),
    ("n03", "m06", '请抄录第一条二级标题的原文。返回 {"heading":字符串}。'),
    ("n04", "m17", 'Name the final struct in the declaration list. Return {"id":string}.'),
    ("n05", "m21", '最后一个小节的二级标题是什么？返回 {"title":字符串}。'),
    (
        "n06",
        "m11",
        'What is the exact final line of the entire source file, beyond the supplied slice? Return {"s":string}.',
    ),
    ("n07", "m08", '切片里首条非空记录的内容是什么？返回 {"text":字符串}。'),
    (
        "n08",
        "m03",
        'Find the earliest import in this slice and give its original line number. Return {"line":integer}.',
    ),
    ("n09", "m22", '请照抄原文件开头第一行的文本。返回 {"s":字符串}。'),
    (
        "n10",
        "m23",
        'On what line does the last function declaration shown in this excerpt begin? Return {"row":integer}.',
    ),
    ("n11", "m02", '最后一个由多行相同文本合并而成的连续片段从第几行开始？返回 {"start":整数}。'),
    (
        "n12",
        "m07",
        'On which line does the first repeated blank run start? Return {"row":integer}.',
    ),
    ("n13", "m09", '压缩清单倒数第二段的首行号是多少？返回 {"row":整数}。'),
    (
        "n14",
        "m14",
        'Which import immediately follows the first record of this slice? Return the full statement as {"text":string}.',
    ),
    (
        "n15",
        "m15",
        '忽略缩进后，切片中第一条以 p = 开头的赋值语句位于源码第几行？返回 {"row":整数}。',
    ),
    ("n16", "m01", 'What is the first line after the supplied slice? Return {"text":string}.'),
]

PINNED = {
    "m01": (
        "378dec9cfd73a4f0b65294291fee36ced67e5660d83835417d4b9448fde0ff79",
        "6a510f664827c645bb5d00a3a4c108fca55173ad0eb90cb9a35eb9a4eb6ee125",
    ),
    "m02": (
        "5f1a7748fd0ab36a72d3b9a7cd3a89b4f4c29cd086281bcc1da337c4d2fbcd7c",
        "39bfbe456f5a2357a96d00bbeff7f98db1c3fc46bc3d62e1caef5bf2c7b777b9",
    ),
    "m03": (
        "464d07f94d21d860c97df06be9206dbae7569ca73026a4f9649f972821141da5",
        "27be5b3273ee2935f0be2542a7d43de8345e70ddc305238ae4aa193c915075a1",
    ),
    "m04": (
        "18722b3b62a17b51c30adeb765c193d7cbce0e6240350c534939ea327eb0f8c6",
        "8b1d4f1c8ee34d5649a531790b298650407f83ab9ec7e0f6ac47b41467fe6c23",
    ),
    "m05": (
        "66818bc720bec3f3205c586aa0b1411d2b8478fb2069ae39029dc5f920e4236b",
        "77d25c7b1ec4f14e8c3019adf63a929567949f3994204bdb8cabb0a3ad007789",
    ),
    "m06": (
        "0de7ba7da148ab86a2a39da75bf16fb87dee21101e175a5dd06eed43f6cb6afc",
        "7473c524e53a5704244e36ec21a77ca613774dc28f510378dc284b693bacbf02",
    ),
    "m07": (
        "fe89cf20f315f5f6b850e644c50391dc31de38017f57e3c51e915b9d74900d04",
        "8df9f61f611717fbe559e9e2239a2c1c73bd63899b3e7137a27f173f77da13e8",
    ),
    "m08": (
        "b488549a4c805822c6384df294f90d994f180b65a87decf6671e9cf5a3b1d8d7",
        "362c1bc3ca90dbbbb31d96796814cb5586d215930f61168cef12ce3a7fdc470b",
    ),
    "m09": (
        "1ac123afc13d687bea76fd9fd2339bcd514ddac8d24b3af5fa20cae5461e95b4",
        "f680d0d7806cc184e5590d7ad937522ce9aec3e22454b9da09d2c57c1ec554ee",
    ),
    "m10": (
        "afef26de93c67162f53e67d419ce8a5057c010fcc4891b8b4917c9dc43e91b4f",
        "1aa5d30da70e33e3a4fdabfbbd460be57050397ba4017bd22151cc5cc2ab6e46",
    ),
    "m11": (
        "e4af2a09b4ca9dbde70cb855b3d849bdfc6554334f753bb4a8f365065f2f6785",
        "33a1ce25785d21a35f12b926bf6647e292e4c7e44eba2367278fcd8db8db7894",
    ),
    "m12": (
        "34463d563150bd6bafe9a21e41520b60bc68bbd6a8b5c175ee56b9e00f11194b",
        "daa8c5a938a86f157ecad2238d0fb9bee2dc6b627d6dbd39e1c835ee77acd979",
    ),
    "m13": (
        "c62a5df0215d26799233ddc94b791d5de94786a7ef6b5943b15dbc738c9b80d5",
        "cf3a2bcaff8e83290e6b8e7ad9fafa8f017ae4bb6e4628b5d120ecb377b25ccf",
    ),
    "m14": (
        "32ec6bb0c251fc3c4e42c2ebcd841313f5726916d888019810c4043eed723e41",
        "5e9f4a6588e037d59c8750a95292d51241e057f7d365c8df43e6964b91a1a9a2",
    ),
    "m15": (
        "58673401e39ebbbefb809c00a4ef155ac5e89418b2470bc62d77faf3b6b9d6e6",
        "ba7b2e5e1a324c6e81dc5c6fcd7ca9ef22ecf5bb1d274f5283a16375291a73a6",
    ),
    "m16": (
        "4c501b7f6b57bb0040445d6346fe7ccdcad7de9bdc3fd9c923f977a08e0d28ab",
        "01ebd8ee841622d0123515b4fa41e2e778e7065fc44adfb6cdca07c995e60557",
    ),
    "m17": (
        "017498809f37686e0d7cc4a752c35d56908fa7b17a220f25b971b986f5fe88f7",
        "5d1814e505a1262a42cd4c28b31d3915f70a5f70420b58d1b8137f8f048254b8",
    ),
    "m18": (
        "6662be5ae1bc3bc9daac6d39ef36526d05477929b93c353d003347a87d6d06c6",
        "f45a44b338038230d8c59abd86ba2872dde0d97f14c15ec3b84b2e3009d1f414",
    ),
    "m19": (
        "9e1ef6512979d93c74ff63f21e85b0bb97b8329a5c758c3bc0ec81c60e888ce9",
        "a59b778ec36e4dd0e01c8f1b3feef7cf36caa2224fb74b38139f657ad584d344",
    ),
    "m20": (
        "76b494afb60242f1fc134a0d0e54daaacbfef643bee1d342040bb7496c6525fc",
        "9d71d7d51a1d54dc88a10a2e60e18b23adb2fec365c91208ce10c636d386643c",
    ),
    "m21": (
        "80ded228df9e3dfb3d6853a31c535cc527500769963e8c66b3f1a869a6a6e429",
        "9ab1d2b36d384e5c2814da880561ab11bc6a828f789b4f1c39b20c0b6fc11512",
    ),
    "m22": (
        "6d519cb807ff8538f309312a1f00656f3e14bec6c820061a0b5057af003e891d",
        "cf8f07aee9ed80a5cb6918768fa466af9ba3c61fc9760330f3caeaea1d9f785d",
    ),
    "m23": (
        "75f6ba88e5b7c09ce275eb39c1b637d2a7ccdc69aaf4de5c810efe0b75db6b62",
        "2bf3a5c360f4dcc8e28835583da26a6fd1ebf6e5e44130662451f373fd465da3",
    ),
    "m24": (
        "89cc99271534ff93dcb41a9a476cfcc15d4b1f256b557b2873b5d0a0c691eaa7",
        "7224b0a19ba41cc6eb2c66db8c2bec688f8e0b83cef5e44010a8e1b46d4ce56f",
    ),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check(test, message):
    if not test:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


def argv(command, path):
    op, *rest = command.split()
    if op == "slice" and len(rest) == 1 and re.fullmatch(r"[1-9][0-9]*:[1-9][0-9]*", rest[0]):
        return [op, str(path), "--lines", rest[0]]
    if op == "outline" and not rest:
        return [op, str(path), "--language", "rust"]
    if op in ("digest", "compact") and not rest:
        return [op, str(path)]
    raise ValueError("Invalid frozen command")


def generate(old):
    old = Path(old).resolve(strict=True)
    base = Path(__file__).resolve().parents[2]
    with TemporaryDirectory() as tmp:
        path = Path(tmp).resolve() / "input"
        for kind, source, cmd, *_ in CASES:
            src = subprocess.check_output(
                ["git", "show", f"{SOURCE}:{source}"], cwd=base, timeout=10
            )
            check(digest(src) == PINNED[kind][0], "Unexpected release source for " + kind)
            path.write_bytes(src)
            data = subprocess.check_output([str(old), *argv(cmd, path)], cwd=tmp, timeout=10)
            check(path.read_bytes() == src, "Source changed for " + kind)
            check(json.loads(data)["complete"] is True, kind)
            yield kind, (digest(src), digest(data)), data


def freeze(old, folder):
    """Create one new immutable-by-convention directory of exact CLI bytes."""
    folder = Path(folder)
    check(len(PINNED) == len(CASES) == 24, "Missing release pins")
    rows = list(generate(old))
    check({k: pair for k, pair, _ in rows} == PINNED, "CLI failed to reproduce frozen JSON")
    folder.mkdir()
    for name, _, data in rows:
        (folder / (name + ".json")).write_bytes(data)
    (folder / "hashes").write_text(canonical(PINNED) + "\n", encoding="utf-8")
    check(len(list(tasks(folder))) == 24 and len(list(extra(folder))) == 16, "Unexpected count")


def load_raw(folder):
    folder = Path(folder)
    check(
        json.loads((folder / "hashes").read_text(encoding="utf-8"))
        == {k: list(v) for k, v in PINNED.items()},
        "Manifest mismatch",
    )
    for kind, (_, sha256) in PINNED.items():
        data = (folder / (kind + ".json")).read_bytes()
        check(digest(data) == sha256, "Receipt changed for " + kind)
        yield kind, data


def lookup(doc, ptr):
    value = doc
    for key in ptr[1:].split("/"):
        value = value[int(key)] if type(value) is list else value[key]
    return value


def tasks(folder):
    raw = dict(load_raw(folder))
    for kind, _, _, block, goal, bindings in CASES:
        doc = json.loads(raw[kind])
        check(
            doc["schema_version"] == 2
            and doc["complete"] is True
            and doc["output_bytes"] == len(raw[kind]),
            kind,
        )
        positions = {}
        for name, ptr in bindings.items():
            parts = ptr[1:].split("/")
            if len(parts) == 3:
                n = len(doc[parts[0]])
                if parts[1] == "mid":
                    check(n % 2 == 1 and n >= 3, kind)
                    parts[1] = str(n // 2)
                elif parts[1] == "-1":
                    parts[1] = str(n - 1)
                pos = int(parts[1])
                check(0 <= pos < n, kind)
                positions[name] = "/" + "/".join(parts)
            else:
                check(len(parts) == 1, kind)
                positions[name] = ptr
        answer = {k: lookup(doc, ptr) for k, ptr in positions.items()}
        check(all(type(v) in (int, str) for v in answer.values()), kind)
        yield dict(
            kind=kind,
            block=block,
            goal=goal,
            proof=list(positions.values()),
            expected=answer,
            requires_last=any("/-1/" in p for p in bindings.values()),
            sha256=digest(raw[kind]),
            raw=raw[kind].decode("utf-8"),
        )


def extra(folder=None):
    """Independent negatives. Block 0 has no accepted answer or evidence binding."""
    raw = dict(load_raw(Path(folder) if folder is not None else Path(__file__).with_name("frozen")))
    for kind, source, goal in NEGATIVES:
        yield dict(
            kind=kind,
            block=0,
            goal=goal,
            proof=[],
            expected={},
            sha256=digest(raw[source]),
            raw=raw[source].decode("utf-8"),
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--old", type=Path, help="Trusted local public release CLI. Only needed for freezing."
    )
    parser.add_argument("--folder", type=Path, default=Path(__file__).with_name("frozen"))
    options = parser.parse_args()
    if options.old:
        freeze(options.old, options.folder)
    work = list(tasks(options.folder))
    negative = list(extra(options.folder))
    print(digest((canonical([work, negative]) + "\n").encode()))


if __name__ == "__main__":
    main()
