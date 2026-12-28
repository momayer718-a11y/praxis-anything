"""Use the unchanged receipt host on a separate set of repository files."""

import fair_host
from window_host import Comparison

__all__ = ["ARMS", "Comparison", "schedule"]
ARMS = ("static", "auto")


def schedule(work, order, mirror):
    for item, arm in fair_host.schedule(work, order, mirror):
        yield item, "static" if arm == "manual" else "auto"
