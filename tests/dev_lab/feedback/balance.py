class ScheduleReview(unittest.TestCase):
    def test_a_new_key_cannot_cover_for_a_missing_question(self):
        questions = [dict(block=2, kind=k) for k in range(4)]
        arms = tuple("abcd")

        def schedule(items, order, mirror):
            for i, question in enumerate(items):
                if mirror and order == 2 and i == 0:
                    question = dict(question, block=3)
                for step in (0, 1, 3, 2):
                    yield question, arms[(i + step + order) % 4]

        with self.assertRaises(AssertionError):
            balanced(SimpleNamespace(ARMS=arms, schedule=schedule), questions)
