"""A balanced aggregate can conceal a question key that is absent from one or all orders."""
import unittest
from types import SimpleNamespace

from controlled import balanced


class KeySubstitution(unittest.TestCase):
    def test_untracked_question(self):
        work = [dict(block=1, kind=i) for i in range(4)]
        arms = tuple("ABCD")

        def suite(replaced_orders):
            def schedule(items, order, mirror):
                for i, item in enumerate(items):
                    if order in replaced_orders and i == 3:
                        item = dict(item, kind=17)
                    for offset in (0, 1, 3, 2):
                        yield item, arms[(i + order + (-offset if mirror else offset)) % 4]

            return SimpleNamespace(ARMS=arms, schedule=schedule)

        balanced(suite(()), work)
        # A permanent replacement can appear balanced if keys are inferred
        # from scheduled rows instead of from the requested workload.
        for orders in ((4,), (1, 2, 3, 4)):
            with self.subTest(orders=orders), self.assertRaises(AssertionError):
                balanced(suite(orders), work)


if __name__ == "__main__":
    unittest.main()
