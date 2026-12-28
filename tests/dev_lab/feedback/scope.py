class ReviewWitness(unittest.TestCase):
    def test_two_named_arrays_conflict_even_when_the_last_matches(self):
        doc, raw = symbols()
        for question in ("取runs和symbols里的第三项", "请读取lines与symbols中的第三项"):
            self.assertIsNone(edge.receipt_array(doc, len(raw), question))
        question = 'Which source lines contain the first symbol? 请返回 JSON {"id":"integer"}'
        self.assertEqual(edge.receipt_array(doc, len(raw), question), "symbols")
