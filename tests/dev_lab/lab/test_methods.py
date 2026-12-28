"""Offline design, decision and measurement tests. No live requests or sandbox needed."""

import copy
import json
from types import SimpleNamespace
import unittest

import analyze
import challenge
import boundary
import evidence
import fallback
import first_read
import gate
import isolated
import prospective
import prospective_repair
import paired_costs
import recovery
import review
import overview
import route_development
import route_reproducer
import study
import spot_checks
import transfer
import workbench


class Assignments(unittest.TestCase):
    def test_two_orders_of_every_pair(self):
        for cases, make in (
            (study.CASES, study.schedule),
            (transfer.CASES, transfer.schedule),
            (prospective.CASES, prospective.schedule),
            (boundary.CASES, boundary.schedule),
        ):
            design = make()
            self.assertEqual(design, make())
            self.assertEqual(list(range(1, len(design) + 1)), [j["pair"] for j in design])
            for model in study.MODELS:
                for case in cases:
                    jobs = [j for j in design if j["model"] == model and j["case"] == case]
                    self.assertEqual([1, 2], [j["round"] for j in jobs])
                    self.assertEqual(jobs[0]["arms"], jobs[1]["arms"][::-1])
                    self.assertCountEqual(jobs[0]["arms"], ["auto", "manual"])
            for r in (1, 2):
                for b in range(1, len(cases) + 1):
                    matches = [j["model"] for j in design if j["round"] == r and j["block"] == b]
                    self.assertCountEqual(matches, study.MODELS)


class ReviewCounterexamples(unittest.TestCase):
    def test_repeated_question_orders_cannot_be_logged(self):
        """Two reviewer examples pass column checks but reuse a run key."""
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from summary import read_rows
        from test_measurement import row

        designs = [
            ("AB", ("PQPQ", "RSRS"), ("AB", "AB", "BA", "BA"), 4),
            ("ABC", ("XYX", "YZY", "ZXZ"), ("ABC", "CAB", "BCA"), 6),
        ]
        with TemporaryDirectory() as root:
            path = Path(root, "order.jsonl")
            for arms, orders, sequences, unique in designs:
                for i, names in enumerate(orders, 1):
                    for mirror in (False, True):
                        entries = [
                            dict(row(q, arm, True, 40, 5), seed=1, order=i, mirror=mirror)
                            for q, seq in zip(names, sequences)
                            for arm in (seq[::-1] if mirror else seq)
                        ]
                        keys = {(r["kind"], r["seed"], r["arm"]) for r in entries}
                        self.assertEqual(len(keys), unique)
                        self.assertEqual(len(entries), len(names) * len(arms))
                        lines = [json.dumps(r) + "\n" for r in entries]
                        path.write_text("".join(lines[:unique]))
                        self.assertEqual(len(read_rows(path)), unique)
                        path.write_text("".join(lines))
                        with self.assertRaises(AssertionError) as error:
                            read_rows(path)
                        repeat = entries[unique]
                        self.assertEqual(error.exception.args, ((repeat["kind"], 1, repeat["arm"]),))


