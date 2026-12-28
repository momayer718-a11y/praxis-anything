#!/bin/bash
# Reconstruct release data using only a checkout, the local toolchain and its offline cache.
set -euo pipefail
if (( $# > 1 )) || [[ $# = 1 && "$1" != --replay ]]; then
    echo "usage: bash tests/dev_lab/reproduce.sh [--replay]" >&2
    exit 2
fi
cd "$(dirname "$0")/../.."
work=$(mktemp -d "${TMPDIR:-/tmp}/praxis-study.XXXXXXXX")
result_dir=$(cd "$work" && pwd -P)
printf 'Analysis directory %s\n' "$result_dir"
D=tests/dev_lab
export PYTHONPATH="$D/lab:tests/route_lab"
export PYTHONDONTWRITEBYTECODE=1
export CARGO_NET_OFFLINE=true
(cd "$D" && shasum -a 256 -c SHA256SUMS)
opt=()
if [[ "${1:-}" = "--replay" ]]; then
    opt=(--replay)
    # Resolve the compiler before the sandbox replaces HOME.
    sysroot=$(rustc --print sysroot)
    test -x "$sysroot/bin/rustc"
    export PATH="$sysroot/bin:$PATH"
    export PRAXIS_DEV_LIBS="$result_dir/deps"
    if [[ ! -d "$PRAXIS_DEV_LIBS" ]]; then
        python3 -B "$D/lab/dependencies.py" --repo . --output "$PRAXIS_DEV_LIBS"
    fi
fi
python3 -B "$D/lab/test_methods.py"
python3 -B "$D/lab/overview.py" "$D" --out "$result_dir/combined.json"
python3 -B "$D/lab/overview.py" "$D" --extended --out "$result_dir/continued.json"
python3 -B "$D/lab/review.py" "$D" --out "$result_dir/review-costs.json"
python3 -B "$D/lab/fallback.py" "$D" --repo . --out "$result_dir/fallback-costs.json"
python3 -B "$D/lab/gate.py" verify --repo . --base "$D" --data "$D" --summary "$result_dir/gate-metrics.json"
python3 -B "$D/lab/evidence.py" --base "$D" --repo . ${opt[@]+"${opt[@]}"}
python3 -B "$D/lab/transfer.py" verify --repo . --base "$D/transfer" ${opt[@]+"${opt[@]}"}
python3 -B "$D/lab/prospective.py" verify --repo . --base "$D/prospective" --policy "$D/first-round-policy.json" ${opt[@]+"${opt[@]}"}
python3 -B "$D/lab/spot_checks.py" "$D/prospective" --repo . --policy "$D/first-round-policy.json" ${opt[@]+"${opt[@]}"}
python3 -B "$D/lab/prospective_repair.py" verify "$D/prospective" --repo . --policy "$D/first-round-policy.json" ${opt[@]+"${opt[@]}"}
python3 -B "$D/lab/later_check.py" "$D/prospective" --repo . --policy "$D/first-round-policy.json" ${opt[@]+"${opt[@]}"}
python3 -B "$D/lab/boundary.py" verify --repo . --base "$D/boundary" --policy "$D/first-round-policy.json" ${opt[@]+"${opt[@]}"}
python3 -B "$D/lab/direction_check.py" "$D/boundary" --repo . --policy "$D/first-round-policy.json" ${opt[@]+"${opt[@]}"}
python3 -B "$D/lab/boundary_report.py" "$D/boundary" --out "$result_dir/boundary.json"
python3 -B "$D/lab/prospective_report.py" "$D/prospective" --out "$result_dir/prospective.json"
python3 -B "$D/lab/paired_costs.py" "$D" --out "$result_dir/paired-costs.json"
for family in primary transfer; do
    if [[ "$family" = "primary" ]]; then
        base="$D"; root="$D/plan"; suffix=""
    else
        base="$D/transfer"; root="$base"; suffix=2
    fi
    python3 -B "$D/lab/challenge.py" --repo . --root "$root" --files "$D/challenges" --data "$base" ${opt[@]+"${opt[@]}"}
    opts=(--repo . --base "$base" --data "$base" --root "$root" --family "$family" --feedback "$D/feedback" --challenges "$D/challenges")
    python3 -B "$D/lab/recovery.py" verify "${opts[@]}" --output "$D/recovery$suffix" ${opt[@]+"${opt[@]}"}
    python3 -B "$D/lab/recovery.py" verify "${opts[@]}" --previous "$D/recovery$suffix" --output "$D/notes$suffix" ${opt[@]+"${opt[@]}"}
done
python3 -B "$D/lab/result_hashes.py" "$result_dir" --verify "$D/results.json"
echo "All requested release checks passed"
