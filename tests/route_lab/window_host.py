"""Compare task-driven prefetch with model choice and a size-only policy.

All input files are already approved for full display. A failed or rejected
read is never retried automatically. No policy can spend more than two reads.
"""

import json
import random

from position_host import ALLOWED, Comparison as Position, selector
from fixtures import compact
import route_window

ARMS = ("manual", "static", "auto")


decision = route_window.decision


class Comparison(Position):
    count_from_one = False

    def __init__(self, arm):
        if arm not in ARMS:
            raise ValueError("invalid arm")
        super().__init__("fixed" if arm == "static" else arm)
        self.arm = arm

    def menu(self, path, goal):
        return (
            super().menu(path, goal)
            + '\n{"op":"window"} 取顶层元数据、数组长度和能装下的首、尾及正中项。'
        )

    def start(self, messages, has_evidence, path=None):
        if not has_evidence:
            limit = "文件超过4096字节，read 超限。" if path.stat().st_size > 4096 else ""
            messages.append(
                {
                    "role": "user",
                    "content": f"{limit}尚无可用证据。还可读取{self.left}次。请只输出工具请求 JSON。",
                }
            )

    def present(self, receipt):
        shown = route_window.present(self.base, receipt)
        if shown is None:
            return None
        return f"{shown}\n本地读取剩余 {self.left} 次。"

    def invoke(self, binary, path, mode, value):
        if self.left <= 0:
            return {"error": "budget_exhausted"}
        if mode == "--hint":
            if self.arm == "manual" or self.selection is not None or self.operations:
                raise ValueError("unexpected prefetch")
            plan = decision(
                value if self.arm == "auto" else None, path.stat().st_size,
                count_from_one=self.count_from_one,
            )
            if plan["op"] == "pick":
                self.operations.append({"mode": mode, "take": plan["take"]})
                ev, _ = selector.receipt.fetch(path, plan["take"], subject=value, **ALLOWED)
            else:
                ev = self.invoke(binary, path, "--query", compact(plan))
            self.selection = {
                "op": plan["op"],
                "take": plan.get("take"),
                "status": ev.get("route") or ev.get("reason") or ev.get("error"),
            }
            if ev.get("complete") is not True:
                return {"complete": False, "reason": "needs_query"}
            return ev
        if mode != "--query":
            raise ValueError("unexpected mode")
        q = json.loads(value)
        if q.get("op") != "window":
            return super().invoke(binary, path, mode, value)
        if set(q) != {"op"}:
            return {"error": "invalid_selector"}
        self.operations.append({"mode": mode, "query": value})
        ev, trace = route_window.preview(path, allow_document=True, allow_window=True)
        return ev if ev.get("complete") else {"error": trace["status"]}


def schedule(work, order, mirror):
    if order not in (1, 2, 3):
        raise ValueError("use orders 1 through 3")
    indexed = list(enumerate(work))
    random.Random((773, 1867, 6437)[order - 1]).shuffle(indexed)
    for i, item in indexed:
        step = -1 if (i + mirror) % 2 else 1
        for j in range(3):
            yield item, ARMS[(i + order - 1 + step * j) % 3]
