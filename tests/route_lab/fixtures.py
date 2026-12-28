"""Synthetic tasks. The runner gets a read-only file, a user goal and a typed need.
Only the grader receives the answer. Identical inputs are reused across arms.
"""

import json
import random
from dataclasses import dataclass

KINDS = ("small", "fields", "oversize", "log", "rows", "jsonl", "combined", "invalid", "note")


def compact(o):
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True)
class Case:
    data: bytes
    goal: str
    need: dict
    answer: dict


def case(kind, seed):
    r = random.Random(f"praxis-1/{kind}/{seed}")

    def tag():
        return f"{r.getrandbits(32):08x}"

    ident = tag()
    if kind == "note":
        name = r.choice(["松树", "白云", "海棠", "石桥", "枫叶"])
        note = f"交接单。昨天联系过白桦组，今天已作废。现由{name}组接手，确认编号 {ident}。"
        return Case(
            note.encode(),
            '阅读短交接单，给出当前接手的小组名称（含“组”）和确认编号。返回 {"team":字符串,"id":字符串}。',
            {"op": "read"},
            {"team": name + "组", "id": ident},
        )
    if kind == "log":
        status = f"E{r.randint(1000, 9999)}"
        log = [f"phase={i} WARN cache miss {tag()}" for i in range(r.randint(110, 170))]
        log += [f"ERROR {status} trace={ident}", f"ERROR E9999 trace={tag()}"]
        log += [f"phase={i} retry" for i in range(200)]
        return Case(
            ("\n".join(log) + "\n").encode(),
            '日志里首次出现区分大小写的字面量 "ERROR " 的那行，取错误码及 trace。返回 {"code":字符串,"trace":字符串}。',
            dict(op="first", literal="ERROR "),
            dict(code=status, trace=ident),
        )
    if kind in ("fields", "oversize", "small"):
        obj = {"old": {"receipt": tag()}}
        if kind == "oversize":
            obj["history"] = ("historical entry " + tag() + ";") * 55000
        if kind == "fields":
            obj["history"] = [
                dict(seq=i, receipt=tag(), zone=r.choice(["A", "B", "C"]))
                for i in range(r.randint(22, 43))
            ]
        zone = r.choice(["G1", "G2", "T3", "X8"])
        obj["current"] = dict(receipt=ident, zone=zone)
        return Case(
            compact(obj).encode(),
            '读取 JSON 中 /current/receipt 与 /current/zone，忽略旧记录。返回 {"receipt":字符串,"zone":字符串}。',
            dict(op="json", fields=["/current/receipt", "/current/zone"]),
            dict(receipt=ident, zone=zone),
        )
    state = r.choice(["hold", "ready", "retry"])
    size = r.randint(23, 38) if kind == "rows" else r.randint(145, 239)
    states = [r.choice(["ready", "hold", "retry", "done"]) for _ in range(size)]
    rows = [dict(job=i, state=s) for i, s in enumerate(states)]
    answer = {"count": states.count(state)}
    if kind in ("jsonl", "invalid"):
        raw = "\n".join(map(compact, rows)) + "\n"
        if kind == "invalid":
            raw += '{"state":"' + state + '"'
            answer = {"error": "invalid_json"}
        return Case(
            raw.encode(),
            f'逐行检查 JSONL，统计 /state 严格等于 "{state}" 的记录数。若任何行不是合法 JSON，返回 {{"error":"invalid_json"}}，否则返回 {{"count":整数}}。',
            dict(op="jsonl_count", pointer="/state", equals=state),
            answer,
        )
    obj = {"rows": rows}
    need = {"op": "json", "count": dict(array="/rows", pointer="/state", equals=state)}
    goal = f'统计 JSON 的 /rows 数组中 /state 严格等于 "{state}" 的记录数。'
    if kind == "combined":
        obj["latest"] = {"receipt": ident}
        answer["receipt"] = ident
        need["fields"] = ["/latest/receipt"]
        goal += '同时取 /latest/receipt。返回 {"count":整数,"receipt":字符串}。'
    else:
        goal += '返回 {"count":整数}。'
    return Case(compact(obj).encode(), goal, need, answer)
