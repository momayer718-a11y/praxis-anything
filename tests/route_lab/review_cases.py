"""Blind review cases from adjacent public commits. Only goal and the two source
versions belong in a model request. Expected objects and proof stay with the grader.
"""

from snapshot_bank import check_label, git_read
from source_view import physical_lines

_TIP = "5f2b39c78252e923045be85df525eda9899d862e"
_PAIRS = {
    "api": (
        "462cc70153482dd7ee61dd8d10b2525166189c6a",
        "9435f7f829a995e09938c206b34640d4d2cacf4e",
    ),
    "meter": (
        "a102b9bbbdc461db6d6d6a50ed3846caffdd91b2",
        "a8baa96a19b7bb58329f931492867830a43778f5",
    ),
    "policy": (
        "a17d0bd82ba23fd0bca0b34f3a6e3e18ed781a4f",
        "be8089d5a80566aa3f4783b5f80570952415ddc8",
    ),
    "notice": (
        "96b25f807740b6b2558c5dcfc974c99510922f2e",
        "13f521f136f5196c5567cf7639563c735b9eab04",
    ),
    "status": (
        "b8476f520aae244be33e10272ac09dc872799e7a",
        "230865e81a9967d2f1869778066809f5b911e929",
    ),
    "ordinal": (
        "23aa2db405bfef219642f71847d7f18c6dbc4ed5",
        "55de7de6f27b9e12929fd01ad36de7cec2ef91fc",
    ),
}


