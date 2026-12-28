"""Check published aggregate arithmetic without a model or private transcripts.

Per-task medians, semantics of replies and timing observations require
the original traces. This check only verifies internal consistency.
"""

import argparse
import json
import math
import sys
from pathlib import Path


DEFAULT = Path(__file__).resolve().parents[2] / "docs/standalone-routing.json"
MODELS = {"qwen3_4b", "qwen25_15b"}
# Every policy takes every position once. The number of orders equals
# the number of policies, including the automatic arm.
PLAN = {
    "standalone": (80, "manual full"),
    "endpoint_access": (16, "prior full"),
    "endpoint_regression": (4, "prior full"),
    "endpoint_shared": (16, "manual"),
    "fair": (80, "manual"),
    "mixed": (24, "manual fixed prior"),
    "position": (32, "manual fixed prior"),
    "window": (36, "manual static"),
    "order_fair": (80, "prior"),
    "order_window": (36, "prior"),
    "example_fair": (80, "manual"),
    "reminder_fair": (80, "manual"),
    "plain_independent": (24, "manual"),
    "example_independent": (24, "manual"),
    "reminder_independent": (24, "manual"),
}


def close(actual, expected, tolerance=0.00501):
    assert type(actual) in (float, int) and math.isfinite(actual)
    assert abs(actual - expected) <= tolerance, (actual, expected)


