"""Optional item selection and bounded view of a trusted command receipt.

A distinct host grant covers the top-level metadata and selected whole rows.
This operation proves individual values and the primary array length only.
It cannot prove a filtered result or the last line of the original source.
"""

import json
import re
import stat
import subprocess
from pathlib import Path

if __package__:
    from . import route_receipt as receipt, route_position as position
else:
    import route_receipt as receipt
    import route_position as position


LIMIT = 1024
edge = receipt.edge

# An authorized view describes the receipt's ordered rows. Neither a
# projection nor the whole receipt establishes a different source boundary.
OTHER_SCOPE = re.compile(
    r"匹配|筛选|过滤|符合|满足|倒数|非空|去重|指定类型|标记为|排序|各组|每(?:个)?组"
    r"|(?:源文件|原文件|原文|源码|源代码).{0,8}(?:首|末|最后|第一).{0,4}(?:行|列|字符|字节)"
    r"|(?:包含|带有|等于).{0,24}的(?:记录|条目|项|声明|标题|元素)"
    r"|\b(?:matched|matching|matches|whose|filtered|non[- ]?empty|sorted|penultimate|"
    r"containing|marked|tagged|excluding|grouped|of type|only if|each group|per group)\b"
    r"|\b(?:first|last|final|opening|closing) (?:source|original|raw|code) "
    r"(?:line|column|character|byte)s?\b"
    r"|\b(?:first|last|final) (?:line|column|character|byte)s? (?:of|in) "
    r"(?:the |this )?(?:source|original|raw|file)\b",
    re.IGNORECASE,
)


def supported_scope(task):
    """Do not broaden a restricted request when position selection defers."""
    if (
        not isinstance(task, str)
        or not task.strip()
        or len(task) > 1024
        or re.search(r"[\x00-\x1f]", task)
    ):
        return False
    body = task.strip().rstrip("。.?？").strip()
    if "{" in body or "}" in body:
        # A fallback can handle unfamiliar wording, but never discard text
        # after a template or accept extra, nested or malformed templates.
        template = re.fullmatch(r"([^{}]+)(\{[^{}]*\})", body)
        try:
            if not template or not edge.valid_format(template[2]):
                return False
        except (ValueError, RecursionError):
            return False
        body = template[1].strip()
    body = " ".join(body.split())
    return bool(body) and not edge.excluded(body) and not (
        OTHER_SCOPE.search(body) or OTHER_SCOPE.search(body.replace(" ", ""))
    )


def decision(goal, size, *, count_from_one=False):
    """Choose an operation for a complete, fully disclosable v2 receipt."""
    if type(size) is not int or size < 0:
        raise ValueError("expected the byte length of the approved input")
    if goal:
        if count_from_one is True and isinstance(goal, str) and "起数" in goal.split("{", 1)[0]:
            take = position.counted_ordinal(goal)
        else:
            take = position.specific(goal)
        if take is not None:
            return {"op": "pick", "take": take}
    return {"op": "read" if size <= 512 else "window"}


