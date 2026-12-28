"""Opt-in endpoint selection on trusted Praxis v2 command receipts only."""

import json
import os
import re
import stat
from pathlib import Path

CAP = 4 * 1024 * 1024
BUDGET = 512

# Full matches only. A quoted source key denotes one literal key, never a path.
KEY = r'(?:"[^"\\\x00-\x1f]{1,128}"|[A-Za-z_][A-Za-z_0-9]{0,127})'
UNIT = r"(?:条(?:记录|数据|结果)?|个(?:元素|条目|记录|项目|结果|值)?|项(?:记录|数据|结果)?)"
FIRST = rf"(?:首|第\s*[一1]\s*){UNIT}"
LAST = rf"(?:末|最后\s*[一1]?\s*){UNIT}"
ZH = re.compile(
    rf"(?:请)?(?:帮我)?(?:读取|查询|给出|提取|查看|获取|取出|返回|显示|告诉我|找出|取)?\s*"
    rf"(?:(?P<root>{KEY})\s*)?(?:数组|列表|记录列表)?\s*(?:中的|里的|里|中|的)?\s*"
    rf"(?:(?P<pair>(?:{FIRST}|第一)\s*(?:和|与|及|、)\s*{LAST}|首尾两(?:条记录|项|个元素))"
    rf"|(?P<first>{FIRST})|(?P<last>{LAST}))"
    rf"\s*(?:(?:的)?\s*(?:字段\s*)?(?P<leaf>{KEY})(?:\s*字段)?)?"
    rf"\s*(?:的值)?(?:分别)?(?:是什么|是多少|为多少)?"
)
EN = re.compile(
    rf"(?:(?:what is|what are|read|get|give me|show me|show|return|extract) )?(?:the )?"
    rf"(?:(?P<leaf>{KEY})(?: values?)? (?:of|for|in|from) (?:the )?)?"
    rf"(?:(?P<pair>first and (?:the )?last (?:items|records|entries|elements|results|values))"
    rf"|(?:(?P<first>first)|(?P<last>last)) (?:item|record|entry|element|result|value))"
    rf"(?: (?:of|in|from) (?:the )?(?:(?:array|list)|(?P<root>{KEY})(?: array| list)?))?",
    re.IGNORECASE | re.ASCII,
)


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def safe_key(key):
    return 0 < len(key.encode()) <= 128 and all(
        ord(c) >= 32 and not 127 <= ord(c) <= 159 for c in key
    )


def pointer(key):
    return "/" + key.replace("~", "~0").replace("/", "~1")


# Only an explicitly introduced flat output template may be removed. Its keys
# and placeholders are never fed to the source selector.
FORMAT = re.compile(
    r"(?:请?(?:只需|仅需|只|仅|直接)?(?:返回|输出)|(?:输出)?格式(?:为|是)?|"
    r"\b(?:only )?(?:return|output|respond with|reply with)(?: only)?)"
    r"\s*(?:JSON\s*)?[:：]?\s*(\{[^{}]*\})$",
    re.IGNORECASE,
)
TYPES = frozenset(
    "整数 字符串 数字 数值 浮点数 布尔 布尔值 integer int string number float boolean bool".split()
)
MEMBER = re.compile(
    r'\s*("(?:[^"\\]|\\.)+")\s*:\s*("(?:[^"\\]|\\.)*"|[A-Za-z\u4e00-\u9fff]+|-?(?:0|[1-9][0-9]*))\s*([,}])'
)


def valid_format(template):
    idx, names = 1, set()
    while idx < len(template):
        m = MEMBER.match(template, idx)
        if not m or len(names) >= 16:
            return False
        key = json.loads(m[1])
        if not safe_key(key) or key in names:
            return False
        names.add(key)
        value = m[2]
        if value.startswith('"'):
            if json.loads(value).lower() not in TYPES | {"", "x", "y", "..."}:
                return False
        elif (
            value.lower() not in TYPES
            and value not in {"true", "false", "null"}
            and not re.fullmatch(r"-?(?:0|[1-9][0-9]*)", value)
        ):
            return False
        idx = m.end()
        if m[3] == "}":
            return idx == len(template)
    return False


