# Rechecking the routing trials

This is a research harness. Normal CLI and MCP operations use no model. All the
commands in the first section are local and work with Python 3.11 or later
without a checkout of the historical commits, an MLX installation or a login.

## Check the numbers

~~~sh
T=tests/route_lab
python3 -B "$T/trial_book.py"
python3 -B "$T/trial_workload.py"
python3 -B "$T/trial_pairs.py" repair 1.5B greedy object --bank public
python3 -B "$T/trial_pairs.py" recovery 1.5B strict lead --bank public
python3 -B "$T/trial_pairs.py" recovery 1.5B tolerant lead --bank public
python3 -B "$T/trial_pairs.py" cue 1.5B object lead --bank fresh transfer
python3 -B "$T/trial_pairs.py" strict 4B size task --bank fresh transfer
python3 -B "$T/trial_pairs.py" copy 1.5B task reference --bank confirmation --by-menu
python3 -B "$T/trial_pairs.py" guard 4B task guarded --bank confirmation --by-menu
python3 -B "$T/trial_pairs.py" source gpt-6-astra model task --bank engineering evaluation --sensitivity
python3 -B "$T/trial_pairs.py" source gpt-6-astra model adaptive --bank validation
python3 -B "$T/trial_pairs.py" source gpt-6-astra adaptive symbol --bank symbols
python3 -B "$T/trial_pairs.py" source gpt-6-astra adaptive symbol --bank symbols --counterexample
python3 -B "$T/trial_pairs.py" source gpt-6-astra model auto --bank mixed --sensitivity --per-order
python3 -B "$T/trial_pairs.py" source gpt-6-astra whole task --bank review
python3 -B "$T/trial_pairs.py" source gpt-6-astra model joined --bank recheck
python3 -B "$T/trial_pairs.py" source gpt-6-astra whole joined --bank unseen --sensitivity
python3 -B "$T/trial_pairs.py" packets gpt-6-astra solo task --bank fresh transfer
python3 -B "$T/trial_pairs.py" packets gpt-6-astra size_solo task --bank confirmation --sensitivity --per-order
python3 -B "$T/trial_pairs.py" warm gpt-6-astra solo task --bank confirmation
~~~

The 1,013 GPT threads cover 131 distinct questions, counting each
source, review or receipt question only once across the experiments.
The 3,948 local sessions use the 1.5B and 4B models. Each local session
has one scored answer. There are 1,197 GPT answers because some sessions
produce three answers.

The [tab-separated ledger](routing-trials.tsv) has one row per measured session.
It separates the [local decoder trials](ROUTING_STRICT.md) from the
[GPT-6 Astra trials](ROUTING_ASTRA.md). The [earlier 9,772 attempts](ROUTING_EVALUATION.md)
remain in their original reports. Some questions are intentionally repeated.

| Study | Question sets | Orders | Sessions | Scored answers |
| --- | --- | ---: | ---: | ---: |
| greedy | 80 + 24 + 24, two policies, repeated control | 2 only | 256 | 256 |
| object | Same tasks with an object grammar | 1–2 | 512 | 512 |
| cue | 24 + 42, an input prefix with the same grammar | 1–2 | 264 | 264 |
| strict | 42, two local models, four policies | 1–4 | 1,344 | 1,344 |
| copy | 42, two local models, four policies | 1–2 | 672 | 672 |
| copy | 18 confirmation tasks, two models, four policies | 1–4 | 576 | 576 |
| guard | Same 18 confirmation tasks, two models, three policies | 1–3 | 324 | 324 |
| source | 24 initial, 12 validation, 8 new symbol questions plus 1 regression, 9 change reviews | 1–3 | 486 | 486 |
| source | 12 mixed maintenance questions, 16 other source files | 1–3 | 108 | 108 |
| source | 9 review repeats and 6 independent change reviews, new menu | 1–3 | 135 | 135 |
| packets | 42, single or joint reports | 1–2 | 140 | 252 |
| packets | 18 confirmation tasks, four combinations | 1–2 | 96 | 144 |
| warm | Same 18, two combinations on persistent clients | 1–2 | 48 | 72 |
| Total | 85 runs | | 4,961 | 5,145 |

