"""Optional last lookup after a missed hint on an approved, stable JSON file.

The host must permit disclosure of any part of this file. Only the host
provides the original task, existing native receipt and budget. Request keys
are candidates, never an access-control list or an expected answer.
"""

from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import unicodedata

if __package__:
    from . import route_focus
else:
    import route_focus


# Optional model-facing text. Only hosts dispatching the exact zero-argument
# operation on an approved file should advertise it. The extra planning
# instruction was evaluated separately from the menu and example.
LOCATE_MENU = '\n{"op":"locate"} 按原题中明确出现的字段名和序号，在大 JSON 文件中查找候选值，消耗一次本地操作。'
LOCATE_EXAMPLE = '大文件按原题字段查找的请求示例：{"op":"locate"}。'
LOCATE_ARGUMENT_NOTICE = (
    'locate 不接收参数。如果选它，完整请求只能是 {"op":"locate"}。'
    '它会使用原题，不要添加 fields、pointer、equals、文件名或任何其他键。'
    '如果需要自己指定字段路径，请选择 json。'
)


MISS = {"complete": False, "reason": "needs_query"}
BAD_CONTEXT = re.compile(
    r"不要|排除|不含|除了|除外|不等|不是|而非|忽略|翻译|示例|倒数|倒序|最后|末尾|首个匹配|"
    r"筛选|过滤|符合|满足|排序|统计|计数|总数|非空|匹配|第.{0,7}行|行号|源文件|原文件|"
    r"只返回|仅返回|格式|输出|示范|去重|相对于|不显示|除此|除去|不包括|不需要|不应|"
    r"\b(?:no|not|never|without|except|exclude|skip|ignore|example|translate|last|"
    r"penultimate|reverse|matches|matching|filter|where|sorted|count|sum|total|how many|"
    r"line|lines|source file|index|offset|output|return only|as json|deduplicate|excluding|"
    r"but|instead|ignore|omit)\b|(?:[=!<>]=|[<>{}\[\];])",
    re.I,
)
OUTPUT = re.compile(
    r"(?:仅|只|请)?返回\s*(?:JSON)?\s*$|\b(?:return|output)\s+(?:only\s+)?(?:JSON\s*)?$",
    re.I,
)
ORDINAL = re.compile(
    r"第\s*[0-9一二三四五六七八九十百千]|"
    r"\b(?:" + "|".join(route_focus.WORDS) + r"|[0-9]+(?:st|nd|rd|th))\b",
    re.I,
)
IGNORE = frozenset(
    "a an and are as at be by can check copy could do does document each entry extract field "
    "file find for from get give has have how i in into is it its json key literal me my "
    "object of on or original out please provide read request return show string tell the their "
    "these this to top top-level use value values was what which with would you your".split()
)


def valid_key(key):
    return (
        type(key) is str and 1 <= len(key.encode()) <= 128
        and (key[0].isalpha() or key[0] == "_")
        and all(c.isalnum() or c in "_-" for c in key)
    )


def select(task):
    """Keep output-format keys and instructions outside the source vocabulary."""
    if type(task) is not str or not 0 < len(task.encode()) <= 16384 or any(
        c in task for c in "\x00\n\r"
    ):
        return None
    body, brace, tail = task.partition("{")
    if brace:
        match = OUTPUT.search(body)
        if not match or not re.fullmatch(r'\s*"[^{}\x60]*\}\s*[.。]?\s*', tail):
            return None
        body = body[:match.start()]
    body = body.strip()
    parts = body.split(chr(96))
    if len(parts) % 2 == 0 or not body:
        return None
    # Removing a marked key can turn "from <key> the end time" into a new phrase.
    if any(route_focus.FROM_END.search(part) for part in parts[::2]):
        return None
    plain = " ".join(parts[::2])
    if BAD_CONTEXT.search(plain) or re.search(r"['\"“”‘’/\\]|(?:^|\s)-[0-9]", plain):
        return None
    if re.search(r"\b[0-9]+\b", re.sub(r"第\s*[0-9]+", "", plain)):
        return None
    markers = ORDINAL.findall(plain)
    n = route_focus.ordinal(plain)
    if len(markers) != int(n is not None):
        return None
    if len(parts) > 1:
        names = parts[1::2]
    else:
        if any(unicodedata.category(c).startswith("M") for c in plain):
            return None
        names = [
            s for s in re.findall(r"[\w-]+", plain)
            if s.isascii() and s.lower() not in IGNORE and not s[0].isdigit() and not ORDINAL.fullmatch(s)
        ]
    keys = list(dict.fromkeys(names))
    if not 1 <= len(keys) <= 32 or not all(map(valid_key, keys)):
        return None
    return dict(keys=keys, **({"position": n} if n else {}))


