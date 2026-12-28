"""Regression tests for damaged pairs and charging joint sessions exactly once."""

import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import trial_book as book
import trial_pairs as pairs
import trial_workload as workload


def small(study, bank, model=book.ASTRA, order=1):
    return next(run for run in book.design() if run.key == (study, bank, model, order))


def example(spec):
    """Independent toy schedule. All rows are synthetic and in memory."""
    n = spec.size
    if spec.joint:
        order = []
        for start in range(0, n, 3):
            names = [f"q{j}" for j in range(start, start + 3)]
            group = [(arm, [k]) for arm in spec.arms if arm in book.SINGLES for k in names]
            group += [(arm, names) for arm in spec.arms if arm not in book.SINGLES]
            order.extend(group if spec.order == 1 else reversed(group))
    else:
        arms = spec.arms if spec.order == 1 else spec.arms[::-1]
        if spec.study == "strict" or (spec.study == "copy" and spec.bank == "confirmation"):
            pattern = ("0132", "1203", "2310", "3021")[spec.order - 1]
            arms = [spec.arms[int(i)] for i in pattern]
        if spec.study in ("source", "guard"):
            offset = spec.order - 1
            arms = spec.arms[offset:] + spec.arms[:offset]
        names = [f"1-q{i}" for i in range(n)]
        if spec.bank == "symbols":
            names[0] = "lookup-streams"
        order = [(a, [name]) for name in names for a in arms]
    out = []
    for i, (arm, names) in enumerate(order, 1):
        row = dict.fromkeys(book.COLS, "0")
        row.update(zip(book.COLS[:4], map(str, spec.key), strict=True))
        row.update(
            step=str(i),
            arm=arm,
            cases="|".join(names),
            input="100",
            output="20",
            reads=str(len(names)),
            events="1",
            wall_us="1000000",
            source_match="-",
        )
        for k in ("bare", "correct", "evidence", "passed"):
            row[k] = "1" * len(names)
        out.append(row)
    return out