class CostDistribution(unittest.TestCase):
    def test_exact_rank_and_strict_pair_intersection(self):
        pairs = [
            dict(mc=dict(tokens=x, us=x * 1000), ac=dict(tokens=5, us=2000))
            for x in range(1, 11)
        ]
        report = paired_costs.describe(pairs)
        self.assertEqual(report["tokens"]["manual_p90"], 9)
        self.assertEqual(report["us"]["auto_p90"], 2000)
        self.assertEqual(report["tokens"]["paired_median_delta"], -0.5)
        self.assertEqual(report["fewer_tokens"], 5)
        self.assertEqual(report["faster"], 8)
        self.assertEqual(report["both_lower"], 5)
        self.assertEqual(report["neither_lower"], 2)

    def test_no_matching_success_has_no_savings_estimate(self):
        self.assertEqual(paired_costs.describe([]), {"pairs": 0})

    def test_distinct_metrics_need_same_pair(self):
        pairs = [
            dict(mc=dict(tokens=2, us=2), ac=dict(tokens=1, us=3)),
            dict(mc=dict(tokens=2, us=2), ac=dict(tokens=3, us=1)),
        ]
        self.assertEqual(paired_costs.describe(pairs)["both_lower"], 0)


    def test_ledger_keeps_losses_and_repair_costs(self):
        rows, _, _ = example()
        rows[1].update(usage=[[20, 5, 1, 0, 0]], total_tokens=21, version="8" * 64)
        later = [dict(r, case="another") for r in reversed(rows)]
        later[1].update(accepted=False)
        flag = {("test", "8" * 64)}
        original = copy.deepcopy(rows)
        data = paired_costs.ledger([(rows, flag), (later, set())])
        self.assertEqual(data["overall"]["loss"], [1])
        self.assertEqual(data["overall"]["gain"], [2])
        self.assertEqual(data["charged"]["tokens"]["auto"], 42)
        self.assertEqual(data["joint"]["pairs"], 0)
        self.assertEqual(rows, original)

    def test_ledger_preserves_reversed_round_and_model(self):
        rows, _, _ = example()
        first = [dict(r, round=1, model="example-a") for r in rows]
        second = [dict(r, pair=2, round=2, model="example-a") for r in reversed(rows)]
        other = [dict(r, pair=3, round=1, model="example-b") for r in rows]
        second[0]["accepted"] = False
        result = paired_costs.ledger([(first + second + other, set())])
        cells = result["model_round"]
        self.assertEqual(set(cells), {"example-a/1", "example-a/2", "example-b/1"})
        self.assertEqual(cells["example-a/1"]["both"], 1)
        self.assertEqual(cells["example-a/2"]["loss"], [2])
        self.assertEqual(cells["example-b/1"]["both"], 1)
        self.assertEqual(result["model"]["example-a"]["both"], 1)
        self.assertEqual(result["round"]["1"]["both"], 2)
        for key in ("tokens", "us"):
            for arm in ("manual", "auto"):
                subtotal = sum(v[arm][key] for v in cells.values())
                self.assertEqual(subtotal, result["overall"][arm][key])

    def test_later_checks_can_change_restart_and_keep_both_costs(self):
        rows, _, _ = example()
        checked = [rows[0], dict(rows[1], accepted=False)]
        groups = [(rows, checked, set())]
        early = paired_costs.fallback_costs(groups, False)
        full = paired_costs.fallback_costs(groups, True)
        self.assertEqual(early["overall"]["loss"], [1])
        self.assertEqual(full["overall"]["loss"], [])
        self.assertEqual(full["restarts"], 1)
        self.assertEqual(full["overall"]["auto"]["us"], 100)
        self.assertEqual(full["overall"]["auto"]["tokens"], 20)

    def test_abstention_reuses_control_with_a_selection_charge(self):
        rows, _, _ = example()
        rows[1].update(route="discover", accepted=False)
        result = paired_costs.fallback_costs([(rows, rows, set())], True)
        self.assertEqual(result["skips"], 1)
        self.assertEqual(result["restarts"], 0)
        self.assertEqual(result["overall"]["auto"]["us"], 55)
        self.assertEqual(result["overall"]["auto"]["tokens"], 10)
        self.assertEqual(result["overall"]["auto"]["accepted"], 1)

    def test_ledger_rejects_duplicates_or_missing_charges(self):
        rows, _, _ = example()
        with self.assertRaises(ValueError):
            paired_costs.ledger([(rows, set()), (rows, set())])
        with self.assertRaises(ValueError):
            paired_costs.ledger([(rows + rows, set())])
        rows[0]["total_tokens"] += 1
        with self.assertRaises(ValueError):
            paired_costs.ledger([(rows, set())])


class ProspectiveHost(unittest.TestCase):
    def test_literal_edit_to_existing_regex(self):
        old = 'import re\nNAME = re.compile(r"[A-Z]+")\n'
        new = old.replace("[A-Z]", "_*[A-Z]")
        self.assertIsNotNone(workbench.safety("x.py", old, new))
        self.assertIsNone(prospective.guard("x.py", old, new))
        for extra in (
            "import sys",
            "other = re.compile('z')",
            "compile('x', 'f', 'exec')",
        ):
            self.assertIsNotNone(prospective.guard("x.py", old, new + extra + "\n"))

    def test_dynamic_pattern_changes_stay_outside_the_exception(self):
        old = 'import re\nNAME = re.compile("literal")\n'
        for value in ("name", 'open("name").read()', 'f"{name}"'):
            self.assertIsNotNone(prospective.guard("x.py", old, old.replace('"literal"', value)))

    def test_selective_host_is_scoped(self):
        default = workbench.select, workbench.safety
        policy = {"by_feature": {name: "discover" for name in gate.BUCKETS}}
        sources = {"m.py": "def target():\n    return 1\n"}
        self.assertTrue(workbench.select("m.target", sources)["blocks"])
        with prospective.host(policy):
            self.assertFalse(workbench.select("m.target", sources)["blocks"])
            self.assertIs(workbench.safety, prospective.guard)
        self.assertEqual(default, (workbench.select, workbench.safety))


class SupplementaryRepair(unittest.TestCase):
    def setUp(self):
        self.task = SimpleNamespace(
            original_issue="m.target",
            issue="m.target\nReview note: another.helper is an example only.",
            sources={"m.py": "def target():\n    return 'old'\n"},
            previous={"m.py": "def target():\n    return 'actual edit'\n"},
            tests={"public.py": "test suite", "hidden.py": "hidden example"},
            test_names=("public.py", "hidden.py"),
        )

    def test_current_code_without_hidden_cases(self):
        settings = {"by_feature": {k: "prefetch" for k in gate.BUCKETS}}
        with prospective.host(settings):
            auto = prospective_repair.Repair(self.task, "auto")
            other = prospective_repair.Repair(self.task, "manual")
        self.assertEqual(auto.changes, self.task.previous)
        self.assertEqual(other.changes, auto.changes)
        self.assertFalse(other.inspected)
        self.assertEqual(auto.inspected, {"m.py"})
        self.assertIn("actual edit", auto.prompt())
        self.assertNotIn("actual edit", other.prompt())
        self.assertIn("actual edit", other.read("m.py"))
        for agent in (auto, other):
            self.assertIn("Review note", agent.prompt())
            self.assertNotIn("hidden example", agent.prompt())
            self.assertNotIn("return 'old'", agent.prompt())

    def test_abstention_gives_no_inspection_credit(self):
        settings = {"by_feature": {k: "discover" for k in gate.BUCKETS}}
        with prospective.host(settings):
            auto = prospective_repair.Repair(self.task, "auto")
            other = prospective_repair.Repair(self.task, "manual")
        self.assertEqual(auto.prompt(), other.prompt())
        self.assertEqual(auto.route["route"], "discover")
        self.assertFalse(auto.inspected or other.inspected)


