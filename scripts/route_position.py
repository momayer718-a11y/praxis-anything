"""Select unfiltered receipt positions independently of answer formatting.

The host grants access to a complete, ordered receipt, not its original source.
For example, a slice's last item cannot establish the end of the source.
"""

import re

if __package__:
    from . import route_receipt as receipt
else:
    import route_receipt as receipt

edge = receipt.edge
focus = receipt.focus
present = receipt.present

# The target must be a row of this document. Scope changes, filters and
# requests for original source positions require a different operation.
BOUNDARY = re.compile(
    r"(?:(?:第一|首|最?末|最后|开头|结尾|末尾)(?:的)?[一1]?[个条]?(?:行|列|字符|字节|字段))"
    r"|(?:第[一二三四五六七八九十0-9]+)(?:行|列|字节|字符)"
    r"|倒[序数]|[前后]面|特定|指定类型|当中满足|以.+(?:开头|结尾)|层级为|重复出现|相邻|子集|子项"
    r"|\b(?:first|last|final|middle|opening|closing) (?:source |original |code |text )?"
    r"(?:line|column|character|byte|field|word)s?\b"
    r"|\b(?:following|followed|precedes|immediately|prior to|after|before|except|"
    r"matching|repeated|filtered|instead|level[- ](?:one|two|three|four|five|six)|"
    r"from the end|of type|every|per|whose|that (?:are|is|begin|end|contain)|"
    r"over|under|less than|more than|at least|at most|(?:second|next)[- ]to[- ]last)\b",
    re.I,
)
NOUN = r"(?:entries|entry|items?|records?|elements?|results?|rows?|runs?|segments?|symbols?|declarations?|headings?|titles?)"
MOD = r"(?:(?:listed|recorded|reported|compressed|continuous|contiguous|saved|slice|returned|indexed|ordered) )?"
EN = re.compile(
    rf"\b(?P<position>first|initial|opening|last|final|closing|middle|central) "
    rf"(?=(?:and (?:the )?(?:last|final) )?{MOD}{NOUN}\b|of (?:the )?(?:list|index|array|sequence)\b)",
    re.I,
)
ZH = re.compile(
    r"(?<![行字段文])(?P<position>首(?:尾|末)|第一|第1(?![0-9])|开头的?一|最?末尾的?一?|最末的?一?|"
    r"最后的?[一1]?|末|首|正?中间|正?中央)"
    r"(?=的?那?(?:两|一|2)?(?:个|条|项|段|片段|条目|标题|记录|符号|声明|元素|结果|"
    r"和|与|、|及|分别|[？?,，。]|$))"
)
ORDINAL = re.compile(rf"\b{NOUN}\s*(?:number\s*|#\s*)?([1-9][0-9]{{0,3}})\b", re.I)
META = re.compile(
    r"扫描|输出大小|停止原因|版本号|元数据|顶层|(?:回执|报告|输出).{0,8}字节"
    r"|(?<![a-z_])(?:schema_version|bytes_scanned|lines_scanned|output_bytes|stop_reason|error_line)(?![a-z_])"
    r"|\b(?:metadata|top[- ]level|bytes? scanned|scanned|output (?:size|bytes)|"
    r"receipt size|stop reason|programming language|schema version|format of the (?:file|receipt))\b",
    re.I,
)
DISQUALIFY = re.compile(
    r"""["“”‘’「」『』/]|(?<![a-z])'|'(?![a-z])|翻译|解释|举例|含义|措辞|改写|什么意思|"""
    r"(?<!分)别(?:再|去|取|读|选|找|看|给|打印|返回|显示|列|用)|禁止|避免|不用|只看|只列|仅看|仅限|"
    r"有效|无效|已批准|已完成|未完成|余下|剩余|(?:所有|全部)(?!空格|空白|字符|标点)|其他|"
    r"过滤|去重|标记为|等于|最[大小长短新旧]|"
    r"\b(?:don['’]?t|never|avoid|omit|ignore|skip|exclude|without|translate|explain|means?|"
    r"phrase|meaning|rewrite|example|sample question|valid|invalid|approved|marked|tagged|only those|"
    r"remaining|rest of|all other|through|or|until|besides|not|unread|completed|active|"
    r"newest|oldest|nonblank|non-blank|includes?|excluding|public|private|unique values)\b|"
    r"\bfrom\b.+\bto the last\b|至(?:最|末)|到(?:最|末)|\d\s*(?:[-–—~:、至到])\s*\d",
    re.I,
)


def plain(task):
    if (
        not isinstance(task, str)
        or not 1 <= len(task) <= 1024
        or re.search(r"\s{9}|[\x00-\x1f\x60]", task)
    ):
        return None
    body = task.strip().rstrip("。.?？").strip()
    if "{" in body or "}" in body:
        fmt = edge.FORMAT.search(body)
        try:
            if not fmt or not edge.valid_format(fmt[1]):
                return None
        except (ValueError, RecursionError):
            return None
        body = body[: fmt.start()].rstrip(" ，,。.?？")
        if "{" in body or "}" in body:
            return None
    return " ".join(body.lower().split())