class Trials(unittest.TestCase):
    def test_new_set_budget(self):
        rows = [r for run in book.design() for r in example(run)]
        out = workload.scenarios(book.check(rows))
        self.assertEqual(len(out), 4)
        pair = out["model_size_to_grouped"]
        self.assertEqual(pair["banks"], {"mixed": 36, "unseen": 18, "confirmation": 36})
        self.assertEqual(pair["questions"], 36)
        self.assertEqual(pair["baseline"]["sessions"], 90)
        self.assertEqual(pair["candidate"]["sessions"], 66)
        self.assertEqual(pair["paired_success"], 90)
        self.assertEqual(pair["baseline"]["tokens"], 90 * 120)
        self.assertEqual(pair["candidate"]["tokens"], 66 * 120)
        self.assertAlmostEqual(pair["saved"]["seconds"], 100 * 24 / 90)
        self.assertAlmostEqual(pair["one_per_question"]["saved"]["tokens"], 100 / 3)
        self.assertEqual(out["whole_task_to_separate"]["saved"]["seconds"], 0)
        failed = next(
            r
            for r in rows
            if r["study"] == "packets" and r["bank"] == "confirmation" and r["arm"] == "task"
        )
        failed.update(correct="101", passed="101")
        results = workload.compare(book.check(rows), "model_size", "grouped")
        self.assertEqual(
            results["losses"],
            [("confirmation", int(failed["order"]), failed["cases"].split("|")[1])],
        )
        self.assertEqual(results["candidate"]["tokens"], 66 * 120)
        rows.remove(failed)
        with self.assertRaises(AssertionError):
            workload.compare(rows, "model_size", "grouped")

    def test_alternate_ledger(self):
        rows = [r for run in book.design() for r in example(run)]
        with tempfile.TemporaryDirectory() as td:
            path = str(Path(td) / "numbers.tsv")
            book.write(rows, Path(path))
            for program, args in (
                (pairs, ["source", book.ASTRA, "model", "auto", "--bank", "mixed"]),
                (workload, []),
            ):
                output = io.StringIO()
                with (
                    patch.object(sys, "argv", ["test", *args, "--ledger", path]),
                    contextlib.redirect_stdout(output),
                ):
                    program.main()
                result = json.loads(output.getvalue())
                if program is workload:
                    result = result["model_size_to_grouped"]
                self.assertEqual(
                    result["candidate"]["tokens"], (36 if program is pairs else 66) * 120
                )

    def test_reused_tokens_require_a_matching_capacity(self):
        first = {"input": 20, "output": 2, "reused": 0, "prefilled": 20}
        second = {"input": 24, "output": 3, "reused": 22, "prefilled": 2}
        self.assertEqual(book.local_reuse([first, second]), 22)
        for override in (
            {"input": 101, "reused": 100, "prefilled": 1},
            {"input": 22, "prefilled": 0},
            {"reused": -1, "prefilled": 25},
            {"input": 24.0},
        ):
            with self.assertRaises(AssertionError):
                book.local_reuse([first, {**second, **override}])
        with self.assertRaises(AssertionError):
            book.local_reuse([second])

    def test_intervals_are_independent_of_run_block_order(self):
        runs = [example(small("source", "engineering", order=i)) for i in (1, 2, 3)]
        for run in runs:
            for r in run:
                if r["arm"] == "task":
                    r["input"] = str(10 + int(r["step"]))
                    if r["cases"] == "1-q0":
                        r.update(passed="0", correct="0")
        # Alter which task appears first without changing treatment order per task.
        runs[2] = runs[2][3:] + runs[2][:3]
        for j, r in enumerate(runs[2], 1):
            r["step"] = str(j)
        a, b = (
            book.check([r for run in order for r in run], complete=False)
            for order in (runs, runs[::-1])
        )
        self.assertEqual(
            pairs.sensitivity(a, "model", "task", 200), pairs.sensitivity(b, "model", "task", 200)
        )
        result = pairs.compare(a, "model", "task")
        self.assertEqual(len(result["losses"]), 3)
        self.assertEqual(result["distinct_lost"], 1)
        self.assertEqual(result["distinct_gained"], 0)

    def test_faster_pairs_skip_ties_and_count_one_report(self):
        rows = example(small("packets", "confirmation"))
        x = pairs.compare(rows, "solo", "task")
        self.assertEqual(
            x["paired_costs"],
            {"units": 6, "fewer_tokens": 6, "faster": 6, "both": 6, "both_all_passed": 6},
        )
        groups = [r for r in rows if r["arm"] == "task"]
        groups[0]["input"] = "340"  # Token tie with three 120-token replies.
        groups[1]["wall_us"] = "3000000"  # Time tie.
        groups[2].update(passed="110", correct="110")
        book.check(rows, complete=False)
        changed = pairs.compare(rows, "solo", "task")
        self.assertEqual(
            changed["paired_costs"],
            {"units": 6, "fewer_tokens": 5, "faster": 5, "both": 4, "both_all_passed": 3},
        )
        reverse = pairs.compare(rows, "task", "solo")
        self.assertEqual(reverse["paired_costs"]["both"], 0)

    def test_separate_single_choice_from_multiple_options(self):
        rows = example(small("copy", "fresh", book.MEDIUM))
        trials = [r for r in rows if r["arm"] == "literal"]
        trials[0].update(choices="1")
        trials[1].update(choices="2", passed="0", correct="0")
        trials[2].update(choices="255")
        trials[3].update(fallback="1")
        book.check(rows, complete=False)
        groups = pairs.by_menu(rows, "task", "literal")
        self.assertEqual(groups["multiple_choices"]["attempts"], 2)
        self.assertEqual(groups["multiple_choices"]["losses"], 1)
        self.assertEqual(groups["one_choice"]["losses"], 0)
        self.assertEqual(groups["one_choice"]["attempts"], 1)
        self.assertEqual(groups["no_menu"]["attempts"], 21)
        self.assertEqual(groups["no_menu"]["candidate_passed"], 21)

    def test_full_design(self):
        rows = [r for run in book.design() for r in example(run)]
        book.check(rows)
        self.assertEqual(len(rows), 4961)
        self.assertEqual(book.stats(rows)["attempts"], 5145)

    def test_greedy_matches_same_order(self):
        greedy = example(small("greedy", "public", book.SMALL, 2))
        first = example(small("object", "public", book.SMALL, 1))
        second = example(small("object", "public", book.SMALL, 2))
        book.check(greedy + first, complete=False)
        book.check(first + second + greedy, complete=False)
        greedy[0]["arm"], greedy[1]["arm"] = greedy[1]["arm"], greedy[0]["arm"]
        book.check(greedy, complete=False)
        with self.assertRaises(AssertionError):
            book.check(greedy + second, complete=False)

    def test_warm_keeps_cold_order(self):
        cold = example(small("packets", "confirmation"))
        warm = example(small("warm", "confirmation"))
        for changed in (warm[3:4] + warm[:3] + warm[4:], warm[4:8] + warm[:4] + warm[8:]):
            rows = [dict(r, step=str(i)) for i, r in enumerate(changed, 1)]
            book.check(rows, complete=False)
            with self.assertRaises(AssertionError):
                book.check(rows + cold, complete=False)

    def test_williams_predecessors(self):
        for study, bank in (("strict", "fresh"), ("copy", "confirmation")):
            with self.subTest(study=study):
                specs = [small(study, bank, book.MEDIUM, i) for i in range(1, 5)]
                runs = [example(spec) for spec in specs]
                book.check(runs[0] + runs[2] + runs[3], complete=False)
                book.check([row for run in runs for row in run], complete=False)
                # Cyclic shifts preserve all four slots but repeat the same four edges.
                for offset, run in enumerate(runs):
                    for i, row in enumerate(run[:4]):
                        row["arm"] = specs[0].arms[(offset + i) % 4]
                with self.assertRaises(AssertionError):
                    book.check([row for run in runs for row in run], complete=False)

    def test_symbols_requires_regression(self):
        rows = example(small("source", "symbols"))
        book.check(rows, complete=False)
        for row in rows[:3]:
            row["cases"] = "extra-new-question"
        with self.assertRaises(AssertionError):
            book.check(rows, complete=False)

    def test_independent_units(self):
        rows = example(small("packets", "confirmation")) + example(
            small("packets", "confirmation", order=2)
        )
        book.check(rows, complete=False)
        report = pairs.compare(rows, "size_solo", "task")
        self.assertEqual(report["questions"], 18)
        self.assertEqual(report["paired_success"], 36)
        self.assertEqual(report["baseline"]["sessions"], 36)
        self.assertEqual(report["candidate"]["sessions"], 12)
        self.assertAlmostEqual(report["saved"]["seconds"], 100 * 2 / 3)
        self.assertEqual(report["baseline"]["delivery"]["mean_last_reply_s"], 3)
        self.assertEqual(report["baseline"]["delivery"]["mean_reply_per_question_s"], 2)
        self.assertEqual(report["candidate"]["delivery"]["mean_last_reply_s"], 1)
        for order in ("1", "2"):
            same_order = [r for r in rows if r["order"] == order]
            individual = pairs.compare(same_order, "size_solo", "solo")
            self.assertEqual(individual["baseline"]["delivery"]["reports"], 6)
            self.assertEqual(individual["saved"]["seconds"], 0)
        for left, right in (("solo", "task"), ("size_solo", "solo"), ("size", "task")):
            repeated = pairs.per_order(rows, left, right)
            self.assertEqual([t["order"] for t in repeated], [1, 2])
            for result in repeated:
                self.assertEqual(result["questions"], 18)
                self.assertEqual(result["losses"], 0)
                self.assertAlmostEqual(
                    result["saved"]["seconds"], 100 * 2 / 3 if left == "solo" else 0
                )
        res = pairs.sensitivity(rows, "solo", "task", draws=80)
        self.assertEqual(res["clusters"], 6)
        self.assertAlmostEqual(res["tokens"]["resampled"][0], 100 * 2 / 3)
        with self.assertRaises(AssertionError):
            book.check(rows[:-1], complete=False)
        with self.assertRaises(AssertionError):
            book.check(rows + [rows[-1]], complete=False)

    def test_tolerant_recovery_is_separate_from_strict_success(self):
        rows = example(small("greedy", "public", book.SMALL, 2))
        rows += example(small("cue", "public", book.SMALL, 2))
        first = next(x for x in rows if x["arm"] == "auto")
        first.update(bare="0", passed="0")
        book.check(rows, complete=False)
        strict = pairs.compare(pairs.recovery(rows, "strict"), "strict", "lead")
        tolerant = pairs.compare(pairs.recovery(rows, "tolerant"), "tolerant", "lead")
        self.assertEqual(len(strict["gains"]), 1)
        self.assertEqual(len(tolerant["gains"]), 0)
        self.assertEqual(strict["baseline"]["tokens"], tolerant["baseline"]["tokens"])
        self.assertEqual(tolerant["baseline"]["bare"], 23)
        self.assertEqual(first["passed"], "0")
        first["evidence"] = "0"
        failed = pairs.compare(pairs.recovery(rows, "tolerant"), "tolerant", "lead")
        self.assertEqual(len(failed["gains"]), 1)

    def test_thread_lifecycle(self):
        rows = [{"wall_ms": 200, "trace": {"thread_stamp": f"{i:064x}"}} for i in range(2)]
        meta = {
            "startup_ms": 100,
            "shutdown_ms": 5,
            "process_ms": 510,
            "process_exit": 0,
            "threads": 2,
        }
        stamps = set()
        book.check_client(meta, rows, stamps)
        for change in (
            {"process_ms": 490},
            {"startup_ms": -1},
            {"process_ms": float("inf")},
            {"shutdown_ms": True},
            {"process_exit": 1},
            {"threads": 4},
        ):
            with self.assertRaises(AssertionError):
                book.check_client(dict(meta, **change), rows, set())
        with self.assertRaises(AssertionError):
            book.check_client(meta, rows, stamps)
        with self.assertRaises(AssertionError):
            book.check_client(meta, [rows[0], rows[0]], set())

    def test_warm_uses_same_triples(self):
        rows = []
        for i in (1, 2):
            rows += example(small("packets", "confirmation", order=i))
            rows += example(small("warm", "confirmation", order=i))
        book.check(rows, complete=False)
        paired = pairs.compare([r for r in rows if r["study"] == "warm"], "solo", "task")
        self.assertEqual(paired["candidate"]["sessions"], 12)
        self.assertEqual(paired["baseline"]["attempts"], 36)

    def test_packet_integrity(self):
        base = example(small("packets", "transfer"))
        for field, value in [("evidence", "00"), ("passed", "110"), ("cases", "q0|q2|q1")]:
            rows = [r.copy() for r in base]
            rows[3][field] = value
            with self.assertRaises(AssertionError):
                book.check(rows, complete=False)
        base[3].update(bare="101", passed="101")
        with self.assertRaises(AssertionError):
            book.check(base, complete=False)

    def test_local_flags(self):
        for edit in [
            {"reads": "3"},
            {"cached": "1"},
            {"cached": "101", "events": "2"},
            {"cached": "99", "events": "2"},
            {"events": "2", "output": "1"},
            {"reasoning": "2"},
            {"choices": "01"},
            {"abstain": "1"},
            {"choices": "2", "source_match": "0"},
            {"source_match": "1"},
            {"fallback": "1", "choices": "3"},
        ]:
            rows = example(small("copy", "fresh", book.SMALL))
            rows[3].update(edit)
            with self.assertRaises(AssertionError):
                book.check(rows, complete=False)
        first, second = [example(small("copy", "fresh", book.SMALL, i)) for i in (1, 2)]
        book.check(first + second, complete=False)
        for row in second[:4]:
            row["cases"] = "7-q0"
        with self.assertRaises(AssertionError):
            book.check(first + second, complete=False)

    def test_failure_kept(self):
        rows = example(small("source", "engineering"))
        rows[0].update(reads="5", passed="0")
        rows[5].update(bare="0", passed="0")
        book.check(rows, complete=False)
        result = pairs.compare(rows, "model", "task")
        self.assertEqual(result["uplift_pp"], 0)
        self.assertEqual([len(result[k]) for k in ("gains", "losses")], [1, 1])
        self.assertEqual(result["paired_success"], 10)
        self.assertEqual(pairs.per_order(rows, "model", "task")[0]["losses"], 1)
        rows[0]["passed"] = "1"
        with self.assertRaises(AssertionError):
            book.check(rows, complete=False)

    def test_distinguish_cache(self):
        rows = example(small("source", "evaluation"))
        for r in rows:
            if r["arm"] == "model":
                r["cached"] = "90"
            else:
                r["input"] = "40"
        book.check(rows, complete=False)
        delta = pairs.compare(rows, "model", "whole")["saved"]
        self.assertEqual(delta["tokens"], 50)
        self.assertEqual(delta["fresh"], -100)

    def test_unknown_bank(self):
        rows = example(small("source", "engineering"))
        args = [
            "trial_pairs.py",
            "source",
            book.ASTRA,
            "model",
            "task",
            "--bank",
            "engineering",
            "xx",
        ]
        with (
            patch.object(book, "read", return_value=rows),
            patch.object(book, "check", return_value=rows),
            patch.object(sys, "argv", args),
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            pairs.main()

    def test_header(self):
        rows = example(small("source", "validation"))
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "numbers.tsv"
            book.write(rows, dest)
            self.assertEqual(book.read(dest), rows)
            with dest.open("w", encoding="utf-8", newline="") as f:
                csv.writer(f, delimiter="\t").writerow(book.COLS[:-1])
            with self.assertRaises(AssertionError):
                book.read(dest)


if __name__ == "__main__":
    unittest.main()