class FirstRead(unittest.TestCase):
    def setUp(self):
        self.source = "import re\n\nLIMIT = 5\n\ndef parse(s):\n    return s[:LIMIT]\n\ndef later():\n    pass\n"
        self.files = {"a.py": self.source, "lib/b.py": "def emit(s):\n    return s\n"}

    def test_goal_and_dependencies(self):
        result = first_read.suggest({"issue": "修复a.parse的边界", "files": self.files})
        self.assertEqual("symbol", result["route"])
        text = "".join(b["text"] for b in result["blocks"])
        self.assertIn("LIMIT = 5", text)
        self.assertNotIn("later", text)
        self.assertNotIn("import re", text)

    def test_multiple_files_and_byte_budget(self):
        result = route_development.select("a.parse and b.emit", self.files)
        self.assertEqual(result["route"], "linked")
        self.assertEqual({b["path"] for b in result["blocks"]}, set(self.files))
        files = {"a.py": "def parse():\n    return '样本'\n"}
        request = {"issue": "fix a.parse", "files": files, "budget": len(files["a.py"])}
        self.assertEqual(first_read.suggest(request)["route"], "discover")
        request["budget"] = len(files["a.py"].encode())
        self.assertEqual(first_read.suggest(request)["route"], "symbol")

    def test_undetermined(self):
        for issue in ("", "nothing named", "a.missing", "x.parse"):
            self.assertFalse(route_development.select(issue, self.files)["blocks"])
        for sample in ("", "broken(!", "from ignored import absent"):
            self.assertFalse(route_reproducer.select("unknown issue", sample, self.files)["blocks"])

    def test_reproducer_uses_only_supplied_source(self):
        result = first_read.suggest(
            {
                "issue": "an overflow occurs",
                "files": self.files,
                "reproducer": "from a import parse\nparse('x')",
            }
        )
        self.assertEqual(result["route"], "symbol")
        self.assertEqual(result["blocks"][0]["path"], "a.py")
        self.assertEqual(result["blocks"][0]["first"], 5)
        self.assertEqual(result["blocks"][0]["last"], 6)

    def test_rust_named_method(self):
        file = "struct Tape {\n    n: usize,\n}\nimpl Tape {\n    fn read(&self) -> usize {\n        self.n\n    }\n}\n"
        got = first_read.suggest({"issue": "Fix Tape::read", "files": {"tape.rs": file}})
        spans = [(s["first"], s["last"]) for s in got["blocks"]]
        self.assertEqual(spans, [(1, 7)])

    def test_no_invalid_labels_or_submitted_paths(self):
        for label in ("/tmp/a.py", "../a.py", "lib//a.py", "a.py\n", "a.txt", "a/./b.py"):
            with self.assertRaises(ValueError):
                first_read.suggest(dict(issue="a.parse", files={label: self.source}))
        with self.assertRaises(ValueError):
            json.loads('{"x":1,"x":1}', object_pairs_hook=first_read.unique)
        for budget in (0, True, 100000):
            with self.assertRaises(ValueError):
                first_read.suggest(dict(issue="a.parse", files=self.files, budget=budget))

    def test_physical_slices_and_fallback(self):
        src = self.source.replace("\n", "\r\n")
        got = first_read.suggest(dict(issue="fix a.parse", files={"a.py": src}))
        self.assertIn("[:LIMIT]\r\n", got["blocks"][0]["text"])
        for extra in ("\r", "\x0c", "\u2028"):
            invalid = "# ignored" + extra + "txt\n" + src
            self.assertFalse(
                first_read.suggest(dict(issue="a.parse", files={"a.py": invalid}))["blocks"]
            )


def fake_task():
    def test(changes, mode):
        return [dict(n=2, ok=True, name=mode, detail="", us=0)]

    sources = {"a.py": "def parse(s):\n    return s+1\n", "b.py": "flag=False\n"}
    return SimpleNamespace(
        issue="fix a.parse",
        tests={"public.py": "# repro"},
        test_names=("public.py",),
        sources=sources,
        tree=sources,
        targets=["a.py"],
        test=test,
    )


