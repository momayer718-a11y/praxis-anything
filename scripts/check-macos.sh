#!/bin/bash
# Standalone local checks; no install, client profile, model API, or publication.
set -euo pipefail
if [[ $(uname -s) != Darwin ]]; then
  printf 'This acceptance script requires macOS.\n' >&2
  exit 2
fi
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
export CARGO_TARGET_DIR="$PWD/target"
export CARGO_TERM_COLOR=never
unset BASH_ENV ENV
python3 -B tests/package_macos.py
python3 -B tests/select_macos.py
cargo fmt --all -- --check
cargo test --locked
cargo clippy --locked --all-targets -- -D warnings
cargo build --locked --release
binary="$CARGO_TARGET_DIR/release/praxis-next"
/usr/bin/xcrun lipo "$binary" -verify_arch "$(uname -m)"
python3 -B tests/mcp_stdio.py --binary "$binary"
python3 -B tests/mcp_lifecycle_stress.py --binary "$binary" --audit-fds
python3 -B tests/first_match.py "$binary"
python3 -B tests/projection_edges.py "$binary"
for suite in test_contract test_host test_stages test_focus; do
  python3 -B "tests/route_lab/$suite.py" "$binary"
done
python3 -B tests/route_lab/test_measurement.py
python3 -B tests/route_lab/test_endpoints.py
python3 -B tests/route_lab/test_fair.py
python3 -B tests/route_lab/test_receipt.py
python3 -B tests/route_lab/test_mixed_grade.py
python3 -B tests/route_lab/test_position.py
python3 -B tests/route_lab/test_window.py
python3 -B tests/route_lab/test_counting.py
python3 -B tests/route_lab/test_window_adapter.py "$binary"
python3 -B tests/route_lab/test_prompt_order.py
python3 -B tests/route_lab/test_guidance.py
python3 -B tests/route_lab/test_defer.py
python3 -B tests/route_lab/test_candidates.py "$binary"
python3 -B tests/route_lab/large_inputs.py --binary "$binary"
python3 -B tests/route_lab/controlled.py --suite candidates --binary "$binary" --folder "$PWD"
python3 -B tests/route_lab/controlled.py --suite signature --binary "$binary" --folder "$PWD"
python3 -B tests/route_lab/defer_inputs.py --binary "$binary"
python3 -B tests/route_lab/defer_summary.py --check docs/deferred-routing.json
python3 -B tests/route_lab/candidate_summary.py --check docs/candidate-routing.json
python3 -B tests/route_lab/candidate_summary.py --signature --check docs/signature-routing.json
python3 -B tests/route_lab/test_candidate_results.py
python3 -B tests/route_lab/test_public_results.py
python3 -B tests/route_lab/check_results.py --overview
python3 -B tests/route_lab/check_results.py
python3 -B tests/route_lab/test_results.py
for suite in test_json_grammar test_copy test_source_route test_source_focus test_physical_lines test_versions test_astra_session test_packet test_trial_book; do
  python3 -B "tests/route_lab/$suite.py"
done
python3 -B tests/route_lab/test_review_reader.py "$binary"
python3 -B tests/route_lab/trial_book.py
python3 -B tests/route_lab/trial_workload.py >/dev/null
(
  export PYTHONPATH="tests/dev_lab/lab:tests/route_lab"
  python3 -B tests/dev_lab/lab/test_methods.py
  python3 -B tests/dev_lab/lab/overview.py tests/dev_lab --quick --extended
  python3 -B tests/dev_lab/lab/review.py tests/dev_lab
  python3 -B tests/dev_lab/lab/prospective_report.py tests/dev_lab/prospective --quick
  python3 -B tests/dev_lab/lab/boundary_report.py tests/dev_lab/boundary --quick
  python3 -B tests/dev_lab/lab/paired_costs.py tests/dev_lab
)
