"""Targeted recheck of all four ordinal requests in the repository set."""

import fair_host
import window_host

ARMS = ("prior", "auto")


class Comparison(window_host.Comparison):
    def __init__(self, arm):
        if arm not in ARMS:
            raise ValueError("expected prior or auto")
        super().__init__("auto")
        self.count_from_one = arm == "auto"


def schedule(work, order, mirror):
    for item, arm in fair_host.schedule(work, order, mirror):
        yield item, "prior" if arm == "manual" else "auto"