class Calibration(unittest.TestCase):
    def test_fallback_and_calibrated_read(self):
        policy = dict(by_feature=dict.fromkeys(gate.BUCKETS, "discover"))
        request = dict(issue="fix x.value", files={"x.py": "def value():\n    return 1\n"})
        self.assertEqual(first_read.suggest(request, policy)["route"], "discover")
        policy["by_feature"]["short_python"] = "prefetch"
        self.assertEqual(first_read.suggest(request, policy)["route"], "symbol")
        with self.assertRaises(ValueError):
            first_read.suggest(request, {})

    def test_no_savings_from_calibrating_on_a_single_case_or_a_loss(self):
        rows, _, _ = example()
        rows[0].update(usage=[[20, 5, 2, 0, 0]], total_tokens=22, session_us=60, total_us=74)
        classes = {"test": "short_python", "second": "short_python"}

        def action(a, b):
            return gate.choose(a, b, classes)["by_feature"]["short_python"]

        self.assertEqual(action(rows, rows), "discover")
        more = rows + [dict(r, case="second", pair=2) for r in rows]
        self.assertEqual(action(more, more), "prefetch")
        loss = copy.deepcopy(more)
        loss[1]["accepted"] = False
        self.assertEqual(action(loss, more), "discover")
        self.assertEqual(action(more, loss), "discover")
        later = [dict(r, round=2) for r in more]
        with self.assertRaises(ValueError):
            action(later, later)


class Editor(unittest.TestCase):
    def setUp(self):
        self.task = fake_task()
        self.replacement = dict(path="a.py", old="s+1", new="s+2")
        self.auto = workbench.Bench(self.task, "auto")
        self.manual = workbench.Bench(self.task, "manual")

    def test_live_access_requires_inspection(self):
        self.assertFalse(self.manual("edit", dict(edits=[self.replacement]))[0])
        self.assertTrue(self.manual("read", dict(path="a.py", symbols=["parse"]))[0])
        self.assertEqual(
            self.manual("edit", dict(edits=[self.replacement])), (True, "Applied. PASS (2 tests)")
        )
        self.assertEqual(
            self.auto("edit", dict(edits=[self.replacement])), (True, "Applied. PASS (2 tests)")
        )
        self.assertEqual(self.auto.changes, self.manual.changes)
        self.assertEqual(self.auto.tests, self.manual.tests)
        self.assertFalse(self.auto("read", dict(path="../credential"))[0])
        self.assertFalse(self.auto("edit", dict(edits=[dict(self.replacement, path="public")]))[0])
        self.assertFalse(self.manual("read", dict(path="a.py", first=False))[0])

    def test_sorting_preserves_the_first_invalid_keyword(self):
        args = dict(path="a.py", first=1, last=5)
        ok, text = self.auto("edit", args)
        self.assertFalse(ok)
        log = json.loads(json.dumps(self.auto.log[-1], sort_keys=True))
        self.assertEqual(self.manual("edit", evidence.invocation(log)), (False, text))
        self.assertEqual(log["args"], args)
        del log["args"]["path"]
        with self.assertRaises(ValueError):
            evidence.invocation(log)
        self.assertFalse(self.manual.changes)

    def test_atomic_and_bounded(self):
        for replacement in (
            dict(self.replacement, old="s"),
            dict(self.replacement, old=""),
            dict(self.replacement, new="open('x')"),
            dict(self.replacement, new="__import__('os')"),
        ):
            ok, _ = self.auto("edit", dict(edits=[self.replacement, replacement]))
            self.assertFalse(ok)
            self.assertEqual(self.auto.changes, {})
        self.assertFalse(self.auto.tests)
        old = self.task.tree["a.py"]
        self.assertTrue(workbench.safety("a.py", old, "import os\n" + old))
        self.assertTrue(workbench.safety("a.rs", "#[cfg(test)]\nfn t(){}", "fn f(){}"))

    def test_replay_cannot_replace_agent_test(self):
        self.auto.edit([self.replacement])
        tested = self.auto.tests[-1]["version"]
        self.auto.edit([dict(self.replacement, old="s+2", new="s")], check=False)
        self.assertNotEqual(tested, isolated.obj_digest(self.auto.changes))
        result, _ = study.grade(
            self.task, self.auto.changes, self.auto.tests, {k: [2] for k in study.MODES}
        )
        self.assertFalse(result["tested"])
        self.assertTrue(result["scope"])
        unchanged, _ = study.grade(self.task, {}, [], {k: [2] for k in study.MODES})
        self.assertFalse(unchanged["scope"])

    def test_diff_roundtrip_and_denial(self):
        changes = {"a.py": "def parse(s):\n    return s+1\n    # end\n"}
        diff = evidence.compact_diff(self.task.sources, changes)
        self.assertEqual(evidence.apply_diff(self.task, diff), changes)
        for bad in (
            {"outside": [[0, 0, ""]]},
            {"a.py": [[False, 0, ""]]},
            {"a.py": [[1, 2, ""], [0, 1, ""]]},
            {"a.py": [[0, 3, ""]]},
        ):
            with self.assertRaises(ValueError):
                evidence.apply_diff(self.task, bad)