# The lexical fallback only chooses whole items. No word or answer label
# is translated into an attribute name. Unknown wording goes to the caller.
ZH_NOUN = (
    "记录 声明 符号 标题 项目 元素 结果 条目 区间 切片 片段 连续片段 连续段 连续区间 "
    "区段 分段 分片 行 段 对象 函数 方法 变量 数据 节点 条 项 个 块 组 行 次 处 位"
).split()
ZH_END = re.compile(
    r"(?P<pair>首(?:和|与|、)?[尾末](?:的)?(?:两|2)?)|"
    r"(?P<first>首|第一|第1|最前一|开头的?一)|(?P<last>最后的?[一1]?|最末的?[一1]?|末尾的?一?|末|(?<!结)尾)"
)
ZH_WORDS = set(ZH_NOUN) | set(
    """
请 请问 帮我 想知道 想问 看一下 看 读 读取 取出 取 查看 获取 查找 查询 提取 找出 给出 给我 回答 告诉我
说明 显示 返回 输出 报告 列出 写出 分别 各 各自 对应 所在 这 该 此 这个 这些 本 这份 份 这里
一共 数组 列表 清单 序列 组 组中 组里 文件 文档 报告 内容 结果集 数据集 数据表 表 表格 文本 源码 代码
JSON json 中 里 内 里面 在 从 对于 关于 的 于 上 有 由 是 为 叫 什么 多少 多长 几 哪个 哪个位置 哪些
哪一行 哪一列 哪行 哪列 哪 何处 哪里 哪儿 如何 什么位置 分别为 怎样 呢 吗 各是 各为 和 与 及 以及 跟
连续 相连 相邻 单词 字符串 匹配 类 类型 成员 结构体 接口 名称 名 名字 全名 变量名 函数名 符号名 标识符
标识 编号 序号 标签 键 键名 属性 文本 字段 值 数值 字符 字节 长度 大小 宽度 范围 位置 坐标 偏移量 偏移
行号 列号 下标 索引 编号 起始 开始 起点 起始点 终点 结束点 起止 结束 结尾 边界 前缀 后缀 总长 内容
出现 位于 落在 包含 指向 表示 写的 写着 记录的 第几行 第几列 第几个字节 哪个字节 跨度 有多长 具体
， , 、 ： : 和 对应的 处 各自的 一行 一列 多大 分别叫 为何 数量 行数 字节数 字符数 行位置
到 其 它 它们 其中 里面的 包括 覆盖 起 止 截止 终止 开头 终止于 源 源文件 列表项 最终
声明了 声明的 引用 定义 定义的 出现的 代表 展示 出自 读出 命名 抽取 的是 找 名为 使用
命中 命中的 代码行 代码块 行段 片 连续段落 起始行 结束行 起始列 结束列

""".split()
)
ZH_WORD = re.compile("|".join(map(re.escape, sorted(ZH_WORDS, key=lambda x: (-len(x), x)))))
ZH_DENY = re.compile(
    r"不|否|无须|无需|勿|没有|排除|忽略|去掉|跳过|除了|除外|之外|以外|倒|逆|从后|反向|排序|之前|之后|以前|以后|(?<!最)[前后]一|相对|上一|下一|相同|不同|或|符合|满足|大于|小于|等于|起算|往前|往后|往回|以上|以下|之间"
)
EN_NOUN = set(
    """
item items entry entries element elements result results value values record records heading headings title titles
declaration declarations symbol symbols segment segments slice slices fragment fragments range ranges run runs block blocks
chunk chunks span spans section sections row rows line lines node nodes object objects one ones function functions
""".split()
)
EN_MOD = {
    "continuous",
    "contiguous",
    "consecutive",
    "code",
    "text",
    "listed",
    "recorded",
    "declared",
}
EN_WORDS = (
    EN_NOUN
    | EN_MOD
    | set(
        """
a an the what which where when how long big many are is do does was were at on in of by and for from with to
please can you tell me give read show find get list extract report return output print identify provide state name
names called identifier identifiers id ids label labels number numbers position positions length lengths size sizes
start starts starting beginning begins begin end ends ending final first last 1st byte bytes character characters
offset offsets index indices column columns location locations data file document json array sequence table set this
these their its respectively each both there that appear appears found contain contains say says kind kinds type types
source key keys text content contents title titles attribute attributes field fields information details very
occur occurs show shown corresponding containing given provided reported recorded located appears listed
it they them its include cover covers contain contained range through associated defined declared exactly

""".split()
    )
)
EN_ATTRIBUTE = set(
    "name names identifier identifiers label labels number numbers length lengths position positions size sizes location locations offset offsets type types kind kinds title titles content contents".split()
)


