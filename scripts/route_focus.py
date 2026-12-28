"""Optional host step for an explicit position in one authorized JSON array.

Use only after granting access to the complete file and disclosing a short
array item to the model. This heuristic does not supply an answer contract.
"""

import json
import re

CN = "零一二三四五六七八九"
WORDS = [
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
    "eleventh",
    "twelfth",
]
# Keep plain "end-date" distinct from "end" followed by punctuation.
FROM_END = re.compile(r"\bfrom\s+the\s+end(?:-of|(?!-\w))\b", re.I)
CN_POSITION = re.compile(r"第\s*([1-9][0-9]{0,3}|[一二三四五六七八九十]{1,3})\s*(?=个|条|项|段|的)")
EN_POSITION = re.compile(
    r"\b(" + "|".join(WORDS) + r"|[1-9][0-9]{0,3}(?:st|nd|rd|th))"
    r"\s+(?:element|entry|item|record|run|symbol|declaration|heading|title|segment|result)\b",
    re.IGNORECASE,
)
# Allow just one complete, forward request. Accepting the field name alone
# could also match "counting backwards" or a comparison with another array.
NAMED_END = re.compile(
    r"\s*(?:please\s+)?(?:(?:read|show|get|find|give|return)\s+(?:me\s+)?)?(?:the\s+)?"
    + EN_POSITION.pattern
    + r"\s+from\s+the\s+(?P<key>end-of-\w+(?:-\w+)*)\s+(?:field|array)\s*[.!?]?\s*",
    re.IGNORECASE,
)


def _forward_position(task):
    """Return the ordinal and any array name required to disambiguate it."""
    if not FROM_END.search(task):
        return ordinal(task), None
    explicit = NAMED_END.fullmatch(task)
    if not explicit or explicit["key"].casefold() == "end-of-list":
        return None, None
    return ordinal(task), explicit["key"]


def position(task):
    """One simple, positive, one-based ordinal. This is intentionally narrow."""
    return _forward_position(task)[0]


def ordinal(task):
    """Parse the ordinal after the caller has excluded reverse directions."""
    if "\x60" in task or re.search(
        r"不要|除外|排除|忽略|倒数|倒序|从后|不是|\b(?:except|not|exclude|skip)\b",
        task,
        re.IGNORECASE,
    ):
        return None
    cn = CN_POSITION.findall(task)
    en = EN_POSITION.findall(task.lower())
    mentions = re.findall(r"第\s*[0-9一二三四五六七八九十]", task)
    words = re.findall(
        r"\b(?:" + "|".join(WORDS) + r"|[0-9]+(?:st|nd|rd|th))\b", task, re.IGNORECASE
    )
    if len(cn) + len(en) != 1 or len(mentions) + len(words) != 1:
        return None
    if cn:
        v = cn[0]
        if v.isascii():
            return int(v)
        if len(v) == 1:
            return 10 if v == "十" else CN.index(v)
        if not re.fullmatch(r"[一二三四五六七八九]?十[一二三四五六七八九]?", v):
            return None
        lead, tail = v.split("十")
        return (CN.index(lead) if lead else 1) * 10 + (CN.index(tail) if tail else 0)
    word = en[0]
    if word in WORDS:
        return WORDS.index(word) + 1
    n = int(word[:-2])
    suffix = "th" if n % 100 in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return n if suffix == word[-2:] else None


def select_pointer(task, receipt):
    """Only derive the path from the authorized receipt and the user's ordinal."""
    n, name = _forward_position(task)
    if not n or receipt.get("complete") is not True:
        return None
    if receipt.get("route") == "sample" and receipt.get("scope") == "sampled_scalars":
        # Only an explicitly identified array can provide an outside item.
        tails = receipt["partial_arrays"]
        if n <= 2 or len(tails) != 1 or not tails[0].startswith("/") or tails[0].count("/") != 1:
            return None
        root = tails[0]
    elif receipt.get("route") == "inline":
        doc = json.loads(receipt["text"])
        if not isinstance(doc, dict):
            return None
        # A short array is still a possible target of the requested ordinal.
        candidates = [k for k, v in doc.items() if isinstance(v, list)]
        if len(candidates) != 1 or len(doc[candidates[0]]) < n:
            return None
        root = "/" + candidates[0].replace("~", "~0").replace("/", "~1")
    else:
        return None
    # An explicit end-of-... name cannot contain a pointer escape or slash.
    if name is not None and root[1:] != name:
        return None
    return f"{root}/{n - 1}"


def prefetch(host, binary, path, task):
    """Return the visible receipt and a trace of the extra typed read, if any.

    Do not reuse a failed probe as evidence. The caller controls whether this
    second read is authorized and whether the supplied file is stable.
    """
    first = host.invoke(binary, path, "--hint", task)
    if path.suffix.lower() != ".json":
        return first, None
    ptr = select_pointer(task, first)
    if ptr is None:
        return first, None
    query = json.dumps({"op": "json", "fields": [ptr]}, ensure_ascii=False, separators=(",", ":"))
    selected = host.invoke(binary, path, "--query", query, max_output_bytes=512)
    trace = {
        "initial": first["route"],
        "query": query,
        "status": selected.get("route") or selected.get("reason") or selected.get("error"),
    }
    if selected.get("complete") is True and set(selected.get("fields", {})) == {ptr}:
        return selected, trace
    return {"complete": False, "reason": "needs_query"}, trace