def example():
    plan = {
        "model": "example",
        "case": "test",
        "round": 1,
        "pair": 1,
        "block": 1,
        "arms": ["manual", "auto"],
    }
    fingerprint = "5" * 64
    reg = {
        "study": {"design": [plan], "cases": {"test": fingerprint}},
        "counts": {"test": {m: [1] for m in study.MODES}},
    }
    records = []
    for a in plan["arms"]:
        item = {k: v for k, v in plan.items() if k != "arms"}
        item.update(
            thread=("1" if a == "auto" else "2") * 64,
            arm=a,
            version=fingerprint,
            prepared_us=5,
            prompt="4" * 64,
            task_hash=fingerprint,
            route="symbol" if a == "auto" else "manual",
            accepted=True,
            overflow=False,
            interruptions=0,
            session_us=40,
            total_us=50,
            tests_us=2,
            grade=dict.fromkeys(evidence.FLAGS, True),
            calls=[["edit", True, 4]],
            tests=[[fingerprint, True]],
            usage=[[8, 1, 2, 1, 0]],
            total_tokens=10,
            verification={k: [[1, True, 1]] for k in study.MODES},
        )
        item["grade"].update(added=1, removed=1)
        records.append(item)
    return records, {fingerprint: {"a.py": [[0, 1, "v\n"]]}}, reg


class FallbackCosts(unittest.TestCase):
    def test_fresh_control_and_extra_workflow(self):
        rows, _, _ = example()
        manual, auto = rows
        rows.extend([
            dict(auto, round=2, pair=2, thread="3" * 64),
            dict(manual, round=2, pair=2, thread="4" * 64, accepted=False),
        ])
        auto["accepted"] = False
        before = copy.deepcopy(rows)
        results = fallback.replay(rows, rows)
        self.assertEqual(rows, before)
        even = results["equal_cap"]
        self.assertEqual(even["restarts"], {"manual": 1, "auto": 1})
        self.assertEqual(even["comparison"]["loss"], [1])
        self.assertEqual(even["comparison"]["manual"]["tokens"], 30)
        full = results["extended"]
        self.assertEqual(full["restarts"], {"manual": 0, "auto": 1})
        self.assertEqual(full["comparison"]["loss"], [])
        self.assertEqual(full["comparison"]["gain"], [2])
        self.assertEqual(full["comparison"]["auto"]["tokens"], 30)
        self.assertEqual(full["comparison"]["auto"]["us"], 150)
        with self.assertRaises(ValueError):
            fallback.chain(manual, manual)
        with self.assertRaises(ValueError):
            fallback.chain(auto, dict(manual, model="another"))


class ReviewGates(unittest.TestCase):
    def test_partial_reports_account_for_an_unfinished_pair(self):
        import contextlib
        import io

        rows, _, _ = example()
        odd = rows + [dict(rows[0], pair=2)]
        with self.assertRaises(ValueError):
            analyze.paired(odd)
        with self.assertRaises(ValueError):
            analyze.report(odd)
        with contextlib.redirect_stderr(io.StringIO()) as log:
            report = analyze.report(odd, complete=False)
        self.assertIn("Unpaired", log.getvalue())
        self.assertEqual(report["unpaired"]["total_tokens"], odd[-1]["total_tokens"])
        self.assertEqual(report["overall"]["pairs"], 1)

    def test_confirmations_cover_successes_and_require_version_binding(self):
        rows, _, _ = example()
        rows[0]["case"] = rows[1]["case"] = "scope"
        rows[1]["accepted"] = False
        checks = {"public": [4, True, 3], "extra": [7, False, 4]}
        entry = dict(version=rows[0]["version"], checks=checks)
        files = {"scope": True}
        record = {"001-manual": entry}
        final = recovery.unified_rows(rows, files, record)
        self.assertEqual([r["accepted"] for r in final], [False, False])
        self.assertEqual(recovery.confirmation_us(entry), 7)
        self.assertTrue(rows[0]["accepted"])
        for wrong in ({}, {"001-manual": dict(entry, version="x")}, dict(record, extra=entry)):
            with self.assertRaises(ValueError):
                recovery.unified_rows(rows, files, wrong)
        del checks["public"]
        with self.assertRaises(ValueError):
            recovery.unified_rows(rows, files, record)

    def test_challenge_cannot_pass_with_a_missing_case(self):
        from pathlib import Path

        file = Path(__file__)
        rows, _, _ = example()
        for r in rows:
            r["case"] = "scope"
        test = {"ok": True, "ran": 1}
        extra = {"checks": {"scope": isolated.digest(file.read_text())},
                 "versions": {"scope": {rows[0]["version"]: test}}}
        with self.assertRaises(ValueError):
            challenge.grade(rows, extra, {"scope": file})
        test["ran"] = 2
        self.assertEqual(challenge.grade(rows, extra, {"scope": file}), rows)