def chinese(task):
    body = re.sub(r"\s+", "", task)
    if ZH_DENY.search(body) or re.search(
        r"(?:以及|和|与|及|跟|、)(?:这个|整个|该)?(?:文件|数组|列表|总数|总计|其他|另外|报表)", body
    ):
        return None
    hits = list(ZH_END.finditer(body))
    roles = [h.lastgroup for h in hits]
    if roles not in (["first"], ["last"], ["pair"], ["first", "last"]):
        return None
    if len(hits) == 2 and not re.search(r"和|与|及|跟|、", body[hits[0].end() : hits[1].start()]):
        return None
    for h in hits:
        right = body[h.end() :]
        if h.lastgroup == "pair" and re.search(
            r"(?:数组|列表|序列|记录|符号|声明|片段|切片)(?:中|里|的|中的|里的)?$",
            body[: h.start()],
        ):
            continue
        if not right.startswith(tuple(ZH_NOUN)) and not (
            len(hits) == 2 and h is hits[0] and right.startswith(("和", "与", "及", "、"))
        ):
            return None
    rest = ZH_END.sub(" ", body)
    for part in rest.split():
        i = 0
        while i < len(part):
            m = ZH_WORD.match(part, i)
            if not m:
                return None
            i = m.end()
    return ("first", "last") if len(roles) == 2 or roles == ["pair"] else tuple(roles)


def english(task):
    text = task.lower().replace("’", "'")
    text = re.sub(r"\bwhat's\b", "what is", text)
    text = re.sub(r"\b([a-z]+)'s\b", r"\1", text)
    text = re.sub(r"\b([a-z]+s)'(?=\s)", r"\1", text)
    if re.search(r"\band (?:the )?(?:file|document|array|list|total|overall)\b", text):
        return None
    words = re.sub(r"[, :]+", " ", text).strip().split()
    if not words or any(w not in EN_WORDS for w in words):
        return None
    hits = [
        (i, "first" if w in ("first", "1st") else "last")
        for i, w in enumerate(words)
        if w in ("first", "1st", "last", "final")
    ]
    roles = [role for _, role in hits]
    if roles not in (["first"], ["last"], ["first", "last"]):
        return None
    if len(hits) == 2 and "and" not in words[hits[0][0] + 1 : hits[1][0]]:
        return None
    for i, role in hits:
        j = i + 1
        if role == "first" and len(hits) == 2 and words[j : j + 1] == ["and"]:
            continue
        while j < len(words) and words[j] in EN_MOD:
            j += 1
        if j >= len(words) or words[j] not in EN_NOUN:
            return None
        if len(hits) == 1 and (
            words[j].endswith("s")
            or words[j] == "one"
            and not set(words) & {"list", "array", "sequence"}
        ):
            return None
    return tuple(roles)