### Reading the ledger

- `study`, `bank`, `model`, `order` and `step` together identify a session.
  `arm` records the policy. `cases` lists one or three question IDs in requested
  order (`r1`, `r2`, `r3` for triples), joined by a vertical bar. Local IDs begin with the task block.
- `bare`, `correct`, `evidence` and `passed` contain one 0 or 1 per question.
  A pass requires the expected types and values, enough evidence, strict JSON
  and compliance with the read budget. For joint reports the outer JSON and
  complete ID set must be valid before any question can pass. The reference
  policy additionally requires the exact source pointers when constrained.
- `input` includes every prompt turn and `output` includes reasoning tokens
  where reported. Add them for total tokens. Subtract `cached` once for fresh
  tokens. Local cached tokens are exact in-conversation prefix reuse. GPT
  cached tokens come from the service and may include cross-request caching.
  `reasoning` is already included in output. No number here represents a bill.
- `wall_us` is elapsed microseconds. `reads` counts metered operations on local
  models and initial views plus tool requests on GPT, including rejected
  requests. `events` counts local generation turns or GPT usage notifications.
  The latter are not necessarily distinct inference calls.
- `choices` is the number of distinct nonempty options when a finite choice
  set was active. The empty object remains possible. `abstain` and `fallback`
  indicate an explicit abstention and an encoding fallback respectively.
  `source_match` is 1 or 0 for active reference choices and a dash otherwise.
  An unrecognized copy request with no menu stays in the denominator.

`trial_pairs.py` compares the named candidate with the preceding baseline.
Savings use one minus the ratio of sums, including time and tokens spent on
failures. The lists of gains and losses match question and order. `distinct_gained` and `distinct_lost` count each question at
most once on each side, even when it changed in multiple orders. The repair
comparison uses the repeated greedy control and the grammar run at order 2.
Select `--route static` for its size-based policy on `public` and `--route
manual` for the planner controls on `remind` or `check`. In the symbols bank,
the default is the eight unseen tasks. `--counterexample` selects only the
previously observed failure in efficiency.

The separate `recovery` check matches public question IDs across the greedy
and input-prefix runs at order 2. Their shuffles differ. Both versions of
the check count the same 24 greedy replies. The tolerant baseline requires
correct values and sufficient evidence and ignores the original wrappers.
The candidate always needs bare JSON. These are alternate grades for the
same data and add no new sessions to the ledger.

For joint reports, costs are charged once per session. The delivery calculation
assumes three jobs ready together, sequential service for singletons, and
delivery of the complete JSON before any job in a report is available. It
excludes any wait to gather a group. The median and p95 outside the delivery
section describe whole sessions, which have different numbers of answers.

Use `--per-order` to see whether elapsed time and token savings keep the
same sign in each rotation and whether any previously passing answer was
lost. A positive net change in passes can coexist with a nonempty list
of individual losses.

Use `--by-menu` for the `literal`, `reference` or `guarded` candidate to
split each comparison by its actual number of nonempty answer choices.
No menu includes ineligible cases and encoding fallbacks. One choice
still permits abstention. The two arms keep identical question IDs and
orders inside each group. This breakdown is descriptive. The primary
comparison still includes all tasks.

The `paired_costs` field counts strict cost reductions for the same question
and order. `both` counts pairs that used fewer tokens and less elapsed time.
`both_all_passed` additionally requires all answers on both sides to pass.
Ties are excluded from the reductions. In packet and warm studies a unit
is a whole group of three in one order. A grouped thread is compared with
the sum of the corresponding single threads.

`--sensitivity` resamples whole questions with all repeat orders together.
In the packets and warm studies, all three questions stay together even
when comparing two single-question policies. Before sampling, the script
orders the groups by their first appearance after sorting by bank, order and
step. With seed 77017 the procedure sorts 5,000 resampled savings and trims
125 from each tail. It also reports the range after removing one unit at a
time. Repeated generations and multiple questions on one source file are
correlated. This describes
sensitivity to this specific mix of tasks. It cannot establish a population
success rate or a causal cache effect.

