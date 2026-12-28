"""Control for prompts after the first native call returned needs_query."""

import random

import fair_host
import guidance
from route_recovery import notice


ARMS = ("prior", "fixed", "auto")
scoring = fair_host
Base = guidance.comparison("reminder").Comparison


class Comparison(Base):
    def __init__(self, arm):
        if arm not in ARMS:
            raise ValueError("unsupported policy")
        super().__init__("auto")
        self.policy = arm
        self.initial = None

    def invoke(self, binary, path, mode, value):
        receipt = super().invoke(binary, path, mode, value)
        if mode == "--hint":
            self.initial = receipt
        return receipt

    def start(self, messages, has_evidence, path=None):
        if has_evidence or self.policy == "prior":
            return super().start(messages, has_evidence, path)
        cue = notice(
            self.initial, suffix=path.suffix, size=path.stat().st_size,
            remaining=self.meter.remaining,
            allowed={"read", "json"} if path.suffix == ".json" else {"read"},
            specific=self.policy == "auto",
        )
        if cue is None:
            return super().start(messages, has_evidence, path)
        fair_host.Comparison.start(self, messages, has_evidence, path)
        messages[-1]["content"] += cue


def schedule(work, order, mirror):
    if order not in (1, 2, 3):
        raise ValueError("three rotations required")
    indexed = list(enumerate(work))
    random.Random((2539, 6151, 9241)[order - 1]).shuffle(indexed)
    for i, item in indexed:
        step = -1 if (i + mirror) % 2 else 1
        for j in range(3):
            yield item, ARMS[(i + order - 1 + step * j) % 3]