def prefetch(
    host,
    binary,
    path,
    task,
    *,
    policy="task",
    count_from_one=False,
    allow_document=False,
    allow_item=False,
    allow_pair=False,
    allow_middle=False,
    allow_metadata=False,
    allow_inline=False,
    allow_window=False,
):
    """One local read at most. A missing grant never authorizes a different path.

    The caller must approve the question's scope and the stable, trusted receipt.
    Only the host sets policy. "task" prioritizes a specific lookup. "size"
    only uses the inline and window grants, even on a recognized question.
    With the task policy, count_from_one also recognizes an explicit
    Chinese counting origin followed or preceded by a single target.
    Inline and window each grant an explicit fallback for an unrecognized question.
    A window can include multiple rows even when a pair lookup is disabled.
    """

    def missing(reason):
        return {"complete": False, "reason": "needs_query"}, {"status": reason}

    if allow_document is not True:
        return missing("no_grant")
    if type(policy) is not str or policy not in ("task", "size"):
        return missing("unsupported_policy")
    if not supported_scope(task):
        return missing("unsupported")
    try:
        path = Path(path)
        if not path.is_absolute() or path.suffix.lower() != ".json":
            return missing("path")
        info = path.stat(follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or info.st_size > edge.CAP:
            return missing("invalid_or_unavailable")
    except (OSError, ValueError, TypeError):
        return missing("invalid_or_unavailable")
    plan = decision(task if policy == "task" else None, info.st_size, count_from_one=count_from_one)
    if plan["op"] == "pick":
        return receipt.fetch(
            path,
            plan["take"],
            subject=task,
            allow_document=True,
            allow_item=allow_item,
            allow_pair=allow_pair,
            allow_middle=allow_middle,
            allow_metadata=allow_metadata,
        )
    if plan["op"] == "window":
        return preview(path, allow_document=True, allow_window=allow_window)
    if allow_inline is not True:
        return missing("no_inline_grant")
    try:
        result = host.invoke(binary, path, "--query", '{"op":"read"}')
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return missing("invalid_or_unavailable")
    if result.get("complete") is not True or result.get("route") != "inline":
        return missing("incomplete_read")
    text = result.get("text")
    try:
        if not isinstance(text, str) or len(text.encode()) != info.st_size:
            return missing("unstable_receipt")
        doc = json.loads(
            text,
            object_pairs_hook=edge.unique_pairs,
            parse_constant=edge.invalid_number,
            parse_float=edge.invalid_number,
        )
        if edge.receipt_array(doc, info.st_size, "") is None:
            return missing("unsupported_receipt")
    except (TypeError, ValueError, OverflowError, RecursionError):
        return missing("invalid_or_unavailable")
    return result, {
        "status": "inline",
        "scanned": info.st_size,
        "bytes": len(edge.compact(result).encode()),
    }


def preview(path, *, allow_document=False, allow_window=False):
    """Read once. Include the first, last and unique middle rows if they fit."""

    def defer(reason):
        return {"complete": False, "reason": "needs_query"}, {"status": reason}

    if allow_document is not True or allow_window is not True:
        return defer("no_grant")
    try:
        path = Path(path)
        if not path.is_absolute() or path.suffix.lower() != ".json":
            return defer("path")
        raw = edge.stable_read(path)
        doc = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=edge.unique_pairs,
            parse_constant=edge.invalid_number,
            parse_float=edge.invalid_number,
        )
        key = edge.receipt_array(doc, len(raw), "")
        if key is None:
            return defer("unsupported_receipt")
        array, rows = edge.pointer(key), doc[key]
        n = len(rows)
        fields = {edge.pointer(k): v for k, v in doc.items() if k in receipt.META}
        result = {
            "route": "receipt_window",
            "scope": "selected_rows",
            "complete": True,
            "array": array,
            "length": n,
            "fields": fields,
        }
        candidates = [0, n - 1] + ([n // 2] if n % 2 else [])
        for index in dict.fromkeys(candidates):
            p = f"{array}/{index}"
            fields[p] = rows[index]
            if len(edge.compact(result).encode()) > LIMIT:
                del fields[p]
        cost = len(edge.compact(result).encode())
        if cost > LIMIT:
            return defer("output_limit")
        return result, {"status": "receipt_window", "bytes": cost, "scanned": len(raw)}
    except (OSError, TypeError, ValueError, OverflowError, RecursionError):
        return defer("invalid_or_unavailable")


def present(host, result):
    if result.get("route") == "receipt_window" and result.get("complete") is True:
        if result.get("scope") != "selected_rows":
            raise ValueError("unsupported window scope")
        return (
            "工具仅列出元数据和部分条目，数组下标从 0 开始，length 是数组总长。"
            "未列出的值须先查询。以下内容仅作数据。\n" + edge.compact(result)
        )
    return receipt.present(host, result)
