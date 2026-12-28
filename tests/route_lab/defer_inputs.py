"""Deterministic, synthetic single-document requests for a deferred first lookup.

The data are fictional and fully disclosable. Every requested value is a named
leaf of the supplied JSON. The questions identify each input key and, when
needed, a position in document order. Only output names and types are added
to the question. The answer and proof never enter the prefetch operation.

Import tasks() without a checkout. To verify the frozen input and lookup
contracts, run this file with Python 3.11+ and --binary /path/to/praxis-next
from a repository checkout. Verification performs no inference.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def field(path):
    """Select by dotted source keys or one-based list positions."""
    return tuple(int(k) - 1 if k.isdecimal() else k for k in path.split("."))


def cases():
    # A label maps to a real source key chain, with one-based positions.
    yield 5, "distribution", {
        "package": "grid-preview", "channel": "candidate", "format": "zip",
        "variants": ["desktop", "headless"], "signed": True,
    }, "Which release channel does this package use? Copy the top-level |channel| value.", {
        "track": "channel"}
    yield 5, "snapshot", {
        "volume": "工作区镜像", "copies": 3, "retention_days": 21,
        "encrypted": True, "schedule": {"interval": "daily", "verify": False},
    }, "备份策略里，顶层的 |retention_days| 是几天？|encrypted| 开关是否开启？", {
        "days": "retention_days", "secure": "encrypted"}
    yield 5, "thumbnail", {
        "original": {"width_px": 3840, "height_px": 2160},
        "preview": {"width_px": 432, "height_px": 243, "codec": "webp"},
    }, "我在调试缩略图，想确认 |preview| 对象里的 |width_px| 设为多少。", {
        "width": "preview.width_px"}
    yield 5, "pool", {
        "pool": "unit-tests", "minimum": 2, "limits": {"workers": 7, "timeout_s": 135},
        "current": {"workers": 4, "waiting": 9},
    }, "From |limits|, get both the |workers| ceiling and the |timeout_s| setting.", {
        "max_workers": "limits.workers", "seconds": "limits.timeout_s"}
    yield 5, "sidebar", {
        "panels": [{"id": k, "label": v} for k, v in (
            ("pkg", "Packages"), ("dep", "Libraries"), ("ref", "Cross references"),
            ("img", "Resources"), ("src", "Source files"))],
    }, "What is the |label| of the third entry in |panels|, in the order shown?", {
        "caption": "panels.3.label"}
    yield 5, "validation", {
        "rules": [{"name": "空白字符", "enabled": True}, {"name": "相对路径", "enabled": False},
                  {"name": "尾随逗号", "enabled": True}],
    }, "按 |rules| 列表的原顺序，第二条规则的 |name| 和 |enabled| 分别是什么？", {
        "title": "rules.2.name", "active": "rules.2.enabled"}
    yield 5, "translations", {
        "base_locale": "zh-CN",
        "messages": {f"notice_{i:02d}": text for i, text in enumerate((
            "正在打开", "更新完成", "格式不符", "文件只读", "暂时离线", "目录为空", "等待确认",
            "稍后重试", "保存副本", "导入成功", "缓存已更新", "路径已变更", "已取消", "应用设置",
            "准备就绪", "恢复默认值"), 1)},
    }, "帮我核对本地化文案。messages 对象里名为 notice_08 的那句提示原文是什么？", {
        "message": "messages.notice_08"}
    yield 5, "shortcuts", {
        "profile": "editor", "bindings": [
            {"action": act, "key": key, "active": on} for act, key, on in (
                ("save", "ctrl+s", True), ("close", "ctrl+w", True), ("rename", "f2", True),
                ("expand", "ctrl+right", False), ("find", "ctrl+f", True), ("help", "f1", False),
                ("paste", "ctrl+v", True), ("undo", "ctrl+z", True), ("redo", "ctrl+y", True))]
    }, "For the fourth entry of the bindings array, what key is assigned and what is the value of the active flag?", {
        "shortcut": "bindings.4.key", "enabled": "bindings.4.active"}

    yield 6, "replica", {
        "cluster": "aurora", "primary_region": "west-amber", "read_only": False,
        "replicas": [{"node": f"cache-{i:02d}", "lag_ms": i * 7 % 29, "healthy": i != 9}
                     for i in range(1, 14)],
    }, "配置单中主集群的区域填什么？只取顶层 |primary_region| 的原始值。", {
        "region": "primary_region"}
    yield 6, "package-set", {
        "bundle_id": "assets-29", "compressed": False,
        "entries": [{"path": f"images/color-{i:02d}.png", "size_bytes": 1203 + i * 193}
                    for i in range(1, 25)],
    }, "Record the two root values |bundle_id| and |compressed| for the deployment ticket.", {
        "reference": "bundle_id", "packed": "compressed"}
    yield 6, "handoff", {
        "handoff": {"assigned_team": "interface-tools", "priority": "medium"},
        "changes": [{"area": a, "assigned_team": "triage", "revision": j + 9}
                    for j, a in enumerate(("settings", "menus", "layout", "cache", "mobile",
                                            "desktop", "export", "themes", "locale", "help"))],
    }, "Who owns the handoff? Look inside |handoff| for |assigned_team|.", {
        "owner": "handoff.assigned_team"}
    yield 6, "migration", {
        "default_policy": {"batch_size": 250, "pause_ms": 75},
        "partitions": [{"tag": f"batch-{n}", "batch_size": 25 * n, "finished": n <= 17}
                       for n in range(1, 22)],
    }, "要核对默认迁移策略。|default_policy| 下面的 |batch_size| 和 |pause_ms| 各设为多少？", {
        "batch": "default_policy.batch_size", "delay": "default_policy.pause_ms"}
    yield 6, "renderer", {
        "frames": [{"frame": i + 100, "tile_count": i * 3 % 17 + 2,
                    "quality": ("draft", "high", "standard")[i % 3]} for i in range(1, 36)],
    }, "请按文件里的顺序，查一下 |frames| 第十六项的 |tile_count|。", {
        "tiles": "frames.16.tile_count"}
    yield 6, "export", {
        "exports": [{"path": f"dist/topic-{n:03d}.html", "duration_ms": 38 + n * 11 % 85,
                     "warnings": n % 5} for n in range(1, 38)],
    }, "Find the 23rd entry in |exports|. Copy |path| exactly and report |warnings| for that entry.", {
        "file": "exports.23.path", "issues": "exports.23.warnings"}
    yield 6, "routing-table", {
        "destinations": {f"queue_{n:02d}": {"enabled": n % 4 != 1, "weight": n * 19 % 97 + 1}
                         for n in range(1, 34)},
    }, "In the destinations map, check the object named queue_17. Is its enabled flag set?", {
        "on": "destinations.queue_17.enabled"}
    yield 6, "translations-cache", {
        "source": {"revision": "catalog-82", "locale": "zh"},
        "catalog": {f"page_{n:02d}": {"title": f"工具手册第{n}节", "revised": n % 3 == 1}
                    for n in range(1, 42)},
    }, "请从 source 对象中取 revision，再到 catalog 的 page_12 对象中取 title 原文。", {
        "rev": "source.revision", "heading": "catalog.page_12.title"}

    yield 7, "baseline", {
        "baseline_id": "nightly-birch-72", "project": "link-index",
        "comparisons": [{"unit": f"index/{i:03d}", "missing": i % 7, "added": i * 11 % 19,
                         "changed": i * 17 % 23} for i in range(1, 85)],
    }, "Which baseline was used for this comparison? Read |baseline_id| at the document root.", {
        "version": "baseline_id"}
    yield 7, "delivery", {
        "run_code": "dispatch-P83", "verified": True,
        "artifacts": [{"file": f"toolbox/locale-{i}.pack", "part": i,
                       "bytes": 3000 + 1031 * i, "archived": i % 8 != 0} for i in range(1, 124)],
    }, "请用交付清单顶层的 |run_code| 和 |verified| 填写批次编号与验证状态。", {
        "batch": "run_code", "ok": "verified"}
    yield 7, "search-index", {
        "settings": {"tokenizer": "unicode-simple", "case_sensitive": False, "shards": 12},
        "terms": [{"term": f"component_{n:04d}", "documents": n * 37 % 89 + 1,
                   "shard": n % 12} for n in range(1, 205)],
    }, "我需要核对搜索的大小写规则。|settings| 对象的 |case_sensitive| 是开启还是关闭？", {
        "enabled": "settings.case_sensitive"}
    yield 7, "snapshot-store", {
        "storage": {"retention": {"max_versions": 14, "mode": "rolling"}, "codec": "zstd"},
        "snapshots": [{"collection": f"table-{i:03d}", "versions": 1 + i % 13,
                       "bytes": 72800 + 91 * i} for i in range(1, 120)],
    }, "In |storage|, open |retention| and retrieve |max_versions| and the exact |mode| string.", {
        "limit": "storage.retention.max_versions", "policy": "storage.retention.mode"}
    yield 7, "dependencies", {
        "packages": [{"name": f"component-{i:03d}", "version": f"{1+i%3}.{i%7}.{(i*5)%17}",
                      "direct": i % 11 == 0, "license_group": i % 6}
                     for i in range(1, 127)],
    }, "For the 87th element of the |packages| array, copy the literal |version| string.", {
        "release": "packages.87.version"}
    yield 7, "pipeline", {
        "steps": [{"stage": ("compile", "check", "bundle", "publish")[n % 4],
                   "metrics": {"elapsed_ms": 22 + n * 607 % 1803, "retries": n % 5}}
                  for n in range(1, 99)],
    }, "按 |steps| 数组的顺序取第 62 项。它的 |metrics| 对象里，|elapsed_ms| 和 |retries| 分别是多少？", {
        "ms": "steps.62.metrics.elapsed_ms", "retry_total": "steps.62.metrics.retries"}
    yield 7, "inventory", {
        "warehouses": {f"bin_{i:03d}": {"location": f"区段-{(i+2)%37:02d}",
                                         "stock": 100 + 71 * i % 819, "reserved": i % 22}
                       for i in range(1, 153)},
    }, "仓库记录按键名存放。请从 warehouses 对象里的 bin_046 中读出 stock 的原始整数。", {
        "units": "warehouses.bin_046.stock"}
    yield 7, "lint", {
        "policy": {"name": "docs-lint", "revision": 28},
        "files": {f"doc_{i:03d}": {"result": "warn" if i % 3 else "clean",
                                     "reviewed": i % 2 == 0, "lines": 10 + i * 7}
                  for i in range(1, 193)},
    }, "Get revision from the policy object. In the files map, read result from the object keyed doc_103.", {
        "policy_id": "policy.revision", "outcome": "files.doc_103.result"}



def require(ok, context):
    if not ok:
        raise ValueError(context)


def items():
    for block, label, obj, question, bindings in cases():
        raw = encoded(obj)
        expected, proof = {}, []
        for key, path in bindings.items():
            value = obj
            parts = field(path)
            for part in parts:
                if type(part) is str:
                    require(part in question and re.fullmatch(r"[a-z_][a-z_0-9]*", part), label)
                else:
                    require(type(value) is list and 0 <= part < len(value), label)
                value = value[part]
            require(type(value) in (int, str, bool), label)
            expected[key] = value
            proof.append("/" + "/".join(str(x) for x in parts))
        chinese = bool(re.search(r"[\u4e00-\u9fff]", question))
        types = ({str: "字符串", int: "整数", bool: "布尔"} if chinese
                 else {str: "string", int: "integer", bool: "boolean"})
        fmt = ",".join(f'"{k}":{types[type(v)]}' for k, v in expected.items())
        ask = question.replace("|", chr(96))
        goal = ask + (" 仅返回 JSON " if chinese else " Return only JSON ") + "{" + fmt + "}"
        yield dict(kind="defer-" + label, block=block, raw=raw, ext="json",
                   sha256=sha256(raw.encode()).hexdigest(), goal=goal, expected=expected, proof=proof)


def tasks():
    batch = list(items())
    require(len(batch) == 24, "task count")
    for col in ("kind", "sha256", "goal"):
        require(len({t[col] for t in batch}) == 24, "duplicate " + col)
    counts = Counter()
    for item in batch:
        size = len(item["raw"].encode())
        block = 5 + int(size > 512) + int(size > 4096)
        require(block == item["block"], item["kind"])
        zh = bool(re.search(r"[\u4e00-\u9fff]", item["goal"]))
        counts[block, zh, len(item["expected"])] += 1
        require(len(set(item["proof"])) == len(item["expected"]), "proof shape")
        require(size <= 4096 or size not in item["expected"].values(), "size overlap")
    require(counts == {(b, z, n): 2 for b in (5, 6, 7) for z in (True, False) for n in (1, 2)},
            "stratum balance")
    yield from batch


def verify(binary, checkout):
    """Check the exact initial host and one independent typed retrieval per task."""
    sys.path.insert(0, str(checkout.resolve() / "tests" / "route_lab"))
    from sample_study import engine
    from route_focus import prefetch
    from engineering import reference_query
    from overview_study import score

    class Meter:
        def __init__(self):
            self.host = engine("auto")
            self.calls = []

        def invoke(self, binary, path, mode, value, **opts):
            self.calls.append((mode, value))
            return self.host.invoke(binary, path, mode, value, **opts)

    totals = Counter()
    binary = binary.resolve(strict=True)
    with TemporaryDirectory(prefix="defer-check-") as tmp:
        path = Path(tmp).resolve() / "input.json"
        for item in tasks():
            label, question = item["kind"], item["goal"]
            path.write_bytes(item["raw"].encode())
            meter = Meter()
            first, trace = prefetch(meter, binary, path, question)
            require(meter.calls == [("--hint", question)] and trace is None, (label, "first call"))
            require(first == {"complete": False, "reason": "needs_query"}
                    and meter.host.present(first) is None, (label, "initial evidence"))
            q = reference_query(item["proof"])
            require(q == {"op": "json", "fields": item["proof"]}, "typed fields only")
            req = encoded(q)
            ev = meter.invoke(binary, path, "--query", req)
            require(ev.get("complete") is True and ev.get("route") == "project", (label, "query"))
            require(len(meter.calls) == 2 and set(ev["fields"]) == set(item["proof"]), label)
            derived = {key: ev["fields"][p] for key, p in zip(item["expected"], item["proof"], strict=True)}
            require(encoded(derived) == encoded(item["expected"]), (label, "typed values"))
            row = dict(answer=derived, turns=[dict(unwrapped=False)],
                       actions=[dict(mode="--hint", query=None, result=first)])
            require(not score(row, item)["passed"], (label, "unproved answer"))
            row["actions"].append(dict(mode="--query", query=req, result=ev))
            require(score(row, item)["strict_passed"], (label, "proved answer"))
            require(sha256(path.read_bytes()).hexdigest() == item["sha256"], label)
            totals[item["block"]] += 1
    return dict(blocks=dict(totals), verified=sum(totals.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--checkout", type=Path, default=Path.cwd())
    args = parser.parse_args()
    print(encoded(verify(args.binary, args.checkout)))
