"""Compare the same optional lookup in model-planned and automatic recovery.

Every arm first spends one native operation on a hint. The last operation is
available under the same scope and menu in menu, guided and auto. The fixed
reference retains the earlier menu without locate. Never expose the question
identifier, generator metadata or reference action to the host.
"""
import json
import random

import defer_host
import fair_host
from fixtures import compact
from route_candidates import MISS, fetch


ARMS = ("fixed", "menu", "guided", "auto")
scoring = fair_host
MENU = '\n{"op":"locate"} 按原题中明确出现的字段名和序号，在大 JSON 文件中查找候选值，消耗一次本地操作。'
GUIDANCE = '大文件按原题字段查找的请求示例：{"op":"locate"}。'
GRANTS = dict(allow_document=True, allow_candidates=True)


class Comparison(defer_host.Comparison):
    def __init__(self, arm):
        if arm not in ARMS:
            raise ValueError("unsupported policy")
        super().__init__("fixed")
        self.condition = arm

    def menu(self, path, goal):
        return super().menu(path, goal) + ("" if self.condition == "fixed" else MENU)

    def start(self, messages, has_evidence, path=None):
        left = self.meter.remaining
        if left == 0:
            if not has_evidence:
                fair_host.Comparison.start(self, messages, False, path)
            return
        super().start(messages, has_evidence, path)
        if not has_evidence and self.condition in ("guided", "auto"):
            messages[-1]["content"] += GUIDANCE

    def _locate(self, binary, path):
        hidden = {}
        ev, query = fetch(binary, path, self.goal, self.initial,
                          remaining=self.meter.remaining, on_withheld=hidden.update, **GRANTS)
        if query is not None:
            self.meter.calls.append(dict(
                mode="--candidates", query=query, cap=1024,
                route=ev.get("route") or ev.get("reason") or ev.get("error"),
                **hidden,
            ))
        return ev

    def invoke(self, binary, path, mode, value):
        if mode == "--hint":
            ev = super().invoke(binary, path, mode, value)
            if self.condition == "auto" and ev == MISS and self.meter.remaining == 1:
                selected = self._locate(binary, path)
                if selected is not None:
                    self.events[-1].update(locate=True, charged=2, left=0)
                    return selected
            return ev
        if mode == "--query" and value == compact({"op": "locate"}) and self.condition != "fixed":
            before = self.meter.remaining
            ev = self._locate(binary, path) if before else None
            left = self.meter.remaining
            self.events.append(dict(focus=False, locate=True, charged=before - left, left=left))
            return ev or {"error": "unavailable" if before else "budget_exhausted"}
        return super().invoke(binary, path, mode, value)


def schedule(work, order, mirror):
    """Rotate all four positions and ordered adjacent pairs per question."""
    if order not in (1, 2, 3, 4):
        raise ValueError("four orders required")
    tasks = list(enumerate(work))
    random.Random((4133, 6389, 7103, 9631)[order - 1]).shuffle(tasks)
    for i, item in tasks:
        start = i + order - 1 + int(mirror)
        for step in (0, 1, 3, 2):
            yield item, ARMS[(start + (-step if mirror else step)) % 4]


def precheck(hosts, binary, path, goal):
    """Compare both ways of requesting the same bounded evidence."""
    menus = {k: h.menu(path, goal) for k, h in hosts.items()}
    assert menus["menu"] == menus["guided"] == menus["auto"] == menus["fixed"] + MENU
    auto = hosts["auto"]
    ev = auto.invoke(binary, path, "--hint", goal)
    manual = hosts["guided"]
    for label in ("fixed", "menu", "guided"):
        host = hosts[label]
        assert host.invoke(binary, path, "--hint", goal) == MISS
        assert host.meter.calls == auto.meter.calls[:1]
    assert len(auto.meter.calls) in (1, 2)
    if len(auto.meter.calls) == 1:
        assert ev == MISS
        first, second = [], []
        manual.start(first, False, path)
        auto.start(second, False, path)
        assert first == second
    else:
        actual = manual.invoke(binary, path, "--query", compact({"op": "locate"}))
        assert manual.meter.calls == auto.meter.calls
        assert compact(actual) == compact(ev)
        if ev.get("complete"):
            assert manual.present(actual) == auto.present(ev)
            doc = json.loads(path.read_text(encoding="utf-8"))
            for ptr, value in ev["fields"].items():
                source = doc
                for part in ptr[1:].split("/"):
                    source = source[int(part)] if isinstance(source, list) else source[part]
                assert compact(source) == compact(value)
    return ev
