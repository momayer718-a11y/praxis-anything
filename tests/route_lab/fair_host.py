"""Separate the effect of prefetch from the availability of an automatic lookup."""

import json
import random

from fixtures import compact
from engineering import covers
from overview_study import score
from sample_study import engine
from route_focus import prefetch

ARMS = ("manual", "auto")


class Meter:
    """Charge every native invocation, including failed probes and ordinal reads."""

    def __init__(self):
        self.base = engine("auto")
        self.calls = []

    @property
    def remaining(self):
        return 2 - len(self.calls)

    def invoke(self, binary, path, mode, value, *, max_output_bytes=None):
        if self.remaining <= 0:
            raise RuntimeError("native budget exhausted")
        ev = self.base.invoke(binary, path, mode, value, max_output_bytes=max_output_bytes)
        self.calls.append(
            {
                "mode": mode,
                "query": value if mode == "--query" else None,
                "cap": 4096 if max_output_bytes is None else max_output_bytes,
                "route": ev.get("route") or ev.get("reason") or ev.get("error"),
            }
        )
        return ev


class Comparison:
    """Same model menu, two native invocations and three model turns in both arms."""

    explicit_stages = True

    def __init__(self, arm):
        if arm not in ARMS:
            raise ValueError("unsupported policy")
        self.arm = arm
        self.meter = Meter()
        self.goal = None
        self.events = []

    def menu(self, path, goal):
        self.goal = goal
        return self.meter.base.menu(path, goal) + (
            '\n{"op":"focus"} 按原题自动选取证据，可精确查询、整读、取样或按序号定位。'
            "每题最多两次本地操作，focus 消耗一次，必要且有余额时再用一次定位。"
            "其他查询各用一次。"
        )

    def start(self, messages, has_evidence, path=None):
        if not has_evidence:
            left = self.meter.remaining
            if not left:
                messages.append(
                    {
                        "role": "user",
                        "content": "尚无可用证据。读取次数已用完，不能继续查询。请返回空对象 {}。",
                    }
                )
                return
            limit = "文件大于4096字节，read 超限。" if path.stat().st_size > 4096 else ""
            messages.append(
                {
                    "role": "user",
                    "content": f"{limit}尚无可用证据。还可用{left}次本地操作。请只输出工具请求 JSON。",
                }
            )

    def invoke(self, binary, path, mode, value):
        if mode not in ("--hint", "--query") or self.goal is None:
            raise ValueError("missing goal or unknown mode")
        automatic = mode == "--hint" or json.loads(value) == {"op": "focus"}
        if mode == "--hint" and (self.arm != "auto" or self.events or value != self.goal):
            raise ValueError("unexpected prefetch")
        before = self.meter.remaining
        if not before:
            ev = {"error": "budget_exhausted"}
        elif not automatic:
            ev = self.meter.invoke(binary, path, mode, value)
        elif before == 1:
            ev = self.meter.invoke(binary, path, "--hint", self.goal)
        else:
            ev, _ = prefetch(self.meter, binary, path, self.goal)
        left = self.meter.remaining
        self.events.append({"focus": automatic, "charged": before - left, "left": left})
        return ev

    def present(self, receipt):
        shown = self.meter.base.present(receipt)
        if shown is None:
            if len(self.events) == 1 and self.arm == "auto":
                return None
            shown = "尚无可用证据。"
        return f"{shown}\n本地操作剩余 {self.meter.remaining} 次。"

    def unwrap(self, text):
        return self.meter.base.unwrap(text)


def relation_shown(item, calls):
    """Check the five position or kind obligations beyond raw path coverage."""
    if item.get("block") == 2 and item.get("kind") == "declaration":
        symbols = json.loads(item["raw"])["symbols"]
        first = next(i for i, symbol in enumerate(symbols) if symbol["kind"] == "fn")
        return covers([f"/symbols/{i}/kind" for i in range(first + 1)], calls, item["raw"])
    if item.get("block") != 4 or item.get("kind") not in (
        "mcp-last",
        "process-tail",
        "mcp-range",
        "diff-final",
    ):
        return True
    doc = json.loads(item["raw"])
    name = item["proof"][0].split("/")[1]
    n = len(doc[name])
    assert any(ptr.startswith(f"/{name}/{n - 1}/") for ptr in item["proof"])
    if covers(["/" + name], calls, item["raw"]):
        return True
    # Together with the already verified last value, a confirmed missing
    # adjacent index establishes the boundary. Other errors cannot do so.
    return any(
        a["mode"] == "--query"
        and a["result"] == {"terminal": True, "error": "missing_field"}
        and json.loads(a["query"]) == {"op": "json", "fields": [f"/{name}/{n}"]}
        for a in calls
    )


def evaluate(item, row):
    # A planner-requested focus is the same original-task hint as a prefetch.
    calls = [
        dict(a, mode="--hint", query=None) if a["query"] == compact({"op": "focus"}) else a
        for a in row["actions"]
    ]
    if isinstance(item["proof"], dict) and "first" in item["proof"]:
        # A narrower literal can hit the right line by accident while
        # skipping an earlier occurrence of the user's requested text.
        calls = [
            c
            for c in calls
            if c["mode"] == "--hint"
            or c["result"].get("route") != "first"
            or json.loads(c["query"]).get("literal") == item["proof"]["first"]
        ]
    result = score(dict(row, actions=calls), item)
    result["path_passed"] = result["passed"]
    if result["proof"] and not relation_shown(item, calls):
        result.update(proof=False, passed=False, strict_passed=False)
    return result


def schedule(work, order, mirror):
    if order not in (1, 2):
        raise ValueError("two balanced orders are required")
    tasks = list(enumerate(work))
    random.Random((2143, 6793)[order - 1]).shuffle(tasks)
    for index, item in tasks:
        start = (index + order - 1 + int(mirror)) % 2
        yield item, ARMS[start]
        yield item, ARMS[1 - start]
