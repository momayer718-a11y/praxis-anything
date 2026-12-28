"""Isolate the placement of the request after an authorized initial lookup.

Keep the system instruction, request, evidence and roles identical. A miss
preserves the original planning conversation, including the remaining budget.
"""

import random
from types import SimpleNamespace

ARMS = ("prior", "auto")


def schedule(work, order, mirror):
    if order not in (1, 2):
        raise ValueError("two orders required")
    entries = list(enumerate(work))
    random.Random((3169, 7333)[order - 1]).shuffle(entries)
    for i, item in entries:
        start = (i + order - 1 + int(mirror)) % 2
        yield item, ARMS[start]
        yield item, ARMS[1 - start]


def comparison(parent):
    class Order(parent.Comparison):
        def __init__(self, arm):
            if arm not in ARMS:
                raise ValueError("invalid comparison")
            super().__init__("auto")
            self.after = arm == "auto"
            self.reordered = False

        def start(self, messages, has_evidence, path=None):
            if self.after and has_evidence:
                if [x["role"] for x in messages] != ["system", "user", "user"]:
                    raise ValueError("unexpected initial message layout")
                # Do not move file text into any higher-priority message.
                messages[1], messages[2] = messages[2], messages[1]
                self.reordered = True
            super().start(messages, has_evidence, path)

    return SimpleNamespace(
        __name__="order_" + parent.__name__,
        original=parent,
        ARMS=ARMS,
        Comparison=Order,
        schedule=schedule,
    )