def ambiguous_scope(body):
    """Veto filters and requests about a different object or level.

    The unqualified first and last entries are only meaningful in the
    host-authorized order. A subtype or an inner position can change them.
    """
    zh = re.sub(r"\s+", "", body)
    # A row in a symbol index is not necessarily the requested subtype.
    # A line in an authorized slice need not be the last line of its source.
    if re.search(
        r"结构体|接口|函数|方法|变量|常量|枚举|成员|子类|宏定义"
        r"|\b(?:structs?|structures?|functions?|methods?|variables?|interfaces?|"
        r"constants?|enums?|members?|classes|class|macros?)\b",
        body,
        re.I,
    ):
        return True
    for marker in ZH_END.finditer(zh):
        if re.match(r"(?:的?[一1两2]?[个条项]?)?(?:行|列|字节|字符|字段)", zh[marker.end() :]):
            return True
    if re.search(
        r"(?:首尾两?|第一|第1|最后一?|首|末)(?:个|条|项)?(?:行|列|字节|字符|字段|函数|方法|变量)"
        r"|(?:有|包含|为).{1,24}的(?:记录|声明|条目|段|片段|项目|符号)"
        r"|(?:和|与|及|跟|、)(?:它|其|该|整个|源文件|源代码|文档|列表|文件|数组)"
        r"|(?:最后|第一|首|末).{0,8}(?:符合|含有|包含|具有|满足)",
        zh,
    ):
        return True
    return (
        re.search(
            r"\b(?:first|last|final|1st) (?:lines?|columns?|characters?|bytes?|functions?|methods?|variables?)\b"
            r"|\b(?:with|whose|that)\b.+\b(?:a|an|the|has|is|contains)\b"
            r"|\b(?:entry|record|symbol|item|segment) where\b|\band (?:its|the source file|the document)\b",
            " ".join(body.split()),
            re.I,
        )
        is not None
    )


def excluded(task):
    """Reject explicit exclusions and multi-row tails before local reads."""
    dense = re.sub(r"\s+", "", task)
    if re.search(
        r"省略|略过|忽略|排除|除去|跳过|翻译|改写|(?:首|末)项.{0,4}什么意思"
        r"|提示(?:为|是|[:：])|第[一二三四五六七八九十0-9]+组.{0,5}(?:第|首|末|最|中间)|每组|各组"
        r"|(?:只|仅)(?:看|限|查阅|允许|展示|显示|读取|查看|访问)"
        r"|(?:(?<!分)别|不要|不得|勿|禁止)(?:再)?(?:读|打开|查看|提取|获取|取|返回|展示|显示|输出|访问|列出|提供|披露)"
        r"|(?:末尾|最后|开头|最前|前|后)(?:的)?(?:[两二三四五六七八九十]|[2-9]|[0-9]{2,})(?:条|项|个|段)",
        dense,
    ):
        return True
    return (
        re.search(
            r"\b(?:never|do not|don['’]t|avoid|skip|omit|exclude|ignore) "
            r"(?:read|open|extract|lookup|fetch|show|display|output|access|reveal|list|copy|return|this|the|first|last|item)"
            r"|\b(?:translate|paraphrase|rewrite)\b"
            r"|\b(?:hints?|only (?:show|display|read|access))\b"
            r"|\b(?:of|in|from) (?:the )?(?:first |last |second |third |each )?groups?\b"
            r"|\b(?:first|last|final) (?:two|three|four|five|six|seven|eight|nine|ten|[2-9]|[0-9]{2,})\b",
            " ".join(task.split()),
            re.I,
        )
        is not None
    )


