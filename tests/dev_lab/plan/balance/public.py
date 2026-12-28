import unittest
from types import SimpleNamespace

from controlled import balanced


class ScheduleChecks(unittest.TestCase):
    def test_positions_can_balance_while_neighbors_repeat(self):
        arms = ("a", "b", "c", "d")
        work = [dict(block=1, kind=i) for i in range(4)]

        def cyclic(items, order, mirror):
            for i, item in enumerate(items):
                for j in range(4):
                    yield item, arms[(i + j + order + int(mirror)) % 4]

        suite = SimpleNamespace(ARMS=arms, schedule=cyclic)
        with self.assertRaises(AssertionError):
            balanced(suite, work)


if __name__ == "__main__":
    unittest.main()
