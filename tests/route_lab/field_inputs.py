"""Deterministic public-CLI field set. Python 3.11+, standard library only.

freeze(old, folder) creates one new directory of unmodified v2 receipts.
tasks(folder) revalidates source and receipt bindings before yielding any item.
The documents and terminal streams are generated fixtures, not operational logs.
No task text, metadata about the requested position or answer key enters the CLI.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from typing import NamedTuple

MANIFEST_SHA256 = "88594b9f393bc52e00cf5e5eb046f0ab4701899646b9f80137bc57e2932b33d3"
ARRAY = {"digest": "headings", "outline": "symbols", "compact": "runs", "slice": "lines"}


class Request(NamedTuple):
    job: str
    length: int
    block: int
    ordinal: int
    question: str
    bind: str


# Position is 1-based and independent of the source/receipt generator. For a
# pair, the left and right output keys refer to the first and last item.
REQUESTS = (
    Request(
        "digest",
        5,
        1,
        0,
        "发布手册的目录要收尾了。末尾那个标题的原文和标题级别分别是什么？",
        "caption:title depth:level",
    ),
    Request(
        "outline",
        5,
        2,
        0,
        "For an API review, give me the identifiers that open and close the declaration list, in that order.",
        "opening:name closing:name",
    ),
    Request(
        "compact",
        6,
        3,
        0,
        "我在核对构建输出开头的重复消息。第一段一共包含几行相同的输出？",
        "copies:count",
    ),
    Request(
        "slice",
        7,
        4,
        5,
        "In the configuration excerpt, copy the fifth entry verbatim and tell me its line number in the source file.",
        "entry:text source_row:line",
    ),
    Request(
        "digest",
        6,
        4,
        4,
        "My link checker points at the fourth heading in the guide. What is its title, without the Markdown markers?",
        "caption:title",
    ),
    Request(
        "outline",
        5,
        6,
        0,
        "登记这份源码索引时，需要填入解析器使用的语言名和回执格式的版本号。请从索引记录里取这两项。",
        "lang:language revision:schema_version",
    ),
    Request(
        "compact",
        6,
        4,
        3,
        "The third run of identical messages needs a spot check. Where does it start in the original output, and how many lines belong to it?",
        "begins:line copies:count",
    ),
    Request(
        "slice", 7, 5, 0, "请把清单切片里正中间那一行逐字摘出来，保留原来的大小写。", "value:text"
    ),
    Request(
        "digest",
        5,
        2,
        0,
        "为了确定文档里标题覆盖的范围，我需要第一个标题和最后一个标题各自的原文件行号。",
        "start:line end:line",
    ),
    Request(
        "outline",
        6,
        4,
        2,
        "准备对照接口索引，请给出按出现顺序排在第二位的声明名称及其类别。类别沿用索引中的写法。",
        "symbol:name category:kind",
    ),
    Request(
        "compact",
        5,
        1,
        0,
        "A watcher kept printing the same status before it stopped. At which original line does the final group begin, and how many lines does that group contain?",
        "row:line total:count",
    ),
    Request(
        "slice",
        6,
        3,
        0,
        "I need to paste the first line of this dependency excerpt into a review. Copy its exact contents.",
        "dependency:text",
    ),
    Request(
        "digest",
        15,
        3,
        0,
        "For the help sidebar, which title comes first in the document outline, and on what source line?",
        "label:title row:line",
    ),
    Request(
        "outline",
        24,
        4,
        17,
        "检查导出的声明顺序时，我想单独核对第十七个声明。它的标识符是什么，源代码里从哪一行开始？",
        "id:name row:line",
    ),
    Request(
        "compact",
        21,
        2,
        0,
        "Compare the bookends of this compressed build stream. Give the number of copies in the first run and the number in the last run.",
        "initial:count final:count",
    ),
    Request(
        "slice",
        23,
        1,
        0,
        "这份路由清单的节选到哪儿结束？请写出节选最后一行在原文件中的行号和那一行的完整内容。",
        "row:line route:text",
    ),
    Request(
        "digest",
        19,
        5,
        0,
        "为目录抽查一个锚点。请找出按文档顺序恰好居中的那个标题，告诉我标题文字和它在文档里的行号。",
        "heading:title row:line",
    ),
    Request(
        "outline",
        33,
        1,
        0,
        "Look at the bottom of the symbol index. Which declaration appears last? Keep its name and its kind exactly as indexed.",
        "id:name category:kind",
    ),
    Request(
        "compact",
        26,
        4,
        11,
        "想回到未压缩的同步记录查一段消息。第 11 段连续相同的输出，起始行号是多少？",
        "original_row:line",
    ),
    Request(
        "slice",
        30,
        6,
        0,
        "For the read budget report, how many source lines and bytes did the slicer scan, including anything it read before the excerpt?",
        "rows:lines_scanned bytes:bytes_scanned",
    ),
    Request(
        "digest",
        14,
        4,
        9,
        "Check the ninth heading in the maintenance notes. What nesting level does it use, and which source line contains it?",
        "depth:level row:line",
    ),
    Request(
        "outline",
        17,
        5,
        0,
        "For a spot audit of the symbol table, report the identifier of the single middle declaration in file order.",
        "identifier:name",
    ),
    Request(
        "compact",
        29,
        6,
        0,
        "这次压缩读过的原始输出共有几行？重复行按它们在原始输出里出现的次数算。",
        "source_rows:lines_scanned",
    ),
    Request(
        "slice",
        27,
        4,
        22,
        "按摘录内的顺序从一开始数，取出第 22 行配置，内容照抄，不要附上行号。",
        "setting:text",
    ),
    Request(
        "digest",
        88,
        6,
        0,
        "我需要核对手册的索引成本。生成目录时，解析器扫描的原文总行数和总字节数各是多少？",
        "rows:lines_scanned bytes:bytes_scanned",
    ),
    Request(
        "outline",
        93,
        3,
        0,
        "Where does the source index start listing declarations? Give the first identifier and its source line.",
        "symbol:name row:line",
    ),
    Request(
        "compact",
        95,
        5,
        0,
        "从归并后的构建输出中抽查正中间的那一段。它在原输出的起始行号是多少，一共连续出现了几次？",
        "start:line copies:count",
    ),
    Request(
        "slice",
        104,
        2,
        0,
        "Use the boundaries of the path excerpt as review anchors. Copy the first and last entries exactly, without line numbers.",
        "top:text bottom:text",
    ),
    Request(
        "digest",
        97,
        4,
        64,
        "校对手册导航时发现一处错位。按目录原有顺序，第六十四个标题的文字是什么？",
        "label:title",
    ),
    Request(
        "outline",
        102,
        2,
        0,
        "我准备比对两次生成的符号索引，先摘出这份索引中首个声明与最末一个声明的名称。",
        "first_id:name last_id:name",
    ),
    Request(
        "compact",
        99,
        3,
        0,
        "A monitoring stream starts with a burst of duplicate messages. How many copies are in that very first block, counting the original?",
        "copies:count",
    ),
    Request(
        "slice",
        109,
        5,
        0,
        "Locate the single entry halfway through the job excerpt. Which source line is it, and what does that line say verbatim?",
        "row:line job:text",
    ),
    Request(
        "digest",
        105,
        1,
        0,
        "I'm repairing the final link in a handbook index. Give the text of the last heading and its line in the Markdown file.",
        "title_text:title source_row:line",
    ),
    Request(
        "outline",
        100,
        6,
        0,
        "请帮我记下本次生成符号索引扫描的源文件字节总量。只取扫描字节数。",
        "scanned:bytes_scanned",
    ),
    Request(
        "compact",
        112,
        4,
        91,
        "I need the 91st run from the compressed transfer report. How many consecutive lines did it replace, including the first copy?",
        "quantity:count",
    ),
    Request(
        "slice",
        126,
        4,
        103,
        "请按片段内的顺序定位第 103 项，给我对应的原文件行号，并将该项的文本原样抄录。",
        "source_row:line entry:text",
    ),
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def compact(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def sha(data):
    return sha256(data).hexdigest()


def job_index(i):
    return sum(q.job == REQUESTS[i].job for q in REQUESTS[:i])


def task_id(i):
    return f"field-{i + 1:02d}"


def question(i):
    q = REQUESTS[i]
    cn = bool(re.search(r"[\u4e00-\u9fff]", q.question))
    typed = []
    for pair in q.bind.split():
        key, field = pair.split(":")
        number = field in (
            "line",
            "level",
            "count",
            "bytes_scanned",
            "lines_scanned",
            "schema_version",
        )
        typ = ("整数" if number else "字符串") if cn else ("integer" if number else "string")
        typed.append(f'"{key}":{typ}')
    suffix = (
        (" 仅返回 JSON ", " 输出格式为 ", " 请用这个 JSON 格式回答 ", " 只输出 ")
        if cn
        else (" Return JSON ", " Reply with ", " Use this JSON shape ", " Output only ")
    )
    return (
        q.question
        + suffix[(i * 7 + i // 4) % 4]
        + "{"
        + ",".join(typed)
        + "}"
        + ("。" if cn else ".")
    )


BOOKS = (
    ("Release checklist", "Signing", "Tagging", "Publishing", "Rollback", "Mirrors"),
    ("Local setup", "Editor", "Compiler", "Debugger", "Formatter", "Test runner"),
    ("On-call notes", "Alerts", "Triage", "Escalation", "Recovery", "Handover"),
    ("Command reference", "Planning", "Validation", "Rendering", "Packaging", "Inspection"),
    ("Client migration", "Transport", "Authentication", "Paging", "Retries", "Timeouts"),
    ("Maintenance windows", "Backups", "Replicas", "Storage", "Queues", "Routing"),
    ("Service deployment", "Ingress", "Metrics", "Schedulers", "Workers", "Gateways"),
    ("Repository guide", "Builds", "Tests", "Fixtures", "Reviews", "Releases"),
    ("Operator handbook", "Logging", "Caching", "Updates", "Exports", "Audits"),
)
SECTIONS = (
    "overview",
    "configuration",
    "local checks",
    "dry run",
    "known limits",
    "status codes",
    "ownership",
    "recovery steps",
    "monitoring",
    "manual override",
    "health checks",
    "retention",
    "common errors",
    "data flow",
    "access rules",
    "change review",
    "troubleshooting",
    "configuration examples",
    "safety checks",
    "verification",
    "cleanup",
    "compatibility",
    "integration tests",
    "references",
)


def markdown(slot, n):
    title, *parts = BOOKS[slot]
    lines = ["<!-- Maintained by the tooling group. -->", ""] if slot % 3 == 2 else []
    headings = []
    for index in range(n):
        if index == 0:
            level, label = 1, title
        else:
            group, part = divmod(index - 1, (n - 2) // len(parts) + 1)
            noun = parts[group]
            if part == 0:
                level, label = 2, noun
            else:
                level = 3 if part % 4 != 2 else 4
                label = f"{noun} {SECTIONS[(part - 1 + slot * 3 + group) % len(SECTIONS)]}"
        headings.append(dict(line=len(lines) + 1, level=level, title=label))
        lines.extend(["#" * level + " " + label, ""])
        if index == 0:
            lines += ["Use this page when preparing a change or reviewing a handover.", ""]
        else:
            lines += [f"Check {label.lower()} against the current project settings.", ""]
        if (index + slot * 3) % 7 == 2:
            lines += [
                "~~~text",
                "# Example from the operator console",
                "status --summary",
                "~~~",
                "",
            ]
        elif (index + slot) % 3 == 1:
            lines += [
                "- Keep a copy of the previous configuration.",
                "- Record the review date.",
                "",
            ]
    return lines, headings


MODULES = (
    ("Gateway", "Request", "Session", "Reply"),
    ("Parser", "Token", "Source", "Cursor"),
    ("Export", "Archive", "Output", "Manifest"),
    ("Storage", "Chunk", "Volume", "Extent"),
    ("Scheduler", "Worker", "Queue", "Lease"),
    ("Wire", "Frame", "Channel", "Packet"),
    ("Layout", "Column", "Row", "Grid"),
    ("Registry", "Package", "Version", "Mirror"),
    ("Trace", "Span", "Event", "Sampler"),
)
ROLE = ("Key", "Path", "Batch", "Slot", "Entry", "Handle", "Cache", "Target")


def rust(slot, n):
    nouns = MODULES[slot]
    lines = [f"//! {nouns[0]} helpers for offline checks.", ""]
    if slot % 2 == 0:
        lines += ["#![allow(dead_code)]", ""]
    symbols = []
    for index in range(n):
        group, order = divmod(index, 6)
        noun = nouns[(group + slot) % len(nouns)]
        role = ROLE[group // len(nouns)]
        name = noun + role
        stem = noun.lower() + "_" + role.lower()
        key = (order + slot * 5) % 6
        limit = 16 * (2 + (slot * 5 + group * 3) % 27)
        kind, ident, signature = (
            ("struct", name, "(pub u64);"),
            ("type", name + "Id", " = u32;"),
            ("const", stem.upper() + "_LIMIT", f": usize = {limit};"),
            ("fn", f"accepts_{stem}", f"(size: usize) -> bool {{ size <= {limit} }}"),
            ("enum", name + "State", " { Pending, Ready, Failed }"),
            ("trait", name + "Source", " { fn next_id(&mut self) -> Option<u32>; }"),
        )[key]
        if (slot + index) % 4 == 1:
            lines.append(f"/// Used by the {noun.lower()} adapter.")
        symbols.append(dict(line=len(lines) + 1, kind=kind, name=ident))
        lines.append(f"pub {kind} {ident}{signature}")
        if (index + 2 * slot) % 3 != 0:
            lines.append("")
    return lines, symbols


STREAMS = (
    "build / {component} / {state}",
    "job {component} state={state}",
    "watch {component} {state}",
    "[build] target={component} status={state}",
    "sync: {component} ({state})",
    "worker | {component} | {state}",
    "compile unit={component} result={state}",
    "probe component={component} health={state}",
    "transfer {component} phase={state}",
)
COMPONENTS = (
    "core",
    "cli",
    "parser",
    "adapter",
    "renderer",
    "worker",
    "plugins",
    "assets",
    "cache",
    "docs",
    "index",
    "gateway",
    "reports",
    "tools",
)
STATES = (
    "queued",
    "ready",
    "cached",
    "running",
    "waiting",
    "pending",
    "busy",
    "done",
    "retry",
    "ok",
    "warm",
    "cold",
    "starting",
    "paused",
    "idle",
    "active",
)


def repeated_output(slot, n):
    lines, runs = [], []
    for index in range(n):
        group, pos = divmod(index, len(COMPONENTS))
        component = COMPONENTS[(pos * 5 + slot) % len(COMPONENTS)]
        state = STATES[(group + 3 * slot + pos * 7) % len(STATES)]
        text = STREAMS[slot].format(component=component, state=state)
        count = 2 + (index * 7 + group * 3 + slot * 5 + 1) % 13
        runs.append(dict(line=len(lines) + 1, count=count, text=text + "\n"))
        lines.extend([text] * count)
    return lines, runs


def excerpt(slot, n):
    begin = (7, 11, 4, 23, 5, 31, 42, 19, 57)[slot]
    extracts = []
    lines = []
    for row in range(1, begin + n + 4):
        group, pos = divmod(row - 1, len(COMPONENTS))
        part = COMPONENTS[(pos + 2 * slot) % len(COMPONENTS)]
        tier = (
            "east",
            "west",
            "edge",
            "north",
            "test",
            "prod",
            "local",
            "stage",
            "demo",
            "alt",
            "tools",
            "unit",
            "ci",
            "batch",
            "experimental",
        )[group]
        rev = (row * 17 + slot * 103) % 997
        text = (
            f"{part}_{tier}_timeout = {rev}",
            f"{tier}/{part}/default.cfg",
            f"{part}-{tier}=={group + 1}.{pos}.{rev % 11}",
            f"/{tier}/{part} -> {part}-{rev:03d}",
            f"{part}_{tier}_max_items = {rev + 10}",
            f"{tier.upper()}_{part.upper()}_POOL_SIZE={2 + rev % 35}",
            f"packages/{part}/targets/{tier}/index.ts",
            f"check-{tier}-{part} --profile=build-{rev:03d}",
            f"resources/{tier}/{part}/part-{rev:03d}.toml",
        )[slot]
        if begin <= row < begin + n:
            extracts.append(dict(line=row, text=text))
        lines.append(text)
    return lines, extracts


def source(i):
    req = REQUESTS[i]
    make = {"digest": markdown, "outline": rust, "compact": repeated_output, "slice": excerpt}
    lines, records = make[req.job](job_index(i), req.length)
    source_bytes = ("\n".join(lines) + "\n").encode()
    extra = []
    scanned = lines
    if req.job == "slice":
        first, last = records[0]["line"], records[-1]["line"]
        extra = ["--lines", f"{first}:{last}"]
        scanned = lines[:last]
    if req.job == "outline":
        extra = ["--language", "rust"]
    root = ARRAY[req.job]
    stats = dict(
        schema_version=2,
        complete=True,
        stop_reason="range_end" if req.job == "slice" else "eof",
        bytes_scanned=len(("\n".join(scanned) + "\n").encode()),
    )
    if req.job == "outline":
        stats.update(language="rust", partial=False, heuristic=True, diagnostics=[])
    else:
        stats["lines_scanned"] = len(scanned)
    if req.job == "slice":
        stats.update(partial=False, error=None)
    if req.job in ("digest", "compact"):
        stats.update(error_line=None)
    if req.job == "digest":
        stats["format"] = "markdown"
    stats[root] = records
    ext = {"digest": "md", "outline": "rs", "compact": "txt", "slice": "txt"}[req.job]
    return source_bytes, [req.job, "source." + ext, *extra], stats


def band(size):
    return 0 if size <= 512 else 1 if size <= 4096 else 2


def parse(raw):
    def unique(pairs):
        v = dict(pairs)
        require(len(v) == len(pairs), "duplicate object key")
        return v

    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def positions(q):
    n = q.length
    require(n >= 3 and (q.ordinal > 0) == (q.block == 4), "invalid position request")
    if q.block == 1:
        return [n - 1]
    if q.block == 2:
        return [0, n - 1]
    if q.block == 3:
        return [0]
    if q.block == 4:
        require(1 < q.ordinal < n and q.ordinal * 2 != n + 1, "ordinal overlaps another class")
        return [q.ordinal - 1]
    if q.block == 5:
        require(n % 2 == 1, "no unique middle")
        return [n // 2]
    require(q.block == 6, "unknown block")
    return [None]


def resolve(doc, pointer):
    here = doc
    for token in pointer[1:].split("/"):
        here = here[int(token)] if type(here) is list else here[token]
    return here


def inspect(i, raw):
    """Check the complete receipt, including every record, against the original fixture."""
    q = REQUESTS[i]
    src, argv, verified = source(i)
    key = ARRAY[q.job]
    name = task_id(i)
    require(band(len(raw)) == i // 12, f"{name} wrong receipt size class")
    doc = parse(raw)
    verified["output_bytes"] = len(raw)
    require(compact(doc) == compact(verified), f"{name} unexpected v2 receipt")
    records = doc[key]
    require(len(records) == q.length, f"{name} record count")
    require(
        all(a["line"] < b["line"] for a, b in zip(records, records[1:])), f"{name} source order"
    )
    if q.job == "compact":
        recovered = "".join(row["text"] * row["count"] for row in records)
        require(recovered.encode() == src, f"{name} reconstruction")
        require(
            all(a["text"] != b["text"] for a, b in zip(records, records[1:])),
            f"{name} adjacent duplicate groups",
        )
    if q.job in ("digest", "outline", "slice"):
        leaf = {"digest": "title", "outline": "name", "slice": "text"}[q.job]
        require(len({entry[leaf] for entry in records}) == len(records), f"{name} ambiguous item")
    selected = positions(q)
    bindings = [p.split(":") for p in q.bind.split()]
    require(
        1 <= len(bindings) <= 2 and (q.block != 2 or len(bindings) == 2),
        f"{name} invalid output shape",
    )
    paths, answer = [], {}
    for j, (label, leaf) in enumerate(bindings):
        index = selected[j] if q.block == 2 else selected[0]
        p = f"/{leaf}" if index is None else f"/{key}/{index}/{leaf}"
        value = resolve(doc, p)
        require(label not in answer and p not in paths, f"{name} duplicate field")
        require(
            type(value) is int
            or (type(value) is str and 0 < len(value) <= 64 and "\n" not in value),
            f"{name} invalid answer type",
        )
        require(
            type(value)
            is (
                int
                if leaf
                in {"line", "level", "count", "schema_version", "bytes_scanned", "lines_scanned"}
                else str
            ),
            f"{name} wrong leaf type",
        )
        paths.append(p)
        answer[label] = value
    goal = question(i)
    require(all(p not in goal for p in paths), f"{name} exposes selector")
    require(
        all(not (isinstance(v, str) and v.lower() in goal.lower()) for v in answer.values()),
        f"{name} exposes answer string",
    )
    require(len(raw) <= 4096 or len(raw) not in answer.values(), f"{name} budget overlap")
    entry = dict(
        kind=name,
        block=q.block,
        goal=goal,
        proof=paths,
        expected=answer,
        requires_last=q.block in (1, 2),
        sha256=sha(raw),
        raw=raw.decode("utf-8"),
    )
    binding = dict(
        source=sha(src),
        output=entry["sha256"],
        command=argv,
        assignment=sha(compact([q.block, goal, paths]).encode()),
    )
    return entry, binding


def verify_batch(payloads):
    require(len(REQUESTS) == len(payloads) == 36, "incorrect batch size")
    pairs = [inspect(i, raw) for i, raw in enumerate(payloads)]
    items = [item for item, _ in pairs]
    require(
        all(len({item[col] for item in items}) == 36 for col in ("goal", "sha256", "kind")),
        "duplicate task or receipt",
    )
    require(len({binding["source"] for _, binding in pairs}) == 36, "duplicate source input")
    require(
        Counter(q.block for q in REQUESTS) == {1: 5, 2: 5, 3: 5, 4: 11, 5: 5, 6: 5},
        "incorrect task balance",
    )
    for b in range(3):
        group = [i for i, payload in enumerate(payloads) if band(len(payload)) == b]
        require(
            len(group) == 12 and {REQUESTS[i].block for i in group} == set(range(1, 7)),
            "missing class in size band",
        )
        require(
            Counter(REQUESTS[i].job for i in group) == {job: 3 for job in ARRAY},
            "unbalanced commands in size band",
        )
        require(
            sum(bool(re.search(r"[\u4e00-\u9fff]", REQUESTS[i].question)) for i in group) == 6,
            "unbalanced languages in size band",
        )
    return items, {item["kind"]: binding for item, binding in pairs}


def freeze(old, folder):
    """Run only the four fixed read-only CLI commands on locally generated inputs."""
    binary = Path(old).resolve(strict=True)
    target = Path(folder)
    binary_digest = sha(binary.read_bytes())
    if target.exists() or target.is_symlink():
        raise FileExistsError(str(target))
    payloads = []
    with TemporaryDirectory(prefix="praxis-field-sources-") as tmp:
        root = Path(tmp)
        for i in range(len(REQUESTS)):
            content, argv, _ = source(i)
            path = root / argv[1]
            path.write_bytes(content)
            proc = subprocess.run(
                [str(binary), *argv],
                cwd=root,
                capture_output=True,
                timeout=10,
                check=False,
                stdin=subprocess.DEVNULL,
            )
            require(proc.returncode == 0, f"{task_id(i)} CLI error {proc.returncode}")
            require(path.read_bytes() == content, "source changed during receipt generation")
            payloads.append(proc.stdout)
    _, manifest = verify_batch(payloads)
    require(sha(binary.read_bytes()) == binary_digest, "binary changed during generation")
    require(
        sha((compact(manifest) + "\n").encode()) == MANIFEST_SHA256, "unexpected generated receipts"
    )
    target.mkdir(parents=True)
    for i, data in enumerate(payloads):
        (target / (task_id(i) + ".json")).write_bytes(data)
    (target / "hashes").write_bytes((compact(manifest) + "\n").encode())
    require(len(list(tasks(target))) == 36, "incomplete receipt readback")


def tasks(folder):
    """Authenticate the stored hashes and re-derive answers from verified CLI leaf values."""
    target = Path(folder)
    payloads = [(target / (task_id(i) + ".json")).read_bytes() for i in range(len(REQUESTS))]
    items, manifest = verify_batch(payloads)
    require(
        (target / "hashes").read_bytes() == (compact(manifest) + "\n").encode(),
        "frozen manifest mismatch",
    )
    require(sha((target / "hashes").read_bytes()) == MANIFEST_SHA256, "unexpected question set")
    yield from items


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    freeze(args.binary, args.folder)
    print("Verified 36 field questions and generated receipts.")
