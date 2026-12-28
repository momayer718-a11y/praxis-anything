"""Position-balanced schedules with independently controlled neighbor balance."""
import unittest
from collections import Counter
from types import SimpleNamespace

from controlled import balanced


ARMS = ("north", "west", "east", "south")
WORK = [dict(block=block, kind=kind) for block in (1, 2) for kind in ("x", "y")]


def four_orders(bad_directions=()):
    def schedule(items, order, mirror):
        # Questions move between orders. In the first order, the last arm of
        # question 0 is also the first arm of question 2, across the boundary.
        visit = (0, 2, 1, 3)
        shift = order - 1
        for i in visit[shift:] + visit[:shift]:
            for step in (0, 1, 3, 2):
                if mirror in bad_directions:
                    offset = step ^ shift
                else:
                    offset = shift + (-step if mirror else step)
                yield items[i], ARMS[(i + offset + int(mirror)) % 4]

    return SimpleNamespace(ARMS=ARMS, schedule=schedule)


def cyclic(n, steps):
    arms = tuple("ABCDE"[:n])

    def schedule(items, order, mirror):
        for i, item in enumerate(items):
            for step in steps:
                yield item, arms[(i + order + (-step if mirror else step)) % n]

    return SimpleNamespace(ARMS=arms, schedule=schedule)


class NeighborBalance(unittest.TestCase):
    def test_question_keys_and_boundaries(self):
        balanced(four_orders(), WORK)

    def test_pooled_counts_can_hide_question_and_direction_bias(self):
        suite = four_orders((False, True))
        # Each question misses directed pairs in one direction, yet both
        # pooling over questions and pooling over directions erase the bias.
        expected = Counter((a, b) for a in ARMS for b in ARMS if a != b)
        by_question = [Counter() for _ in WORK]
        for mirror in (False, True):
            pooled = Counter()
            for i, question in enumerate(WORK):
                pairs = Counter()
                for order in range(1, 5):
                    row = [a for item, a in suite.schedule(WORK, order, mirror) if item is question]
                    pairs.update(zip(row, row[1:]))
                self.assertNotEqual(pairs, expected)
                pooled.update(pairs)
                by_question[i].update(pairs)
            self.assertEqual(pooled, Counter({p: 4 for p in expected}))
        for counts in by_question:
            self.assertEqual(counts, Counter({p: 2 for p in expected}))
        with self.assertRaises(AssertionError):
            balanced(suite, WORK)

    def test_only_one_direction_is_bad(self):
        for mirror in (False, True):
            with self.subTest(mirror=mirror), self.assertRaises(AssertionError):
                balanced(four_orders((mirror,)), WORK)

    def test_undirected_counts_are_insufficient(self):
        # Each column is a permutation, and each unordered pair occurs twice.
        # There are two 0 -> 1 transitions and no 1 -> 0 transition.
        patterns = ((0, 3, 2, 0), (1, 2, 0, 1), (2, 1, 3, 2), (3, 0, 1, 3))

        def schedule(items, order, mirror):
            for i, item in enumerate(items):
                for index in patterns[order - 1]:
                    yield item, ARMS[(index + i + int(mirror)) % 4]

        with self.assertRaises(AssertionError):
            balanced(SimpleNamespace(ARMS=ARMS, schedule=schedule), WORK)

    def test_other_arm_counts_need_no_exhaustive_pairs(self):
        for n in (2, 3, 5):
            with self.subTest(n=n):
                balanced(cyclic(n, range(n)), [dict(block=9, kind=i) for i in range(n)])

    def test_self_neighbor_is_always_invalid(self):
        for steps in ((0, 0, 2), (0, 1, 1)):
            with self.subTest(steps=steps), self.assertRaises(AssertionError):
                balanced(cyclic(3, steps), WORK[:3])

    def test_existing_per_order_position_check(self):
        # Each question still gets all twelve pairs, but every question gets
        # the same first arm in a given order.
        def schedule(items, order, mirror):
            for item in items:
                for step in (0, 1, 3, 2):
                    yield item, ARMS[(order + step + int(mirror)) % 4]

        with self.assertRaises(AssertionError):
            balanced(SimpleNamespace(ARMS=ARMS, schedule=schedule), WORK)


if __name__ == "__main__":
    unittest.main()
