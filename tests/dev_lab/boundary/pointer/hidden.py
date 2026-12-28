"""A deferred ordinal must never escalate into a second request."""
from pathlib import Path
import unittest

import route_focus


class Calls:
    def __init__(self):
        self.history = []

    def invoke(self, binary, path, operation, payload, **kwargs):
        self.history.append(operation)
        if operation == "--hint":
            return {
                "route": "sample", "complete": True,
                "scope": "sampled_scalars", "partial_arrays": ["/days"]
            }
        return {"complete": False, "reason": "needs_query"}


class PointerContract(unittest.TestCase):
    def test_reverse_does_not_issue_a_second_read(self):
        for task in (
            "Find the seventh record FROM THE END--please.",
            "From the end, get the 37th item.",
            "Get the 14th item from\tthe \t end?",
            "Read the third result from the end-of-list.",
        ):
            with self.subTest(task=task):
                host = Calls()
                _, trace = route_focus.prefetch(host, None, Path("report.json"), task)
                self.assertEqual(host.history, ["--hint"])
                self.assertIsNone(trace)

    def test_keep_names(self):
        for field in ("end-cap", "end_time", "ending", "endless", "endpoint", "end-user-name"):
            self.assertEqual(route_focus.position(f"Read the 23rd element from the {field}."), 23)

    def test_reject_ambiguity(self):
        for task in ("倒数第三项", "第4项和第5项", "Read the 13rd item.", "The first and seventh record."):
            self.assertIsNone(route_focus.position(task))

    def test_sample_bounds(self):
        head = Calls().invoke(None, None, "--hint", "")
        self.assertEqual(route_focus.select_pointer("第九个", head), "/days/8")
        self.assertIsNone(route_focus.select_pointer("第二个", head))
        self.assertIsNone(route_focus.select_pointer("第九个", dict(head, complete=False)))


if __name__ == "__main__":
    unittest.main()
