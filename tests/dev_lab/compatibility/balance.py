"""Repeated question runs can disguise a same-question self-neighbor."""

from types import SimpleNamespace
import unittest

from controlled import balanced


class RepeatedGroup(unittest.TestCase):
    def test_neighboring_groups_with_the_same_question(self):
        work = [dict(block=1, kind="Q"), dict(block=1, kind="R")]
        arms = ("A", "B")

        def schedule(items, order, mirror):
            item = items[order - 1]
            sequence = arms[::-1] if mirror else arms
            # Column counts look balanced. The same question has B followed by B.
            for arm in sequence + sequence[::-1]:
                yield item, arm

        with self.assertRaises(AssertionError):
            balanced(SimpleNamespace(ARMS=arms, schedule=schedule), work)


if __name__ == "__main__":
    unittest.main()
