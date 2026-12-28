class ReviewerExamples(unittest.TestCase):
    def test_totals_also_require_numbers(self):
        row = dict(entries()[0], input=True, output=1, turns=[dict(input=1, output=1)])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "r"
            path.write_text(json.dumps(row))
            with self.assertRaises(AssertionError):
                read_rows(path)

    def test_keep_a_failed_proof_and_report_an_absent_clock(self):
        rows = entries()
        rows[0].update(passed=False, proof=False)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "run"
            path.write_text("".join(json.dumps(r) + "\n" for r in rows))
            self.assertIs(read_rows(path)[0]["passed"], False)
            del rows[1]["tool_ms"]
            path.write_text("".join(json.dumps(r) + "\n" for r in rows))
            with self.assertRaises(AssertionError):
                read_rows(path)