def select(task):
    """Use only the object and its position. Ignore the schema of the reply."""
    body = plain(task)
    if not body or DISQUALIFY.search(body) or edge.excluded(body):
        return None
    dense = re.sub(r"\s+", "", body)
    if (
        BOUNDARY.search(body)
        or BOUNDARY.search(dense)
        or receipt.FILTER.search(body)
        or edge.ZH_DENY.search(dense.replace("一共", "共"))
        or edge.ambiguous_scope(body)
    ):
        return None
    # A qualifier about how to count is not a second target.
    body = re.sub(r"从(?:第一[个条项]|一|1)开始(?:计数|数)?[，,]?", "", body)
    if len(re.findall(r"[0-9]+", body)) > 1:
        return None
    zh = list(ZH.finditer(re.sub(r"\s+", "", body)))
    words = list(EN.finditer(body))
    suffix = ORDINAL.findall(body)
    ordinal = focus.position(re.sub(rf"\b{MOD}(?={NOUN}\b)", "", body))
    mentions = receipt.ORDINAL.findall(body)
    if len(mentions) > 1:
        return None
    if (zh or words) and any(
        re.sub(r"\s+", "", x)
        not in (
            "first",
            "1st",
            "第一条",
            "第一个",
            "第一项",
            "第一段",
            "第1条",
            "第1个",
            "第1项",
            "第1段",
        )
        for x in mentions
    ):
        return None
    if META.search(body):
        if zh or words or suffix or receipt.ORDINAL.search(body):
            return None
        return "meta"
    if bool(zh) + bool(words) + bool(suffix) > 1:
        return None
    if suffix:
        if len(suffix) != 1 or mentions:
            return None
        return "first" if suffix[0] == "1" else int(suffix[0])
    if not zh and not words:
        if not ordinal or receipt.END.search(body):
            return None
        return "first" if ordinal == 1 else ordinal
    positions = []
    for match in zh or words:
        s = match["position"]
        if s in ("首尾", "首末"):
            positions.extend(("first", "last"))
        elif s in ("middle", "central", "中央", "正中央", "中间", "正中间"):
            positions.append("middle")
        elif s in ("first", "opening", "initial", "首", "第1", "第一", "开头一", "开头的一"):
            positions.append("first")
        else:
            positions.append("last")
    if ordinal and ordinal != 1:
        return None
    if positions == ["first", "last"]:
        return "both" if re.search(r"和|与|及|跟|、|首尾|首末|\band\b", body) else None
    if len(positions) != 1 or re.search(
        r"\b(?:first|last|final) (?:two|three|\d+)\b|最后[两二三2-9]", body
    ):
        return None
    return positions[0]


def specific(goal):
    """Keep partially recognized pairs out of single-row prefetch."""
    take = select(goal)
    # A conjunction can be missed if only the second noun is explicit.
    if take in ("first", "last") and re.search(
        r"\b(?:opening|initial|first)\b.+\b(?:last|closing|final)\b|(?:首|第一).*(?:末|最后|尾)",
        plain(goal),
        re.I,
    ):
        take = None
    return take


# An explicit counting origin is distinct from a requested row. Only
# recognize it as a complete clause, never as the start of a range.
ORIGIN = re.compile(
    r"(?:^|(?<=[，,。；;：:]))\s*从\s*(?:回执中\s*)?"
    r"(?:(?:symbols|headings|lines|runs)\s*(?:的\s*)?)?"
    r"第\s*[1一]\s*项\s*起数\s*(?=[，,。；;：:]|$)"
)
TARGET = re.compile(
    r"第\s*[1-9][0-9]{0,3}\s*(?:项|条记录|个(?:声明|条目|标题))"
    r"(?=$|[。，、,\s的？?])"
)
OTHER_TARGET = re.compile(
    r"首|末|尾|中间|正中|逆|倒|下标|索引值|零基|零起|从|起数|排序|按(?!摘录顺序|回执顺序|原顺序)"
    r"|筛|过滤|匹配|仅保留|只保留|满足|符合|不|排除|或|另外|下一|上一|几个|几项|后续"
    r"|范围|到第|字段第|第[0-9]+项[和及与至到]|[0-9]+[至到~～-]"
)


def counted_ordinal(task):
    """One Chinese counting clause and one unfiltered receipt position."""
    body = plain(task)
    if not body or len(ORIGIN.findall(body)) != 1:
        return None
    subjects = {k for k, pattern in edge.SUBJECTS.items() if re.search(pattern, body)}
    subjects.update(re.findall(r"(?<![a-z_])(symbols|headings|lines|runs)(?![a-z_])", body))
    if len(subjects) > 1:
        return None
    rest = ORIGIN.sub(" ", body).strip()
    dense = rest.replace(" ", "")
    if not TARGET.search(rest) or dense.count("第") != 1 or OTHER_TARGET.search(dense):
        return None
    number = focus.position(rest)
    take = specific(rest)
    if number == 1 and take == "first":
        return 1
    return number if type(take) is int and take == number else None


def prefetch(path, task, **grants):
    """Use only on host-authorized, trusted, unfiltered receipt questions."""
    return receipt.fetch(path, specific(task), subject=task, **grants)
