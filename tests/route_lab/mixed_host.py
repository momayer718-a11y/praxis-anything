"""Four balanced policies. All have the same typed requests and answer budget."""

import json
import random

from focus_study import LoggedHost
import route_receipt as receipts

ARMS = ("manual", "fixed", "prior", "auto")
# The benchmark owns the complete input. These grants are not user defaults.
GRANTS = dict(allow_document=True, allow_item=True, allow_pair=True, allow_metadata=True)


class Comparison(LoggedHost):
    def __init__(self, arm):
        if arm not in ARMS:
            raise ValueError("invalid arm")
        super().__init__("auto" if arm == "prior" else "manual")
        self.arm = arm
        self.selection = None

    def menu(self, path, goal):
        return self.base.menu(path, goal) + (
            '\n{"op":"pick","take":"last"} 取有序数组的末项和长度。'
            'take 也可为 "first" 首项、"both" 两端、正整数（从 1 开始的序号），'
            '或 "meta" 仅取顶层元数据。'
        )

    def start(self, messages, has_evidence, path=None):
        if has_evidence:
            return
        n = path.stat().st_size
        limit = f"文件有 {n} 字节，read 超限，请选 pick 或 json。" if n > 4096 else ""
        messages.append(
            dict(role="user", content=limit + "尚无可用证据。请先选一个工具，只输出请求 JSON。")
        )

    def invoke(self, binary, path, mode, value):
        if mode == "--hint":
            if self.arm == "prior":
                return super().invoke(binary, path, mode, value)
            if self.arm == "manual":
                raise ValueError("manual has no initial hint")
            take = "both" if self.arm == "fixed" else receipts.select(value)
            result, trace = receipts.fetch(
                path, take, subject=value if self.arm == "auto" else "", **GRANTS
            )
            self.selection = dict(take=take, **trace)
            return result
        if mode != "--query":
            raise ValueError("invalid operation")
        op = json.loads(value)
        if op.get("op") != "pick":
            return self.base.invoke(binary, path, mode, value)
        if set(op) != {"op", "take"} or not receipts.valid(op["take"]):
            return {"error": "invalid_selector"}
        result, trace = receipts.fetch(path, op["take"], **GRANTS)
        if not result.get("complete"):
            return {"error": trace["status"]}
        return result

    def present(self, receipt):
        return receipts.present(self.base, receipt)


def schedule(work, order, mirror):
    """Balance position and all adjacent treatment pairs with a Williams design."""
    if order not in (1, 2, 3, 4):
        raise ValueError("use orders 1 through 4")
    indexed = list(enumerate(work))
    random.Random((1063, 3697, 5741, 9949)[order - 1]).shuffle(indexed)
    for index, item in indexed:
        start = index + order - 1 + int(mirror)
        for delta in (0, 1, 3, 2):
            yield item, ARMS[(start + (-delta if mirror else delta)) % 4]
