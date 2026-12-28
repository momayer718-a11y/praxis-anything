"""Compare four fixed budget scenarios across the three last GPT question sets.

This adds measured costs. It does not simulate queuing, new model calls or a
single end-to-end experiment. The question banks have distinct identifiers.
"""

import argparse
import json
from pathlib import Path

import trial_book as ledger
import trial_pairs as pairs

# Each tuple names the study, bank, distinct questions and repeat orders.
GROUPS = (
    ("source", "mixed", 12, 3),
    ("source", "unseen", 6, 3),
    ("packets", "confirmation", 18, 2),
)
CONTROLS = {
    "model_size": ("model", "model", "size_solo"),
    "whole_task": ("whole", "whole", "solo"),
}
POLICIES = {
    "separate": ("auto", "joined", "solo"),
    "grouped": ("auto", "joined", "task"),
}


def select(rows, arms, label):
    out = []
    for (study, bank, n, orders), arm in zip(GROUPS, arms, strict=True):
        group = [
            dict(r, study="workload", arm=label)
            for r in rows
            if (r["model"], r["study"], r["bank"], r["arm"]) == (ledger.ASTRA, study, bank, arm)
        ]
        seen = pairs.paired_cases(group, label)
        assert {o for _, o, _ in seen} == set(range(1, orders + 1))
        assert len({q for _, _, q in seen}) == n and len(seen) == n * orders
        out.extend(group)
    return out


def normalize(rows):
    """Give each question one unit of weight across its repeated measurements."""
    keys = ("tokens", "fresh", "seconds", "passed", "attempts")
    sums = dict.fromkeys(keys, 0.0)
    for _, bank, _, orders in GROUPS:
        totals = ledger.stats([r for r in rows if r["bank"] == bank])
        for k in keys:
            sums[k] += totals[k] / orders
    return sums


def compare(rows, control, policy):
    left = select(rows, CONTROLS[control], control)
    right = select(rows, POLICIES[policy], policy)
    result = pairs.compare(left + right, control, policy)
    a, b = normalize(left), normalize(right)
    result["one_per_question"] = {"baseline": a, "candidate": b, "saved": pairs.saved(a, b)}
    return result


def scenarios(rows):
    return {f"{a}_to_{b}": compare(rows, a, b) for a in CONTROLS for b in POLICIES}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ledger",
        type=Path,
        default=ledger.DOCS / "routing-trials.tsv",
        help="alternate complete trial ledger",
    )
    opts = parser.parse_args()
    if not __debug__:
        parser.error("enable assertions")
    rows = ledger.check(ledger.read(opts.ledger))
    print(json.dumps(scenarios(rows), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