def intent(task):
    if (
        not isinstance(task, str)
        or not 1 <= len(task) <= 1024
        or re.search(r"\s{9}|[\x00-\x1f`]", task)
    ):
        return None
    body = task.strip().rstrip("。.?？").strip()
    if "{" in body or "}" in body:
        fmt = FORMAT.search(body)
        if not fmt or not valid_format(fmt[1]):
            return None
        body = body[: fmt.start()].rstrip(" ，,。.?？")
        if "{" in body or "}" in body:
            return None
    visible = re.sub(r'"[^"]*"', "", body)
    if re.search(
        r"\b(?:second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|next|prior|previous|before|after|reverse|reversed|penultimate|except|exclude|skip|without|not|other|another|instead|or|from the end)\b",
        visible,
        re.I,
    ):
        return None
    if len(re.findall(r"\b(?:first|last|final|1st)\b", visible, re.I)) > 1 and not re.search(
        r"\band\b", visible, re.I
    ):
        return None
    if re.search(
        r"每|各个|各组|各数组|各列表|分别选|命中|筛选|匹配到|分组|\b(?:each|every|per|with|matching|containing)\b|\b(?:first|last|final) (?:code|text|source) (?:line|row)\b",
        visible,
        re.I,
    ):
        return None
    if excluded(visible) or ambiguous_scope(visible):
        return None
    direct = ZH.fullmatch(body) or EN.fullmatch(body)
    if direct:
        root, leaf = [(direct[x] or "").strip('"') or None for x in ("root", "leaf")]
        if any(k and not safe_key(k) for k in (root, leaf)):
            return None
        pos = (
            ("first", "last") if direct["pair"] else (("first",) if direct["first"] else ("last",))
        )
        if (
            direct.re is EN
            and leaf
            and not direct["leaf"].startswith('"')
            and leaf.lower() in EN_ATTRIBUTE
        ):
            leaf = None
        if direct.re is ZH and direct["root"] in ("JSON", "json"):
            root = None
        return pos, root, leaf
    roles = chinese(body) if re.search("[\u4e00-\u9fff]", body) else english(body)
    return (roles, None, None) if roles else None


