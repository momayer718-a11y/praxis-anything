"""Test whether automatic selection survives a stronger planning prompt.

Both arms retain the same tools, parser, native call limits and scorer.
Only the host's instructions at the two decision points change.
"""

from types import SimpleNamespace

import fair_host


EXAMPLE = '文件已绑定，请勿添加文件名或路径。按原题取证的请求示例：{"op":"focus"}。'
REMINDER = "证据足够时只给出原题要求的 JSON 对象，不写解释或代码块。证据不足且有余额时先查询。"
MODES = ("plain", "example", "reminder")


def comparison(mode, independent=False):
    if mode not in MODES:
        raise ValueError("unknown guidance")
    if not independent and mode == "plain":
        return fair_host

    class Guided(fair_host.Comparison):
        def start(self, messages, has_evidence, path=None):
            super().start(messages, has_evidence, path)
            if mode != "plain" and not has_evidence and self.meter.remaining > 0:
                messages[-1]["content"] += EXAMPLE

        def present(self, receipt):
            text = super().present(receipt)
            if mode == "reminder" and text is not None and receipt.get("complete") is True:
                return text + "\n" + REMINDER
            return text

    name = "independent" if independent else "fair"
    return SimpleNamespace(
        __name__=f"{mode}_{name}_host",
        independent=independent,
        scoring=fair_host,
        ARMS=fair_host.ARMS,
        schedule=fair_host.schedule,
        Comparison=Guided,
    )
