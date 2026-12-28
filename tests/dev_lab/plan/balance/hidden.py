import unittest
from types import SimpleNamespace

from controlled import balanced
import mixed_host
import prompt_order


def tasks(count):
    return [{"block": i // 2, "kind": "topic-" + str(i % 2)} for i in range(count)]


def schedule_for(orders, alternate=None, sequence=None):
    arms = tuple("arm-" + str(11 + 3 * i) for i in range(len(orders)))

    def schedule(items, order, mirror):
        table = alternate if mirror and alternate is not None else orders
        for i in sequence if sequence is not None else range(len(items)):
            for pos in table[order - 1]:
                yield items[i], arms[(pos + i) % len(arms)]

    return SimpleNamespace(ARMS=arms, schedule=schedule)


VALID = ((0, 1, 3, 2), (1, 2, 0, 3), (2, 3, 1, 0), (3, 0, 2, 1))
POOLED_ONLY = ((0, 1, 3, 2), (1, 0, 2, 3), (2, 3, 1, 0), (3, 2, 0, 1))


class NeighborChecks(unittest.TestCase):
    def test_per_question_both_mirrors(self):
        for normal, reflected in ((VALID, POOLED_ONLY), (POOLED_ONLY, VALID)):
            with self.subTest(normal=normal), self.assertRaises(AssertionError):
                balanced(schedule_for(normal, reflected), tasks(8))

    def test_neighbors_do_not_span_question_boundaries(self):
        # Some questions end on the arm that starts the next one.
        suite = schedule_for(VALID, sequence=(0, 2, 1, 3))
        balanced(suite, tasks(4))

    def test_existing_schedules(self):
        balanced(mixed_host, tasks(8))
        balanced(prompt_order, tasks(6))

    def test_non_four_arm_schedule_need_not_cover_all_pairs(self):
        cyclic = ((0, 1, 2), (1, 2, 0), (2, 0, 1))
        balanced(schedule_for(cyclic), tasks(6))

    def test_consecutive_identical_arms_are_invalid_even_with_three_arms(self):
        repeated = ((0, 0, 2), (1, 1, 0), (2, 2, 1))
        with self.assertRaises(AssertionError):
            balanced(schedule_for(repeated), tasks(6))

    def test_position_check_is_still_required(self):
        with self.assertRaises(AssertionError):
            balanced(schedule_for(((0, 1), (0, 1))), tasks(4))


if __name__ == "__main__":
    unittest.main()