def tasks(repo, *, fresh=False):
    """Return fresh cases. Resolve evidence from pinned Git objects, never the worktree."""

    lineage = physical_lines(git_read(repo, "rev-list", "--first-parent", _TIP).decode("ascii"))
    adjacent = set(zip(lineage[1:], lineage))
    out = []

    pairs = _PAIRS

    def add(kind, pair, path, goal, expected, old_lines, new_lines):
        check_label(path)
        before, after = pairs[pair]
        if (before, after) not in adjacent:
            raise ValueError(f"Unverified first-parent edge for {path}")
        proof = []
        versions = []
        for side, rev, indices in (("before", before, old_lines), ("after", after, new_lines)):
            entry = git_read(repo, "ls-tree", "-z", rev, "--", path)
            meta, name = entry.rstrip(b"\0").split(b"\t", 1)
            mode, obj_type, oid = meta.split()
            if name.decode() != path or mode not in (b"100644", b"100755") or obj_type != b"blob":
                raise ValueError(f"Expected ordinary file at {rev}:{path}")
            data = git_read(repo, "cat-file", "blob", oid.decode("ascii"))
            if b"\0" in data:
                raise ValueError(f"Unexpected binary file at {rev}:{path}")
            versions.append(data)
            lines = physical_lines(data.decode("utf-8"))
            for i in indices:
                if i < 1 or i > len(lines) or not lines[i - 1].strip():
                    raise ValueError(f"Invalid citation at {rev}:{path}:{i}")
                proof.append({"side": side, "line": i, "quote": lines[i - 1]})
        if versions[0] == versions[1] or not 1024 <= sum(map(len, versions)) <= 39000:
            raise ValueError(f"Unexpected file pair for {path}")
        out.append(
            {
                "kind": kind,
                "goal": goal,
                "path": path,
                "before": before,
                "after": after,
                "expected": expected,
                "proof": proof,
            }
        )

    if fresh:
        import reviewmore_cases

        pairs = reviewmore_cases.PAIRS
        reviewmore_cases.append(add)
        return out

    add(
        "review_modules",
        "api",
        "src/lib.rs",
        "审查这次改动对跨平台导出的影响。只返回严格 JSON 对象，恰含三个键。"
        "added 为按新版声明顺序排列的新增公开模块名字符串数组，"
        "gates 为与 added 一一对应的字符串数组，填写各模块直接受控的 cfg 括号内原文，"
        "无条件时填空字符串。non_unix_delta 为整数，表示 cfg(unix) 为假时公开模块总数的净增量。",
        {"added": ["first_match", "route"], "gates": ["unix", "unix"], "non_unix_delta": 0},
        (19, 20, 27, 28, 29),
        (19, 20, 21, 22, 29, 30, 31, 32, 33),
    )
    add(
        "review_budget",
        "meter",
        "tests/route_lab/fair_host.py",
        "Review Comparison.start with has_evidence=False, two entries already in meter.calls, "
        "an empty messages list and a valid path whose stat reports 5000 bytes. "
        "Return only a strict JSON object with exactly these keys. remaining is the integer "
        "reported by the meter on entry. stat_calls is an array of two integers counting calls "
        "to path.stat() in start, before then after. requests_tool is an array of two booleans "
        "in that same order indicating whether the appended message asks for a tool request.",
        {"remaining": 0, "stat_calls": [1, 0], "requests_tool": [True, False]},
        (24, 62, 63, 64, 65, 69),
        (24, 62, 63, 64, 65, 69, 72, 73),
    )
    add(
        "review_binding",
        "api",
        "docs/BATCH_INPUTS.md",
        "团队要用新版文档新增的方式，从完整 JSON 输出中取字符串传给下游。"
        "只返回严格 JSON 对象，恰含四键。binding_key 是绑定中新增的选取字段名字符串，"
        "pointer_bytes 是该字段允许的最大指针字节数整数，nul_mode 是选中字符串内嵌 NUL 时"
        "要求的 mode 字符串，cli_omit 是布尔值，表示新版文档是否允许 CLI batch --stdin "
        "使用示例中用于省略生产者标准输出的选项。",
        {
            "binding_key": "json_string",
            "pointer_bytes": 4096,
            "nul_mode": "file",
            "cli_omit": False,
        },
        (41, 47, 63),
        (67, 75, 79, 83, 84, 85, 88),
    )
    add(
        "review_status",
        "status",
        "scripts/route_candidates.py",
        "Audit fetch after the subprocess returns. Assume all earlier checks passed. For each "
        "pair (exit code, stdout JSON) determine whether fetch returns the decoded object "
        "alongside the request instead of raising. The four pairs in order are "
        '(1, {"complete":false,"reason":"scan_limit"}), (3, {"terminal":true,"error":"invalid_json"}), '
        '(3, {"complete":0,"reason":"output_limit"}), (3, {"complete":false,"reason":"output_limit"}). '
        "Use Python equality and identity semantics. Return only a strict JSON object with exactly "
        "two keys, before and after, each an array of four booleans in that order.",
        {"before": [True, True, True, True], "after": [False, False, False, True]},
        (147, 149, 150, 151, 152, 153, 154, 155),
        (154, 156, 157, 158, 159, 160, 161, 162, 163, 164, 165),
    )
    add(
        "review_policy",
        "policy",
        "scripts/route_window.py",
        "审查 prefetch 的计划选择。假设任务非空且两个版本都支持其范围，"
        "position.specific(task) 返回整数 7，路径、文件及授权检查均通过。"
        "只返回严格 JSON 对象，恰含三个键。before 和 after 分别是旧版和新版不传 policy 时，"
        "对 512 字节文件生成的 plan 的 op 字符串。by_size 是新版显式传 policy='size' 时，"
        "分别对 512 字节、513 字节文件生成的两个 op 字符串组成的有序数组。只看计划，忽略后续读取。",
        {"before": "pick", "after": "pick", "by_size": ["read", "window"]},
        (52, 53, 54, 55, 56, 96),
        (70, 71, 72, 73, 74, 83, 119),
    )
    add(
        "review_visibility",
        "api",
        "src/jsonl.rs",
        "Check what a caller can rely on when reusing valid_pointer after this change. "
        "Return only a strict JSON object with exactly four keys. old_visibility and "
        "new_visibility are strings containing the exact Rust visibility modifier before fn "
        "in each version, or an empty string if absent. For a slash followed by 5000 ASCII "
        "letters a, helper_accepts and options_accept are booleans for the new version. "
        "The former tests valid_pointer directly. The latter tests Options::validate with "
        "that select pointer and every other option at its default.",
        {
            "old_visibility": "",
            "new_visibility": "pub(crate)",
            "helper_accepts": True,
            "options_accept": False,
        },
        (49, 50, 55, 59, 70),
        (49, 50, 51, 53, 54, 55, 56, 59, 70, 71),
    )
    add(
        "review_scope",
        "policy",
        "scripts/route_host.py",
        "评审旧调用方升级后的兼容性。分别独立执行 Host(allow_inline=1) 和 "
        'Host.present({"complete": True, "route": "receipt_items", "fields": {}})。'
        "只返回严格 JSON 对象，恰含三个键。constructor 和 presentation 都是两个字符串的数组，"
        "分别对应上述第一和第二次调用，各数组按旧版、新版排列。抛异常写异常类名，正常返回写空字符串。"
        'early_null 为布尔值，表示新版第二次调用的字典再加上 "reason": "needs_query" 后是否返回 None。',
        {"constructor": ["", "TypeError"], "presentation": ["", "ValueError"], "early_null": True},
        (19, 20, 21, 29, 66, 68, 70, 78, 86, 88, 89, 90),
        (23, 31, 32, 33, 34, 73, 74, 75, 77, 78, 80),
    )
    add(
        "review_notice",
        "notice",
        "scripts/route_recovery.py",
        'Trace notice with receipt={"complete":False,"reason":"needs_query"}, suffix=".JSON", '
        'remaining=1 and allowed={"read","json"}. For sizes 4096 and 4097 bytes, in that order, '
        "which operation does the message specifically recommend? Record its operation name, "
        "an empty string for a generic message, or JSON null for no message. Return only a strict "
        "JSON object with exactly three keys, each a two-element array of strings or nulls. "
        "before and after omit the specific argument in the corresponding version. "
        "explicit uses the new version with specific=True.",
        {"before": ["read", "json"], "after": ["", ""], "explicit": ["read", "json"]},
        (9, 27, 29, 31, 34, 35, 36, 37, 38, 39),
        (9, 27, 29, 31, 33, 34, 35, 36, 37, 38, 39),
    )
    add(
        "review_ordinal",
        "ordinal",
        "scripts/route_position.py",
        "检查新增的中文起数子句处理是否接入本文件的 prefetch。只返回严格 JSON 对象，恰含四键。"
        "helper 为新增解析函数名字符串，direct_calls 为按旧版、新版排列的两个字符串，"
        "各填 prefetch 内直接计算 receipt.fetch 第二个实参的函数名，数组形式。"
        "target_max 是新增目标正则允许的最大十进制序号整数。"
        "first_result 是新增函数通过前置检查且末尾两个局部变量 number 为 1、take 为 'first' 时"
        "实际返回的 JSON 值，保留原类型。",
        {
            "helper": "counted_ordinal",
            "direct_calls": ["specific", "specific"],
            "target_max": 9999,
            "first_result": 1,
        },
        (166, 179, 181),
        (186, 187, 188, 197, 200, 210, 211, 212, 213, 217, 219),
    )
    return out
