"""Post-hoc check of the zero-argument tool instruction on the same 24 inputs."""

import candidate_host
import fair_host
from route_candidates import LOCATE_ARGUMENT_NOTICE


ARMS = ("guided", "auto")
scoring = fair_host


class Comparison(candidate_host.Comparison):
    def __init__(self, arm):
        if arm not in ARMS:
            raise ValueError("use guided or auto")
        super().__init__(arm)

    def start(self, messages, has_evidence, path=None):
        super().start(messages, has_evidence, path)
        if not has_evidence and self.meter.remaining > 0:
            messages[-1]["content"] += LOCATE_ARGUMENT_NOTICE


def precheck(hosts, binary, path, goal):
    # Compare the new planning text and all unchanged requests against
    # the previous four-arm host before taking any timed measurements.
    spare = {a: candidate_host.Comparison(a) for a in ("menu", "fixed")}
    ev = candidate_host.precheck(spare | hosts, binary, path, goal)
    previous = candidate_host.Comparison("guided")
    current = Comparison("guided")
    assert current.menu(path, goal) == previous.menu(path, goal)
    assert current.invoke(binary, path, "--hint", goal) == previous.invoke(binary, path, "--hint", goal)
    assert current.meter.calls == previous.meter.calls
    left, right = [], []
    previous.start(left, False, path)
    current.start(right, False, path)
    assert len(left) == len(right) == 1
    assert right[0] == dict(left[0], content=left[0]["content"] + LOCATE_ARGUMENT_NOTICE)
    return ev


def schedule(work, order, mirror):
    for item, arm in fair_host.schedule(work, order, mirror):
        yield item, "guided" if arm == "manual" else "auto"