def totals(arm, questions, orders, study):
    values = arm["orders"]
    assert len(values) == orders
    for row in values:
        for key in ("turns", "input", "output", "cached", "logical", "fresh"):
            assert type(row[key]) is int
        for key in ("passed", "proof", "correct", "strict"):
            assert type(row[key]) is int and 0 <= row[key] <= questions
        assert row["strict"] <= row["passed"] <= min(row["proof"], row["correct"])
        assert row["proof"] + row["correct"] - row["passed"] <= questions
        assert row["passed"] <= row.get("proof_rechecked", questions) <= questions
        assert questions <= row["turns"] <= 3 * questions
        assert row["turns"] <= row["output"] <= 128 * row["turns"]
        assert 0 <= row["cached"] <= row["input"] - row["turns"]
        assert row["turns"] > questions or row["cached"] == 0
        assert row["logical"] == row["input"] + row["output"] == row["fresh"] + row["cached"]
        assert row["wall_s"] > 0 and row["model_s"] >= 0 and row["tool_s"] >= 0
        assert row["model_s"] + row["tool_s"] <= row["wall_s"] + 0.001
        if study in ("position", "window", "order_window") or "metered_reads" in row:
            assert 0 <= row["metered_reads"] <= 2 * questions
        if study == "standalone":
            assert row["cli_calls"] >= 0 and row["proof_rechecked"] <= row["proof"]
        if "no_final_object" in row or study in (
            "fair", "order_fair", "example_fair", "reminder_fair",
            "plain_independent", "example_independent", "reminder_independent",
        ):
            assert "initial_planner_focus" in row
            assert 0 <= row["cli_calls"] <= 2 * questions
            assert 0 <= row["initial_planner_focus"] <= questions
            assert row["initial_planner_focus"] <= row["all_planner_focus"] <= 2 * questions
            assert 0 <= row["no_final_object"] <= questions - row["passed"]
            assert 0 <= row["request_or_open_failed"] <= row["cli_calls"]
    if "heldout_16" in arm or study in ("standalone", "fair", "example_fair", "reminder_fair"):
        subset = arm["heldout_16"]
        assert 0 < subset["fresh"] <= subset["logical"] <= arm["mean_logical"]
        assert subset["fresh"] <= arm["mean_fresh"]
        assert 0 < subset["seconds_median_sum"] <= arm["seconds_median_sum"] + 0.00005
        assert len(subset["passed_by_order"]) == orders
        for row, passed in zip(values, subset["passed_by_order"]):
            assert 0 <= passed <= 16 and 0 <= row["passed"] - passed <= questions - 16
    for key in ("pass", "reply", "logical", "fresh"):
        variations = arm[key + "_variations"]
        assert type(variations) is int and 0 <= variations <= questions
        if key != "reply" and variations == 0:
            assert len({r["passed" if key == "pass" else key] for r in values}) == 1
    always, varying = arm["always_pass"], arm["pass_variations"]
    assert 0 <= always <= always + varying <= questions
    assert all(always <= r["passed"] <= always + varying for r in values)
    summed = {
        key: sum(r[key] for r in values)
        for key in ("passed", "input", "output", "logical", "fresh", "wall_s")
    }
    for key in ("passed", "logical", "fresh"):
        close(arm["mean_" + key], summed[key] / orders, 0.000051)
    assert varying <= summed["passed"] - always * orders <= (orders - 1) * varying
    close(arm["seconds_total"], summed["wall_s"], 0.00001)
    assert 0 < arm["seconds_median_sum"] <= summed["wall_s"] / (orders // 2 + 1) + 0.00001
    if orders == 2:
        close(arm["seconds_median_sum"], summed["wall_s"] / 2, 0.00001)
    for key, name in (
        ("logical", "tokens_per_pass"),
        ("fresh", "fresh_per_pass"),
        ("wall_s", "wall_s_per_pass"),
    ):
        if summed["passed"]:
            close(arm[name], summed[key] / summed["passed"], 0.000501 if key == "wall_s" else 0.00501)
        else:
            assert arm[name] is None
    return summed


def check_weights(change, questions):
    sensitivity = change["input_weight_sensitivity"]
    files = sensitivity["distinct_inputs"]
    assert files == (76 if questions == 80 else questions)
    for metric, key in (
        ("completion_pp", "pass_change_pp"),
        ("token_drop", "logical_saved_pct"),
        ("fresh_drop", "fresh_saved_pct"),
        ("median_wall_drop", "median_time_saved_pct"),
    ):
        weighted = sensitivity["equal_input_weight"][metric]
        if files == questions:
            close(weighted, change[key])
        for weighting, center in (("equal_input_weight", weighted), ("question_weight", change[key])):
            lo, hi = sensitivity["omit_one_input_" + weighting][metric]
            assert math.isfinite(lo) and math.isfinite(hi) and lo <= hi <= 100
            assert lo - 0.01 <= center <= hi + 0.01


def check_model(data, questions, orders, study=None):
    arms = data["arms"]
    assert len(arms) == orders and set(data["auto_vs"]) == set(arms) - {"auto"}
    sums = {a: totals(v, questions, orders, study) for a, v in arms.items()}
    n = questions * orders
    auto = sums["auto"]
    for label, change in data["auto_vs"].items():
        baseline = sums[label]
        common = change["both_passed_attempts"]
        pairs = [(x["passed"], y["passed"]) for x, y in zip(arms[label]["orders"], arms["auto"]["orders"])]
        assert sum(max(0, x + y - questions) for x, y in pairs) <= common <= sum(min(x, y) for x, y in pairs)
        if arms[label]["pass_variations"] == arms["auto"]["pass_variations"] == 0:
            assert common % orders == 0
        for cost in ("logical", "fresh", "elapsed"):
            key = "both_pass_" + cost + "_saved_pct"
            assert (key in change) == (common > 0)
            if common:
                assert math.isfinite(change[key]) and change[key] <= 100
        assert common + change["gained_attempts"] == auto["passed"]
        assert common + change["lost_attempts"] == baseline["passed"]
        assert auto["passed"] + baseline["passed"] - common <= n
        assert 0 <= change["same_first_prompt_attempts"] <= n
        assert 0 <= change["faster_question_medians"] <= questions
        assert 0 <= change["faster_attempts"] <= n
        close(change["pass_change_pp"], 100 * (auto["passed"] - baseline["passed"]) / n)
        for key, prefix in (
            ("input", "prompt"),
            ("output", "output"),
            ("logical", "logical"),
            ("fresh", "fresh"),
            ("wall_s", "elapsed"),
        ):
            close(change[prefix + "_saved_pct"], 100 * (1 - auto[key] / baseline[key]))
        med = arms["auto"]["seconds_median_sum"] / arms[label]["seconds_median_sum"]
        close(change["median_time_saved_pct"], 100 * (1 - med))
        for key, length, measure in (
            ("faster_attempts", n, "seconds_total"),
            ("faster_question_medians", questions, "seconds_median_sum"),
        ):
            diff = arms["auto"][measure] - arms[label][measure]
            if not change[key]:
                assert diff >= -0.00001
            if change[key] == length:
                assert diff <= 0.00001
        if "input_weight_sensitivity" in change or study in (
            "standalone", "fair", "window", "order_fair", "order_window"
        ):
            check_weights(change, questions)
    return n * len(arms)


def check(doc):
    if not __debug__:
        raise RuntimeError("assertions must be enabled")
    assert doc["schema"] == 1 and set(doc["studies"]) == set(PLAN)
    assert set(doc["models"]) == MODELS
    count = 0
    for name, (questions, controls) in PLAN.items():
        study = doc["studies"][name]
        expected = {"auto", *controls.split()}
        assert study["questions"] == questions and study["orders"] == len(expected), name
        assert set(study["models"]) == MODELS, name
        for model, data in study["models"].items():
            assert set(data["arms"]) == expected, (name, model)
            count += check_model(data, questions, study["orders"], name)
    assert count == doc["episode_count"]
    return count


def per_pass(arm, score):
    """Charge every failed attempt to the work needed for the passes."""
    orders = arm["orders"]
    n = sum(row[score] for row in orders)
    if not n:
        return 0, None, None, None
    return (
        n,
        round(sum(row["logical"] for row in orders) / n, 2),
        round(sum(row["fresh"] for row in orders) / n, 2),
        round(arm["seconds_total"] / n, 3),
    )


def overview(primary, deferred, candidates, signature=None, repository=None, counting=None):
    """Key comparisons use matched sets. Do not pool their denominators."""
    from candidate_summary import check as check_candidates
    from defer_summary import check as check_deferred

    n = check(primary) + check_deferred(deferred) + check_candidates(candidates)
    assert primary["models"] == deferred["models"] == candidates["models"]
    assert primary["binary_sha256"] == deferred["binary_sha256"]
    if signature is not None:
        n += check_candidates(signature, signature=True)
        for key in ("models", "binary_sha256", "input_program_sha256"):
            assert signature[key] == candidates[key]
        for model, groups in signature["results"].items():
            reference = candidates["results"][model]["new24"]["primary_by_lookup"]
            paired = groups["new24"]["primary_by_lookup"]
            for name, original in reference.items():
                assert original["questions"] == paired[name]["questions"]
                if name == "skipped":
                    continue
                # These inputs never reach the changed planning stage in auto.
                for key in ("passed", "strict", "proof", "logical", "fresh", "candidate_calls"):
                    assert original["auto"][key] == 2 * paired[name]["auto"][key]
    rows = []

    def add(study, model, questions, arms, before, after):
        left, right = arms[before]["orders"], arms[after]["orders"]
        assert len(left) == len(right)

        def total(items, key):
            return sum(item[key] for item in items)

        def paired(key):
            return f"{total(left, key) / len(left):g}->{total(right, key) / len(right):g}"

        def saved(key):
            return round(100 * (1 - total(right, key) / total(left, key)), 2)

        gain = 100 * (total(right, "passed") - total(left, "passed")) / (questions * len(left))
        rows.append((study, model, before, after, questions, len(left), paired("passed"),
                     paired("strict"), round(gain, 2), saved("logical"), saved("fresh"), saved("wall_s")))

    for study, base in (("window", "static"), ("reminder_fair", "manual"), ("reminder_independent", "manual")):
        for model, x in primary["studies"][study]["models"].items():
            add(study, model, PLAN[study][0], x["arms"], base, "auto")
    for study, data, before, after in (
        ("miss_notice", deferred, "prior", "fixed"),
        ("miss_advice", deferred, "fixed", "auto"),
        ("large_json", candidates, "guided", "auto"),
    ):
        for model, x in data["results"].items():
            add(study, model, 24, x["new24"]["arms"], before, after)
    if signature is not None:
        for model, x in signature["results"].items():
            add("explicit_signature", model, 24, x["new24"]["arms"], "guided", "auto")
    if repository is not None:
        from public_summary import check as check_repository

        n += check_repository(repository)
        assert repository["models"] == primary["models"]
        for model, x in repository["results"].items():
            add("repository", model, 24, x["arms"], "static", "auto")
    if counting is not None:
        assert repository is not None
        n += check_repository(counting, counting=True)
        for key in ("models", "binary_sha256", "input_program_sha256", "manifest_sha256"):
            assert counting[key] == repository[key]
        for model, x in counting["results"].items():
            for name, pair in x["items"].items():
                previous = repository["results"][model]["items"][name]
                assert pair["size"] == previous["size"] and pair["prior_op"] == previous["auto_op"]
                # This particular rerun reproduced all non-timing measurements.
                for new, old in zip(pair["prior"], previous["auto"], strict=True):
                    assert new[:-1] == old[:-1]
            add("counting", model, 4, x["arms"], "prior", "auto")
    return n, rows


def report(doc, costs):
    if costs:
        print("Study\tModel\tPolicy\tScore\tPasses\tAttempts\tLogical/pass\tFresh/pass\tSeconds/pass")
    else:
        print("Study\tModel\tBaseline\tGain (pp)\tBare gain (pp)\tLogical saved %\tFresh saved %\tTime saved %")
    for name in PLAN:
        study = doc["studies"][name]
        attempts = study["questions"] * study["orders"]
        for model, data in study["models"].items():
            if costs:
                for label, arm in data["arms"].items():
                    for score in ("passed", "strict"):
                        count, *values = per_pass(arm, score)
                        printable = ["NA" if v is None else v for v in values]
                        print(name, model, label, score, count, attempts, *printable, sep="\t")
                continue
            strict = {a: sum(r["strict"] for r in x["orders"]) for a, x in data["arms"].items()}
            for baseline, d in data["auto_vs"].items():
                bare_gain = round(100 * (strict["auto"] - strict[baseline]) / attempts, 2)
                print(
                    name, model, baseline, d["pass_change_pp"], bare_gain, d["logical_saved_pct"],
                    d["fresh_saved_pct"], d["elapsed_saved_pct"], sep="\t",
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, default=DEFAULT)
    out = parser.add_mutually_exclusive_group()
    out.add_argument("--table", action="store_true", help="tab-separated paired changes")
    out.add_argument("--per-pass", action="store_true", help="cost per pass under both scoring rules")
    out.add_argument("--overview", action="store_true", help="check all six adjacent reports and show key comparisons")
    args = parser.parse_args()
    if not __debug__:
        parser.error("assertions must be enabled")
    summary = json.loads(args.file.read_text(encoding="utf-8"))
    if args.overview:
        def companion(name):
            return json.loads(args.file.with_name(name + "-routing.json").read_text(encoding="utf-8"))

        count, rows = overview(
            summary, companion("deferred"), companion("candidate"),
            companion("signature"), companion("repository"), companion("counting"),
        )
        print("Study\tModel\tFrom\tTo\tQuestions\tOrders\tMean passes\tMean bare passes\tGain (pp)"
              "\tLogical saved %\tFresh saved %\tTime saved %")
        for row in rows:
            print(*row, sep="\t")
    else:
        count = check(summary)
        if args.table or args.per_pass:
            report(summary, args.per_pass)
    print(
        "Validated aggregate arithmetic for", count, "attempts",
        file=sys.stderr if args.table or args.per_pass or args.overview else sys.stdout,
    )