Total time is the sum of per-session wall clocks including unsuccessful
attempts. A local clock covers the reads, prompt assembly, inference and
answer assembly after loading and warm-up. A cold GPT clock covers evidence
selection, client start, thread setup, any tool requests, generation and client
shutdown. A warm GPT clock covers evidence selection through unsubscribe.
Preparation of immutable fixtures and final grading are outside these clocks.
Only one local model and one GPT client ran at a time in their respective
experiments. Local and remote work often overlapped. System load, service
latency and cache hits can vary between rotations, so the savings measure
the observed runs. No concurrent-service or queueing estimate is implied.

[trial_workload.py](../tests/route_lab/trial_workload.py) adds measured costs
from the last three GPT sets. It always uses all 12 mixed source questions,
all six new reviews and all 18 new receipt questions, including every repeat.
The two reference policies, in that order of sets, are `model / model / size_solo`
and `whole / whole / solo`. The candidates use `auto / joined / solo` for
individual responses or `auto / joined / task` for grouped receipts. The output
pairs all 90 attempts. Its `one_per_question` section divides each set's
totals by its order count before adding them, giving each of the 36 questions
equal weight. The scenarios reuse observations and add no new sessions.

These checks verify arithmetic and design constraints. Only a local replay
with the private logs can re-check prompts, raw responses and visible evidence.
The numeric file cannot authenticate model identity or independently verify
a timer. Do not commit account state or raw session transcripts.

## Recreate the inputs

Use a full Git clone, a release build, and new private output directories.
The source banks and three new receipt banks use revision
`5f2b39c78252e923045be85df525eda9899d862e`. The older public bank uses
`1d5a2211c55f9282a4b10c25ff0f528eb9d14270`. Change reviews use parent and
child blobs pinned in [review_cases.py](../tests/route_lab/review_cases.py)
and [reviewmore_cases.py](../tests/route_lab/reviewmore_cases.py).
The drivers verify the inputs before starting the timer. The offline
`--coverage` option checks the citations included in each source view
before an optional follow-up. It checks `task`, `adaptive`, `symbol` and `auto`
offline. Live tool menus vary by study. It excludes the repeated `lookup-streams`
question from the symbols bank. This tests static evidence, not the
quality of a model answer.

~~~sh
# Bash, from the repository root
set -euo pipefail
cargo build --release --locked
T=tests/route_lab
BIN="$PWD/target/release/praxis-next"
RUN="$(mktemp -d)"
for bank in fresh transfer confirmation; do
  python3 -B "$T/strict_study.py" --bank "$bank" --binary "$BIN" \
    --folder "$RUN/$bank" --freeze-from "$PWD"
done
python3 -B "$T/public_inputs.py" "$BIN" "$RUN/public"
python3 -B "$T/guidance_inputs.py" "$BIN" "$RUN/check"
python3 -B "$T/prepare.py" --binary "$BIN" --run "$RUN/remind"
for bank in engineering evaluation validation symbols mixed; do
  python3 -B "$T/source_study.py" --repo "$PWD" --bank "$bank" --coverage
done
for bank in review recheck unseen; do
  python3 -B "$T/review_study.py" --repo "$PWD" --binary "$BIN" --bank "$bank"
done
~~~

Newly collected timing fields in the 80-question corpus can differ. Keep a
single capture for all policies. The release checks do not start any of
the live experiments below.

## Repeat local MLX sessions

For the tested versions and model revisions, see the [local model environment](ROUTING_EVALUATION.md).
Set `MODEL15` and `MODEL4` to the two existing local model directories. Activate
the MLX environment before the commands below. Verify the model directories
and revisions first. The ledger uses run names and the mirror flag to label
local models. It does not verify weights. The optional tests exercise the
real ByteLevel tokenizers and synthetic logits without loading model weights.

