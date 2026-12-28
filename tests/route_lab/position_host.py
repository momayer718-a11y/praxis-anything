"""Four policies with the same two-read limit and a shared position operation."""

import json

from mixed_host import ARMS, GRANTS, Comparison as Base, schedule
import route_position as selector

__all__ = ["ARMS", "Comparison", "schedule"]
ALLOWED = {**GRANTS, "allow_middle": True}


class Comparison(Base):
    def __init__(self, arm):
        super().__init__(arm)
        self.operations = []

    @property
    def left(self):
        return 2 - len(self.operations)

    def menu(self, path, goal):
        return super().menu(path, goal) + (
            ' 还可用 "middle" 取奇数个条目中的正中项。预取和后续操作合计最多读取两次。'
        )

    def start(self, messages, has_evidence, path=None):
        if not has_evidence:
            large = "文件超过4096字节，read 超限。" if path.stat().st_size > 4096 else ""
            messages.append(
                {
                    "role": "user",
                    "content": f"{large}尚无可用证据。还可读取{self.left}次。请只输出工具请求 JSON。",
                }
            )

    def present(self, receipt):
        visible = super().present(receipt)
        if visible is None:
            return None
        return f"{visible}\n本地读取剩余 {self.left} 次。"

    def invoke(self, binary, path, mode, value):
        if self.left <= 0:
            return {"error": "budget_exhausted"}
        if mode == "--hint":
            if self.arm == "manual" or self.selection is not None or self.operations:
                raise ValueError("unexpected prefetch")
            if self.arm == "fixed":
                take = "both"
            elif self.arm == "prior":
                take = selector.receipt.select(value)
            else:
                take = selector.select(value)
            subject = "" if self.arm == "fixed" else value
        elif mode == "--query":
            request = json.loads(value)
            if request.get("op") != "pick":
                self.operations.append({"mode": mode, "query": value})
                return self.base.invoke(binary, path, mode, value)
            if set(request) != {"op", "take"} or not selector.receipt.valid(
                request["take"], allow_middle=True
            ):
                return {"error": "invalid_selector"}
            take, subject = request["take"], ""
        else:
            raise ValueError("invalid operation")
        # The experiment grants a stable local document and all four scopes.
        # A grammar miss has made no read, so the full planning budget remains.
        if take is not None:
            self.operations.append({"mode": mode, "take": take})
        result, trace = selector.receipt.fetch(path, take, subject=subject, **ALLOWED)
        if mode == "--hint":
            self.selection = {"take": take, **trace}
        elif not result.get("complete"):
            return {"error": trace["status"]}
        return result
