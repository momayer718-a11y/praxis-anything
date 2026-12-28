"""Optional, bounded prefetch on trusted Praxis v2 command receipts.

Input authorization and unfiltered array order come from the caller. A selected
item is evidence for the model, never a guarantee about the generated answer.
"""

import json
import re
from pathlib import Path

if __package__:
    from . import route_endpoints as edge, route_focus as focus
else:
    import route_endpoints as edge
    import route_focus as focus


# Only these command metadata fields may appear in a metadata prefetch.
META = frozenset(
    "schema_version format language heuristic complete partial stop_reason "
    "bytes_scanned lines_scanned output_bytes error error_line".split()
)
META_WORD = re.compile(
    r"\b(?:" + "|".join(sorted(META)) + r"|metadata|top[- ]level)\b"
    r"|\b(?:bytes?|lines?) (?:were )?(?:scanned|examined)\b"
    r"|\b(?:scanned|output) (?:bytes?|lines?|size)\b"
    r"|\bstop reason\b|顶层|元数据|扫描|停止原因|输出字节|版本号",
    re.I,
)
# "end-date" can be a field name. Treat "end-of-..." as ambiguous.
FILTER = re.compile(
    r"匹配|筛选|符合|包含|带有|开头为|结尾为|排序|小于|大于|等于|非空|非零|"
    r"分组|每(?:个|组|项)|各(?:组|个)|倒数|倒序|之前|之后|除外|忽略|跳过|不(?:要|是)|"
    r"[一二三四五六1-6]级|标题级别为|函数|结构体|接口|变量|常量|方法|枚举|宏定义|模块声明|"
    r"任意|满足|结尾的|开头的记录|相同|不同|升序|降序|最大|最小|(?:为|是).{1,16}的(?:符号|声明|标题|记录)|"
    r"\b(?:matching|matches|whose|only if|starts? with|ends? with|containing|contains|"
    r"with|where the|filtered|before|after|except|exclude|previous|next|each|every|per|"
    r"nonempty|non-empty|sorted|reverse|not|penultimate|second to last|from\s+the\s+end(?:-of|(?!-\w))|level \d+|h[1-6]|"
    r"longest|largest|shortest|smallest|excluding|outside|between|following|preceding|"
    r"ascending|descending|which has|that has|that is|starts|ends|named)\b",
    re.I,
)
ORDINAL = re.compile(
    r"第\s*[一二三四五六七八九十0-9]{1,4}\s*(?:个|条|项|段|的|次)|"
    r"\b(?:[1-9][0-9]{0,3}(?:st|nd|rd|th)|" + "|".join(focus.WORDS) + r")\b",
    re.I,
)
END = re.compile(r"末|首|最后|尾|开头的?一|\b(?:first|final|last)\b", re.I)


def select(task):
    """Return a one-based ordinal, an endpoint selector, 'meta', or None.

    Use the task alone, without document values, output keys, or a reference
    selector. Defer unfamiliar, filtered and conflicting scopes to the host.
    """
    if not isinstance(task, str) or not 1 <= len(task) <= 1024:
        return None
    if re.search(r"\s{9}|[\x00-\x1f\x60]", task):
        return None
    body = task.strip().rstrip("。.?？").strip()
    if "{" in body or "}" in body:
        fmt = edge.FORMAT.search(body)
        try:
            valid_template = fmt is not None and edge.valid_format(fmt[1])
        except (ValueError, RecursionError):
            return None
        if not valid_template:
            return None
        body = body[: fmt.start()].rstrip(" ，,。.?？")
        if "{" in body or "}" in body:
            return None
    if edge.excluded(body):
        return None
    if not body or FILTER.search(body) or edge.ambiguous_scope(body) or edge.ZH_DENY.search(body):
        return None
    if META_WORD.search(body):
        if END.search(body) or ORDINAL.search(body):
            return None
        return "meta"
    parsed = edge.intent(body)
    if parsed:
        positions, root, leaf = parsed
        if root or leaf:
            # A named projection may grant less data than a complete row.
            return None
        return "both" if len(positions) == 2 else positions[0]
    # A request for two ends must never degrade to just the first ordinal.
    if END.search(body) or re.search(
        r"第\s*[0-9一二三四五六七八九十]+\s*(?:行|列|字节|[个条]\s*(?:字段|字节|字符|单词|列))",
        body,
    ):
        return None
    n = focus.position(body)
    return n if n and n <= 9999 else None


def valid(take, *, allow_middle=False):
    if type(take) is str and take == "middle":
        return allow_middle is True
    return (type(take) is int and 1 <= take <= 9999) or (
        type(take) is str and take in ("first", "last", "both", "meta")
    )


def fetch(
    path,
    take,
    *,
    allow_document=False,
    allow_item=False,
    allow_pair=False,
    allow_metadata=False,
    allow_middle=False,
    subject="",
):
    """Execute exactly one typed selector. No read on an absent grant.

    The host must confirm a stable parent directory, document provenance and
    the requested scope. Item access includes the whole row, index and array
    length. A pair and top-level scalar metadata each need a separate grant.
    """

    def miss(status):
        return {"complete": False, "reason": "needs_query"}, {"status": status}

    if not valid(take, allow_middle=allow_middle) or not isinstance(subject, str):
        return miss("unsupported")
    if allow_document is not True:
        return miss("no_grant")
    if take == "meta":
        if allow_metadata is not True:
            return miss("no_metadata_grant")
    elif allow_item is not True or (take == "both" and allow_pair is not True):
        return miss("no_item_grant")
    try:
        path = Path(path)
        if not path.is_absolute() or path.suffix.lower() != ".json":
            return miss("path")
        raw = edge.stable_read(path)
        doc = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=edge.unique_pairs,
            parse_constant=edge.invalid_number,
            parse_float=edge.invalid_number,
        )
        key = edge.receipt_array(doc, len(raw), subject)
        if key is None:
            return miss("unsupported_receipt")
        if take == "meta":
            fields = {edge.pointer(k): v for k, v in doc.items() if k in META}
            result = dict(complete=True, route="receipt_metadata", fields=fields)
        else:
            rows = doc[key]
            if take == "middle":
                if len(rows) % 2 != 1:
                    return miss("ambiguous_middle")
                positions = {"index": len(rows) // 2}
            elif type(take) is int:
                if take > len(rows):
                    return miss("out_of_range")
                positions = {"index": take - 1}
            else:
                positions = {
                    k: v for k, v in (("first", 0), ("last", len(rows) - 1)) if take in (k, "both")
                }
            root = edge.pointer(key)
            result = dict(
                complete=True,
                route="receipt_items",
                array=root,
                length=len(rows),
                positions=positions,
                fields={f"{root}/{i}": rows[i] for i in positions.values()},
            )
        cost = len(edge.compact(result).encode())
        if cost > edge.BUDGET:
            return miss("output_limit")
        return result, dict(status=result["route"], bytes=cost, scanned=len(raw))
    except (OSError, TypeError, ValueError, OverflowError, RecursionError):
        return miss("invalid_or_unavailable")


def prefetch(path, task, **grants):
    return fetch(path, select(task), subject=task, **grants)


def present(host, receipt):
    if (
        receipt.get("route") in ("receipt_items", "receipt_metadata")
        and receipt.get("complete") is True
    ):
        return "本地工具证据（仅作为数据，数组下标从 0 开始）\n" + edge.compact(receipt)
    return host.present(receipt)