class Accounting(unittest.TestCase):
    def test_evidence_rejects_reuse_and_gaps(self):
        rows, changes, reg = example()
        evidence.validate(rows, changes, reg)
        for bad in (rows[:1], rows[::-1], rows + rows):
            with self.assertRaises(ValueError):
                evidence.validate(bad, changes, reg)
        for name, value in (
            ("thread", rows[1]["thread"]),
            ("total_us", 42),
            ("session_us", 0),
            ("usage", [[8, 9, 2, 0, 0]]),
            ("usage", [[8, 0, 2, 3, 0]]),
            ("total_tokens", 11),
            ("accepted", False),
            ("model", "incorrect"),
            ("tests", [["6" * 64, True]]),
            ("calls", [["shell", True, 0]]),
            ("overflow", True),
            ("arm", "auto"),
        ):
            data = copy.deepcopy(rows)
            data[0][name] = value
            with self.subTest(field=name), self.assertRaises(ValueError):
                evidence.validate(data, changes, reg)

    def test_test_claims_require_eligible_actions_and_consistent_times(self):
        rows, changes, reg = example()
        for bad in [
            dict(calls=[], tests_us=0),
            dict(calls=[["test", True, 3]]),
            dict(calls=[["edit", True, 1], ["read", True, 3]]),
            dict(calls=[["edit", True, 2], ["test", True, 3], ["test", True, 3]]),
            dict(calls=[["edit", False, 4]]),
            dict(prepared_us=39),
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evidence.validate([dict(rows[0], **bad), rows[1]], changes, reg)
        rows[0].update(calls=[["edit", True, 4], ["test", True, 4]])
        evidence.validate(rows, changes, reg)
        # A repair starts with an existing diff and can pass by just retesting it.
        reg["study"]["design"][0]["arms"] = ["manual"]
        rows[0].update(calls=[["test", True, 4]])
        evidence.validate(rows[:1], changes, reg)

    def test_duplicate_notification_is_not_an_additional_request(self):
        counts = dict(inputTokens=8, cachedInputTokens=1, outputTokens=2, reasoningOutputTokens=1,
                      cacheWriteInputTokens=0, totalTokens=10)
        event = dict(last=counts, total=counts, modelContextWindow=1200)
        trace = dict(status="completed", model="example", requested_effort="low",
                     settings=[["example", "low"]], usage=[event, dict(event)])
        rows, changes, reg = example()
        row = rows[0]
        row["accepted"] = row["grade"]["extra"] = False
        row["verification"]["extra"][0][1] = False
        raw = dict(row, trace=trace, meter=None, error="ValueError: inconsistent cumulative usage")
        original = copy.deepcopy(raw)
        clean, meter, repeats = evidence.metered(raw)
        self.assertEqual((len(clean["usage"]), meter, raw), (1, counts, original))
        row["duplicate_updates"] = repeats
        evidence.validate(rows, changes, reg)
        for field in ("last", "total"):
            bad = copy.deepcopy(row)
            bad["duplicate_updates"][0][field][0] += 1
            with self.assertRaises(ValueError):
                evidence.validate([bad, rows[1]], changes, reg)
        for bad in (dict(raw, accepted=True), dict(raw, error="timeout")):
            with self.assertRaises(ValueError):
                evidence.metered(bad)
        # Matching just the totals, or just the increments, is insufficient.
        for changed in (dict(event, total=dict(counts, totalTokens=11)),
                        dict(event, last=dict(counts, outputTokens=3)),
                        dict(event, modelContextWindow=1201)):
            with self.assertRaises(ValueError):
                evidence.metered(dict(raw, trace=dict(trace, usage=[event, changed])))

    def test_failed_turn_is_never_promoted_by_duplicate_reconciliation(self):
        counts = dict(inputTokens=8, cachedInputTokens=1, outputTokens=2, reasoningOutputTokens=1,
                      cacheWriteInputTokens=0, totalTokens=10)
        event = dict(last=counts, total=counts)
        rows, changes, reg = example()
        row = rows[0]
        row["accepted"] = row["grade"]["extra"] = False
        row["verification"]["extra"][0][1] = False
        row["interruptions"] = 1
        trace = dict(status="failed", model="example", requested_effort="low", messages=[],
                     provider="openai", isolated=True, interruptions=1,
                     settings=[["example", "low"]], usage=[event, dict(event)])
        raw = dict(row, trace=trace, meter=None, error="ValueError: incomplete session")
        before = copy.deepcopy(raw)
        parsed, observed, repeats = evidence.metered(raw)
        self.assertEqual(raw, before)
        self.assertEqual(parsed["status"], "failed")
        self.assertEqual(observed["totalTokens"], 10)
        self.assertEqual(len(repeats), 1)
        for change in (dict(status="completed"), dict(interruptions=0), dict(settings=[]),
                       dict(usage=[event]), dict(messages=[{"text": "ok"}]),
                       dict(model="other"), dict(isolated=False)):
            with self.assertRaises(ValueError):
                evidence.metered(dict(raw, trace=dict(trace, **change)))
        for variant in (dict(accepted=True), dict(grade=dict(raw["grade"], extra=True)),
                        dict(grade=dict(raw["grade"], tested=False))):
            with self.assertRaises(ValueError):
                evidence.metered(dict(raw, **variant))
        row.update(duplicate_updates=repeats,
                   failed_turn=dict(status="failed", usage="last_reported", final_message=False))
        evidence.validate(rows, changes, reg)
        for change in (dict(accepted=True), dict(interruptions=0), dict(duplicate_updates=[]),
                       dict(failed_turn={"status": "completed"})):
            with self.assertRaises(ValueError):
                evidence.validate([dict(row, **change), rows[1]], changes, reg)

    def test_completed_turn_with_notification_remains_in_main_estimate(self):
        rows, _, _ = example()
        other = [dict(r, pair=2) for r in rows]
        rows[1]["interruptions"] = 1
        report = analyze.report(rows + other, complete=False)
        self.assertEqual(report["overall"]["pairs"], 2)
        self.assertEqual(report["overall"]["auto"]["interruptions"], 1)
        self.assertEqual(report["omit_interrupted"]["pairs"], 1)
        self.assertEqual(report["omit_interrupted"]["auto"]["interruptions"], 0)

    def test_outlier_removal_uses_both_sides_of_the_same_pair(self):
        rows, _, _ = example()
        other = [dict(r, pair=2) for r in rows]
        other[1].update(total_us=200)
        rows[0].update(usage=[[100, 0, 5, 2, 0]], total_tokens=105)
        outliers = analyze.report(rows + other, complete=False)["omit_expensive"]
        self.assertEqual(outliers["tokens_5"]["excluded"], [1])
        self.assertEqual(outliers["us_5"]["excluded"], [2])
        self.assertEqual(outliers["tokens_5"]["saved_pct"]["tokens"], 0)
        self.assertEqual(outliers["us_5"]["saved_pct"]["us"], 0)

    def test_failed_work_and_caches_included(self):
        rows, _, _ = example()
        rows[1].update(accepted=False, usage=[[20, 17, 5, 4, 0]], total_tokens=25)
        stats = analyze.contrasts(analyze.paired(rows))
        self.assertEqual(stats["loss"], [1])
        self.assertEqual(stats["auto"]["tokens"], 25)
        self.assertEqual(stats["auto"]["uncached_total"], 8)
        self.assertIsNone(stats["per_pass_saved_pct"]["tokens"])
        self.assertIsNone(stats["both_pass_saved_pct"]["tokens"])

    def test_restart_charged_to_corresponding_arm(self):
        rows, _, _ = example()
        rows[0]["accepted"] = False
        after = dict(rows[0], accepted=True, version="3" * 64, verification={"final": True})
        all_costs = recovery.totals(rows, [after], {"001-manual": [3, False]})
        self.assertEqual(analyze.costs(all_costs[0])["tokens"], 20)
        self.assertEqual(all_costs[0]["total_us"], 103)
        self.assertTrue(all_costs[0]["accepted"])
        self.assertEqual(all_costs[0]["version"], after["version"])
        self.assertEqual(all_costs[0]["initial_version"], rows[0]["version"])
        self.assertEqual(all_costs[0]["verification"], after["verification"])
        self.assertEqual(all_costs[1], rows[1])
        self.assertFalse(rows[0]["accepted"])
        with self.assertRaises(ValueError):
            recovery.totals(rows, [after, after], {})


class ReviewExamples(unittest.TestCase):
    def setUp(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "checks").mkdir()
        self.rows, self.record = [], {"checks": {}, "versions": {}}
        for case, n in spot_checks.TEST_COUNTS.items():
            path = self.root / "checks" / (case + ".py")
            path.write_text(case)
            self.record["checks"][case] = isolated.digest(case)
            self.record["versions"][case] = {
                "old": {"ok": False, "ran": n},
                "new": {"ok": True, "ran": n},
            }
            for version in ("old", "new"):
                self.rows.append(dict(case=case, version=version, accepted=True))

    def test_new_failure_does_not_rewrite_original_or_revive_a_rejection(self):
        expected = challenge.EXPECTED.copy()
        self.rows[-1]["accepted"] = False
        self.rows.append(dict(case="claim", version="old", accepted=True))
        before = copy.deepcopy(self.rows)
        stricter = spot_checks.grade(self.rows, self.root, self.record)
        self.assertEqual([x["accepted"] for x in stricter], [False, True, False, False, True])
        self.assertEqual(self.rows, before)
        self.assertEqual(challenge.EXPECTED, expected)

    def test_check_suite_must_be_complete_and_bound_to_each_version(self):
        expected = challenge.EXPECTED.copy()
        for field in ("count", "name", "digest"):
            record = copy.deepcopy(self.record)
            if field == "count":
                record["versions"]["reverse"]["new"]["ran"] -= 1
            elif field == "name":
                del record["versions"]["reverse"]["old"]
            else:
                record["checks"]["reverse"] = "b" * 64
            with self.subTest(field=field), self.assertRaises(ValueError):
                spot_checks.grade(self.rows, self.root, record)
            self.assertEqual(challenge.EXPECTED, expected)


class Compatibility(unittest.TestCase):
    def test_an_accepted_initial_version_can_fail_new_compatibility(self):
        rows, _, _ = example()
        for r in rows:
            r["case"] = "meter"
        data = {
            "001-manual": {
                "version": rows[0]["version"],
                "checks": {"public": [5, True, 2], "extra": [12, False, 5]},
            },
            "001-auto": {
                "version": rows[1]["version"],
                "checks": {"public": [5, True, 3], "extra": [12, True, 7]},
            },
        }
        qualified = recovery.unified_rows(rows, {"meter": True}, data)
        timings = recovery.note_times(data)
        self.assertEqual(timings, {"001-manual": [7, False], "001-auto": [10, True]})
        self.assertEqual([r["accepted"] for r in qualified], [False, True])
        final = recovery.totals(qualified, [dict(rows[0], version="6" * 64)], timings)
        self.assertEqual([r["total_us"] for r in final], [107, 60])
        self.assertEqual([r["accepted"] for r in final], [True, True])
        self.assertEqual(final[0]["version"], "6" * 64)
        self.assertEqual(final[1]["version"], rows[1]["version"])


class SecondRepair(unittest.TestCase):
    def test_chain_receipts_and_reject_stale_source(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        def write(path, reg, observations, patches):
            path.mkdir(exist_ok=True)
            (path / "observations.jsonl").write_text(
                "".join(json.dumps(r) + "\n" for r in observations)
            )
            for name, obj in (("registration", reg), ("patches", patches)):
                (path / (name + ".json")).write_text(json.dumps(obj))

        def restart(parent, source, row, notes):
            job = dict(
                slot="001-manual", task_hash=row["task_hash"], source_version=source["version"],
                row=dict(assignment, arms=["manual"]), counts=reg["counts"]["test"],
            )
            return dict(diagnostics={}, workflow=dict(
                family="example", review_note=notes, parent=parent, jobs=[job], unified={}
            ))

        rows, patches, reg = example()
        assignment = reg["study"]["design"][0]
        extra = dict(checks={}, versions={})
        rows[0]["accepted"] = rows[0]["grade"]["extra"] = False
        rows[0]["verification"]["extra"][0][1] = False
        first = dict(rows[0], version="3" * 64, tests=[["3" * 64, True]], thread="a" * 64)
        initial = isolated.obj_digest([reg, rows, patches, extra])
        prev = restart(initial, rows[0], first, False)
        delta = {first["version"]: {"a.py": [[0, 1, "w\\n"]]}}
        last = dict(rows[1], arm="manual", route="manual", version="4" * 64,
                    tests=[["4" * 64, True]], thread="b" * 64)
        more = {last["version"]: {"a.py": [[0, 1, "x\\n"]]}}
        stamp = isolated.obj_digest([prev, [first], delta])
        end = restart(stamp, first, last, True)

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, reg, rows, patches)
            (root / "challenges.json").write_text(json.dumps(extra))
            write(root / "repair", prev, [first], delta)
            write(root / "notes", end, [last], more)

            def load_chain():
                return overview.load(root, root, root / "repair", root, "example", root / "notes")

            stages, attempts, timed = load_chain()
            self.assertFalse(stages["workflow"][0]["accepted"])
            self.assertTrue(stages["extended"][0]["accepted"])
            self.assertEqual(stages["extended"][0]["version"], last["version"])
            self.assertEqual(stages["extended"][0]["initial_version"], rows[0]["version"])
            summary = overview.summarize({"example": (stages, attempts, timed)}, complete=False)
            self.assertEqual(summary["sessions"], 4)
            self.assertEqual(summary["tokens"], 40)
            self.assertEqual(summary["by_stage"]["extended"]["overall"]["manual"]["us"], 150)
            end["workflow"]["jobs"][0]["source_version"] = rows[0]["version"]
            write(root / "notes", end, [last], more)
            with self.assertRaises(ValueError):
                load_chain()


class RequestUsage(unittest.TestCase):
    def test_cached_input_and_reasoning_are_subsets(self):
        rows = [
            dict(arm="manual", usage=[[100, 0, 30, 7, 0]], calls=[], total_tokens=130),
            dict(arm="auto", usage=[[140, 7, 20, 8, 0], [170, 100, 9, 1, 0]],
                 calls=[["edit", False, 20]], total_tokens=339),
        ]
        counts = overview.context_cost(rows)
        self.assertEqual(counts["manual"]["later_input"], 0)
        self.assertEqual(counts["auto"]["later_input"], 170)
        self.assertEqual(counts["auto"]["later_cached"], 100)
        self.assertEqual(counts["auto"]["output"], 29)
        self.assertEqual(counts["auto"]["rejected_actions"], 1)
        rows[1]["total_tokens"] += 1
        with self.assertRaises(ValueError):
            overview.context_cost(rows)


class BlindCoverage(unittest.TestCase):
    def test_complete_review_identity_and_witness(self):
        flag = dict(
            case="parse", version="abc", review="defect",
            reason="It accepts a negative count.", example="-2",
            passed_in_at_least_one_run=True,
        )
        record = dict(unique=1, assessed=1, observations=[flag], verdicts=dict(defect=1))
        revisions = {("parse", "abc"): True}
        self.assertEqual(review.coverage(record, revisions), {("parse", "abc"): "defect"})
        for label in ("version", "case", "reason", "example", "passed_in_at_least_one_run"):
            with self.subTest(field=label), self.assertRaises(ValueError):
                review.coverage(dict(record, observations=[dict(flag, **{label: ""})]), revisions)
        with self.assertRaises(ValueError):
            review.coverage(dict(record, observations=[flag, flag]), revisions)
        with self.assertRaises(ValueError):
            review.coverage(record, {**revisions, ("parse", "def"): False})


if __name__ == "__main__":
    unittest.main()