~~~sh
python3 -B "$T/check_json_decoder.py" "$MODEL15" "$MODEL4"
python3 -B "$T/check_choice.py" "$MODEL15" "$MODEL4"
~~~

Each live invocation starts a local model. The commands below give the filenames
used by the ledger. The example keeps the set order fixed and varies which
model goes first. The published strict runs put the 1.5B model first on orders 1
and 4 and the 4B model first on orders 2 and 3. Run only one local model at a
time. The two-policy greedy repeat uses only order 2.

~~~sh
for bank in remind check public; do
  case "$bank" in
    remind) flags=(--suite fair --guidance reminder) ;;
    check) flags=(--suite independent --guidance reminder) ;;
    public) flags=(--suite public) ;;
  esac
  runner=(python3 -B "$T/controlled.py" --binary "$BIN" --folder "$RUN/$bank" "${flags[@]}")
  "${runner[@]}" --model "$MODEL15" --mirror --order 2 --out "$RUN/repeat-$bank-2.jsonl"
  for i in 1 2; do
    "${runner[@]}" --model "$MODEL15" --mirror --order "$i" --json-object \
      --out "$RUN/decoder-$bank-$i.jsonl"
  done
  "${runner[@]}" --replay "$RUN/repeat-$bank-2.jsonl" "$RUN"/decoder-"$bank"-*.jsonl
done

for bank in public fresh transfer; do
  runner=(python3 -B "$T/lead_study.py" --binary "$BIN" --bank "$bank" --folder "$RUN/$bank")
  for i in 1 2; do
    "${runner[@]}" --model "$MODEL15" --order "$i" --out "$RUN/lead-$bank-$i.jsonl"
  done
  "${runner[@]}" --replay "$RUN"/lead-"$bank"-*.jsonl
done

for study in strict copy; do
  for i in 1 2 3 4; do
    sequence=(small model)
    if [[ "$i" = 2 || "$i" = 3 ]]; then sequence=(model small); fi
    for label in "${sequence[@]}"; do
      flags=(--model "$MODEL4")
      if [[ "$label" = small ]]; then flags=(--model "$MODEL15" --mirror); fi
      for bank in fresh transfer confirmation; do
        if [[ "$study" = strict && "$bank" = confirmation ]]; then continue; fi
        if [[ "$study" = copy && "$bank" != confirmation && "$i" -gt 2 ]]; then continue; fi
        runner=(python3 -B "$T/${study}_study.py" --binary "$BIN" --bank "$bank" --folder "$RUN/$bank")
        dest="$RUN/$study-$bank-$label-$i.jsonl"
        "${runner[@]}" --order "$i" "${flags[@]}" --out "$dest"
        "${runner[@]}" --replay "$dest"
      done
    done
  done
done

runner=(python3 -B "$T/copy_study.py" --guarded --bank confirmation --binary "$BIN" --folder "$RUN/confirmation")
for i in 1 2 3; do
  sequence=(small model)
  if [[ "$i" = 2 ]]; then sequence=(model small); fi
  for label in "${sequence[@]}"; do
    flags=(--model "$MODEL4")
    if [[ "$label" = small ]]; then flags=(--model "$MODEL15" --mirror); fi
    dest="$RUN/guard-confirmation-$label-$i.jsonl"
    "${runner[@]}" --order "$i" "${flags[@]}" --out "$dest"
    "${runner[@]}" --replay "$dest"
  done
done
~~~

Each model invocation uses three untimed warm-up prompts. A new question
starts with an empty model history. Exact shared-prefix reuse is allowed
inside one conversation. The optional decoder changes valid next tokens
before sampling. The raw generated bytes are still graded by the strict
parser. Hitting a length cap, repeating a key, giving a wrong type or
missing the required evidence can still fail.

## Repeat GPT sessions

**The following commands send public study inputs to OpenAI and consume the
caller's account allowance.** Set `CODEX_BIN` to a trusted, already authenticated
Codex executable with support for isolated dynamic tools in the experimental
app-server protocol. The tested client reported `0.180.0-alpha.5.1`. A different
build or account may reject the requested model or isolation flag. No API key
or custom endpoint is required by this driver. All turns request `gpt-6-astra`
at low reasoning effort. The reader rejects mismatched tool requests and
checks that every usage increment reproduces the cumulative report.

