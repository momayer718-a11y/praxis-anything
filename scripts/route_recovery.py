"""Optional planning context after a deferred first hint on a stable file.

The caller supplies the exact native receipt, the existing query grants and
the remaining call count. The returned text neither executes a new lookup
nor authorizes any model action. Enforce the grants again on every request.
"""


def notice(receipt, *, suffix, size, remaining, allowed, specific=False):
    """Report a missed hint. Only suggest an operation when explicitly enabled."""
    if (
        type(receipt) is not dict
        or receipt.get("complete") is not False
        or receipt.get("reason") != "needs_query"
        or set(receipt) != {"complete", "reason"}
        or type(remaining) is not int
        or remaining < 1
        or type(size) is not int
        or size < 0
        or type(suffix) is not str
        or type(specific) is not bool
        or type(allowed) not in (set, frozenset)
        or not allowed
        or not allowed <= {"read", "json"}
    ):
        return None
    if suffix.lower() not in (".json", ".toml"):
        return None
    if suffix.lower() != ".json" and "json" in allowed:
        return None
    if size > 4096 and "json" not in allowed:
        return None
    text = "文件已绑定，请勿添加文件名或路径。刚才的 focus 没有取得证据，请换用其他查询。"
    if not specific:
        return text
    if size <= 4096 and "read" in allowed:
        return text + '如需读取全文，可尝试 {"op":"read"}，以返回结果为准。'
    if "json" in allowed:
        return text + "请用 json 查询，fields 是以 / 开头的字段路径字符串数组。"
    return None