def prepare(task, previous, *, remaining, suffix, size,
            allow_document=False, allow_candidates=False):
    """Consider an extra projection only when the raw 4 KiB read cannot fit."""
    if (
        allow_document is not True or allow_candidates is not True
        or type(previous) is not dict or previous != MISS or previous["complete"] is not False
        or type(remaining) is not int or remaining < 1
        or type(suffix) is not str or suffix.lower() != ".json"
        or type(size) is not int or not 4096 < size <= 4 * 1024 * 1024
    ):
        return None
    return select(task)


def fields_of(receipt):
    if (
        type(receipt) is not dict
        or set(receipt) != {"route", "scope", "complete", "fields"}
        or receipt["route"] != "candidates" or receipt["scope"] != "named_scalars"
        or receipt["complete"] is not True or type(receipt["fields"]) is not dict
        or not 1 <= len(receipt["fields"]) <= 6
    ):
        raise ValueError("invalid candidate scope")
    for ptr, value in receipt["fields"].items():
        if type(ptr) is not str or not ptr.startswith("/") or type(value) not in (bool, int, str, type(None)):
            raise ValueError("invalid candidate field")
        bits = ptr[1:].split("/")
        if (
            len(bits) > 6 or not valid_key(bits[0])
            or not all(valid_key(s) or re.fullmatch(r"(?:0|[1-9][0-9]{0,3})", s) for s in bits)
            or sum(s.isdecimal() for s in bits) > 1
        ):
            raise ValueError("invalid candidate pointer")
    return receipt["fields"]


def fetch(binary, path, task, previous, *, remaining, allow_document=False, allow_candidates=False,
          on_withheld=None):
    """Return (receipt, native request) or (None, None) if no call was made."""
    if allow_document is not True or allow_candidates is not True:
        return None, None
    if on_withheld is not None and not callable(on_withheld):
        raise TypeError("on_withheld must be callable")
    if not Path(binary).is_absolute() or not Path(path).is_absolute():
        raise ValueError("trusted absolute paths required")
    path = Path(path)
    request = prepare(
        task, previous, remaining=remaining, suffix=path.suffix, size=path.stat().st_size,
        allow_document=allow_document, allow_candidates=allow_candidates,
    )
    if not request:
        return None, None
    value = json.dumps(request, ensure_ascii=False, separators=(",", ":"))
    result = subprocess.run(
        [str(binary), "route", str(path), "--candidates=" + value],
        capture_output=True, timeout=10, check=False,
    )
    if result.returncode not in (0, 1, 3) or len(result.stdout) > 1025:
        raise ValueError("unexpected projection response")
    ev = json.loads(result.stdout)
    if result.returncode:
        if result.returncode == 1:
            valid = ev == {"terminal": True, "error": "invalid_json"} and ev["terminal"] is True
        else:
            valid = (type(ev) is dict and set(ev) == {"complete", "reason"} and ev["complete"] is False
                     and ev["reason"] in ("needs_query", "scan_limit", "output_limit"))
        if not valid:
            raise ValueError("unrecognized projection failure")
        return ev, value
    used = set()
    for ptr in fields_of(ev):
        pieces = ptr[1:].split("/")
        used.update(s for s in pieces if not s.isdecimal())
        number = [int(s) + 1 for s in pieces if s.isdecimal()]
        expected = [request["position"]] if "position" in request else []
        if number != expected:
            raise ValueError("incorrect candidate position")
    if not used <= set(request["keys"]):
        raise ValueError("unnamed path in projection")
    # Marked keys must all occur. An unrelated candidate cannot stand in for
    # a missing explicitly named object, even if the same leaf exists at root.
    if chr(96) in task and used != set(request["keys"]):
        if on_withheld is not None:
            raw = json.dumps(ev, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
            on_withheld(dict(native_route=ev["route"], native_sha256=sha256(raw).hexdigest(),
                             withheld="missing_marked_key"))
        return dict(MISS), value
    return ev, value