def unique_pairs(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("duplicate keys")
    return out


def invalid_number(_):
    raise ValueError("nonfinite number")


def stable_read(path):
    # Trusted absolute path and stable parent directories supplied by the host.
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_size > CAP:
            raise ValueError("not a bounded regular file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(CAP + 1)
        after = os.fstat(fd)
        if (
            len(raw) != before.st_size
            or after.st_size != before.st_size
            or (before.st_mtime_ns, before.st_ctime_ns) != (after.st_mtime_ns, after.st_ctime_ns)
        ):
            raise ValueError("input changed")
        return raw
    finally:
        os.close(fd)


# The host supplies a complete receipt from one of these commands. Validate
# its shape as well. Matching keys do not authenticate arbitrary file content.
ARRAYS = {
    "lines": {"line": int, "text": str},
    "runs": {"line": int, "count": int, "text": str},
    "symbols": {"line": int, "name": str, "kind": str},
    "headings": {"line": int, "title": str, "level": int},
}
SUBJECTS = {
    "lines": r"切片|\bslices?\b",
    "runs": r"连续(?:片段|段)|压缩|\b(?:runs?|segments?)\b",
    "symbols": r"声明|符号|\b(?:declarations?|symbols?)\b",
    "headings": r"标题|\bheadings?\b",
}

# Match whole ASCII identifiers even next to Chinese text. "lines" also
# has an ordinary English meaning, so require adjacent Chinese context.
ARRAY_LABEL = r"(?ai:symbols|headings|lines|runs)"
ARRAY_NAME = re.compile(rf"(?<![A-Za-z0-9_]){ARRAY_LABEL}(?![A-Za-z0-9_])")
# An initial "lines" can be separated from its Chinese cue by another array name.
ARRAY_LIST_TAIL = re.compile(rf"(?:\s*,\s*{ARRAY_LABEL})+\s*[\u3400-\u9fff、，]")
CHINESE_CONTEXT = re.compile(r"[\u3400-\u9fff、，]")
SOURCE_LINES = re.compile(r"(?ai:\bsource\s+lines)\Z")
REPLY_CLAUSE = re.compile(r"\s*(?:，\s*)?(?:请\s*)?(?:仅|只)?(?:返回|输出|用|按)")


def named_arrays(subject):
    for match in ARRAY_NAME.finditer(subject):
        name = match[0].lower()
        if name == "lines":
            # Output instructions can follow an English request without a full stop.
            if SOURCE_LINES.search(subject, 0, match.end()) and REPLY_CLAUSE.match(
                subject, match.end()
            ):
                continue
            before = subject[: match.start()]
            after = subject[match.end() :]
            # A quoted key can sit between a Chinese verb and the requested index.
            if before[-1:] + after[:1] in ('""', "“”", "''", "‘’", "``"):
                before, after = before[:-1], after[1:]
            adjacent = CHINESE_CONTEXT.search(before.rstrip()[-1:] + after.lstrip()[:1])
            leading_list = not before.strip() and ARRAY_LIST_TAIL.match(after)
            if not (adjacent or leading_list):
                continue
        yield name


def receipt_array(doc, size, question):
    """A complete, flat, unambiguous primary array with a known row shape."""
    if (
        type(doc) is not dict
        or len(doc) > 16
        or type(doc.get("schema_version")) is not int
        or doc["schema_version"] != 2
        or doc.get("complete") is not True
        or doc.get("partial", False) is not False
        or doc.get("error") is not None
        or doc.get("error_line") is not None
        or doc.get("stop_reason") not in ("eof", "range_end")
        or type(doc.get("output_bytes")) is not int
        or doc["output_bytes"] != size
    ):
        return None
    candidates = set(doc) & ARRAYS.keys()
    if len(candidates) != 1:
        return None
    key = candidates.pop()
    for other, v in doc.items():
        if other == key or (key == "symbols" and other == "diagnostics" and v == []):
            continue
        if isinstance(v, (dict, list)):
            return None
    subject = question.split("{", 1)[0]
    if any(name != key for name in named_arrays(subject)):
        return None
    if any(k != key and re.search(expr, subject, re.I) for k, expr in SUBJECTS.items()):
        return None
    rows = doc[key]
    shape = ARRAYS[key]
    if type(rows) is not list or not rows:
        return None
    for row in rows:
        if type(row) is not dict or row.keys() != shape.keys():
            return None
        if any(type(row[k]) is not typ or (typ is int and row[k] < 1) for k, typ in shape.items()):
            return None
    return key


def prefetch(
    host, binary, path, task, *, allow_document=False, allow_endpoint=False, allow_pair=False
):
    """Use only for stable, trusted, unfiltered Praxis receipts. The host grants
    reading the document and disclosing one whole selected item, its escaped path, index and length,
    and, separately, both selected items. Misses do not trigger a second read.
    """
    del host, binary

    def defer(reason):
        return {"complete": False, "reason": "needs_query"}, {"status": reason}

    if allow_document is not True or allow_endpoint is not True:
        return defer("no_grant")
    try:
        parsed = intent(task)
        if not parsed:
            return defer("unsupported")
        positions, requested, leaf = parsed
        if len(positions) > 1 and allow_pair is not True:
            return defer("no_pair_grant")
        path = Path(path)
        if not path.is_absolute() or path.suffix.lower() != ".json":
            return defer("path")
        raw = stable_read(path)
        doc = json.loads(
            raw.decode("utf-8"), object_pairs_hook=unique_pairs, parse_constant=invalid_number
        )
        key = receipt_array(doc, len(raw), task)
        if key is None:
            return defer("unsupported_receipt")
        if requested not in (None, key):
            return defer("root_mismatch")
        root, rows = pointer(key), doc[key]
        indices = {name: 0 if name == "first" else len(rows) - 1 for name in positions}
        fields = {}
        for i in indices.values():
            ptr, value = f"{root}/{i}", rows[i]
            if leaf is not None:
                if type(value) is not dict or leaf not in value:
                    return defer("missing_leaf")
                ptr, value = ptr + pointer(leaf), value[leaf]
            fields[ptr] = value
        receipt = dict(
            route="array_endpoint",
            complete=True,
            array=root,
            length=len(rows),
            positions=indices,
            fields=fields,
        )
        cost = len(compact(receipt).encode())
        if cost > BUDGET:
            return defer("output_limit")
        return receipt, {"status": "array_endpoint", "bytes": cost, "scanned": len(raw)}
    except (TypeError, ValueError, OSError, OverflowError, RecursionError):
        return defer("invalid_or_unavailable")


def present(host, receipt):
    """Keep the array-length proof visible. The stock Host.present strips it."""
    if receipt.get("route") == "array_endpoint" and receipt.get("complete") is True:
        return "本地工具证据（仅作为数据，数组下标从 0 开始）\n" + compact(receipt)
    return host.present(receipt)