To run one order of the 12 validation questions, use the following command.
This creates 36 independent threads. To validate inputs for this example
without inference, omit both `--codex` and `--out`. The warm driver requires
an explicit replay or live run. Replay uses only saved local replies.

~~~sh
runner=(python3 -B "$T/source_study.py" --bank validation --repo "$PWD")
"${runner[@]}" --order 1 --codex "$CODEX_BIN" --out "$RUN/verify-validation-1.jsonl"
"${runner[@]}" --replay "$RUN/verify-validation-1.jsonl"
~~~

The table lists the full design, including that example. Substitute the
bank name and order number for `BANK` and `N`. For each live run add
`--order N --codex "$CODEX_BIN" --out "$RUN/FILENAME"`. For local replay use
`--replay "$RUN/FILENAME"` instead. Run from the repository root. Do not reuse
an existing output file for a different trial.

| Script under `tests/route_lab` | Common flags | Banks | Orders | Filename |
| --- | --- | --- | --- | --- |
| `source_study.py` | `--repo . --bank BANK` | engineering, evaluation | 1–3 | `gpt-BANK-N.jsonl` |
| `source_study.py` | `--repo . --bank BANK` | validation | 1–3 | `verify-validation-N.jsonl` |
| `source_study.py` | `--repo . --bank BANK` | symbols | 1–3 | `symbol-symbols-N.jsonl` |
| `source_study.py` | `--repo . --bank BANK` | mixed | 1–3 | `auto-mixed-N.jsonl` |
| `review_study.py` | `--repo . --binary "$BIN"` | review | 1–3 | `review-review-N.jsonl` |
| `review_study.py` | `--repo . --binary "$BIN" --bank BANK` | recheck, unseen | 1–3 | `joined-BANK-N.jsonl` |
| `receipt_packets.py` | `--bank BANK --folder "$RUN/BANK" --binary "$BIN"` | fresh, transfer, confirmation | 1–2 | `packet-BANK-N.jsonl` |
| `warm_study.py` | `--folder "$RUN/confirmation" --binary "$BIN"` | confirmation | 1–2 | `warm-confirmation-N.jsonl` |

The original task-based review shows both texts when the combined UTF-8 size
is at most 1,536 bytes. Otherwise it shows a unified diff with up to ten lines
of context on either side of each change. The two later banks add a
full-context view to the same menu for all three policies. The `recheck`
bank repeats the original questions. `unseen` uses six other file pairs.
The later client checks the thread, turn and tool call before invoking the
host. The warm process, second review and mixed source experiments use this check.
Older cold runs used one process per question and were replayed with the
same grading and cumulative usage checks.

The warm driver also records a `.client.json` summary for each order.
It initializes one process and opens and unsubscribes a new empty thread
per measured session. Its task times include the thread lifecycle. Shared
process launch, shutdown and work between sessions are recorded separately.
All other GPT arms start a process per session. They count process launch,
the initial evidence view, model calls, follow-up tools and process exit.

After replaying the individual runs, collect a fresh ledger into a new path.
This requires the complete set of 85 JSONL files and both warm client summaries.
It does not read credentials or invoke a model.

~~~sh
python3 -B "$T/trial_book.py" --record "$RUN" --out "$RUN/recomputed.tsv"
python3 -B "$T/trial_book.py" --check "$RUN/recomputed.tsv"
python3 -B "$T/trial_pairs.py" source gpt-6-astra model auto --bank mixed --ledger "$RUN/recomputed.tsv"
python3 -B "$T/trial_workload.py" --ledger "$RUN/recomputed.tsv"
~~~

A fresh model run can produce different answers, usage and timings. The public
results retain every finished attempt within the stated design. Setup probes,
format checks on synthetic scores and a 72-attempt local prompt pilot on the
first 24 new receipts are excluded. Those receipts are development data. The
later 18 confirmation receipts were frozen separately.
