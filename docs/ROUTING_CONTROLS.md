# Controls for task-driven prefetch

The installed executable does not choose the model, start inference or select
a file for the caller. These source-tree experiments test when a **host**
should fetch evidence for an already authorized file. The two models are
local, four-bit MLX builds. Nothing here changes a client profile.

## What changes between comparisons

See the [planning prompt results](ROUTING_GUIDANCE.md) for the two
prompt variants and the separate 24-question check. The
[initial equal-budget result](ROUTING_EVALUATION.md#equal-native-call-limits)
helps explain why the planning example was tested.

| Set | Questions | Initial policies | Orders per model | Maximum reads |
|---|---:|---|---:|---|
| fair | 80 | model plan, task prefetch | 2 | 2 |
| mixed | 24 | model plan, both ends, sample and focus, conservative selector | 4 | 2 to 4, depending on policy |
| position | 32 | model plan, both ends, conservative selector, revised selector | 4 | 2 |
| window | 36 | model plan, size alone, task and size | 3 | 2 |
| fair with `--prompt-order` | same 80 | request first, evidence first | 2 | 2 |
| window with `--prompt-order` | same 36 | request first, evidence first | 2 | 2 |
| fair with `--guidance` | same 80 | model plan, task prefetch | 2 per prompt | 2 |
| independent | 24 | model plan, task prefetch | 2 per prompt | 2 |

The 80-question control reuses the standalone inputs. The four smaller
sets have separate inputs. The two four-way comparisons use all four
positions and all ordered adjacent pairs within each question. The
three-way comparison uses balanced rotations. The two-way comparison
swaps the order for every question. Each order shuffles the tasks.

- **Fair access.** The model can explicitly ask for `{"op":"focus"}`.
  The host applies the same original question, file, and options as
  prefetch. Both paths spend one native call and, for an authorized
  ordinal lookup, a second if available. Failed native calls count.
  A larger file triggers a warning without disclosing its exact size.
  The first prompt and number of remaining reads change with the
  chosen policy. A model can issue at most two requests in three turns.
- **Mixed.** The first test of selection on mixed requests uses pinned
  source content from `9435f7f`. All arms expose the same on-demand
  operations. The initial work is additional to two model requests.
  The earlier sample-and-focus arm can use two initial reads. This
  comparison does not isolate the effect of an equal read budget.
- **Position.** After inspecting failures on the 24 inputs we changed
  how the selector finds positions independently of answer formatting.
  One new set uses original Markdown, Rust and text examples. Every
  arm can request one item, both ends, an explicit one-based ordinal,
  a unique middle row or top-level metadata. An even array has no
  unique middle. A grammar miss costs no read.
- **Window.** The last test adds a stronger size-only baseline. For
  inputs up to 512 raw bytes it reads the whole file. Otherwise it
  provides a 1,024-byte window with metadata, array length, and the
  first, last and unique middle entries. Each entry is tried in that
  order and retained only if the cumulative serialized result fits.
  The task-driven policy can choose a smaller or differently
  located item before applying this size rule. A failed lookup never
  triggers an automatic second read. The model can explicitly request
  the same window or typed reads.
- **Prompt placement.** The automatic policy makes the same first read
  in both arms. After a successful prefetch the second arm puts the
  evidence before the request, keeping the system instruction, message
  contents, roles and budgets identical. A failed prefetch keeps the
  planning conversation unchanged. Subsequent choices may differ. This
  diagnostic reuses the 80 and 36 questions. It adds no independent tasks.
- **Planning example.** After observing failures in the first fair order,
  we tested whether a clearer tool request would help. The example tells
  a planner that the file is already bound and shows the valid request
  `{"op":"focus"}`. Both policies see it if they need an initial tool
  decision. A successful prefetch skips that decision.
- **Answer reminder.** This keeps the same planning example and appends
  a short JSON reminder to complete tool results. The extra sentence is
  charged to the prompt. There is no repair pass or relaxed parser.

The independent set tests the plain, example and reminder prompts on the
same 24 new questions. The earlier set reuses its original fair runs for
the plain condition. The two prompt variants were fixed before reviewing
the independent questions. The new inputs came from public revision
`a8baa96`. They comprise 18 command receipts, three source files for
first-line searches and three short excerpts. Twelve questions are in
English and twelve in Chinese. One duplicate receipt was replaced before
inference. The final 24 input digests are disjoint from all 184 distinct
inputs in the preceding studies. Source files can recur in different views.

The model sees the same menu within a comparison. Selection never receives
a task ID, a reference path or an expected answer. All fixtures in these
tests are fully disclosable. The study driver is not an authorization
layer. The optional methods in `scripts/route_receipt.py`,
`scripts/route_position.py` and `scripts/route_window.py` require host
grants and stable, trusted v2 receipts. The window has a separate grant.
A hint cannot grant access. Never derive authority from the model reply.

## Evidence and counting

A pass requires a JSON object with exactly the correct output keys, types
and values, plus visible evidence for the required facts. One bare JSON
fence is accepted. Strict scores reject a fence on any turn. On mixed
receipts the grader verifies values against the source and checks the
length for questions about the middle or last row. Selecting a guessed
index alone is insufficient. The fair control also checks the first
function's kind, first-match literal and terminal array boundary.
Repeated trials are timing checks on the same questions.

Every logged attempt includes hashes of prompts and tool receipts and
the model replies needed for replay. Keep this directory private. In
`fair`, count `native_calls` for actual CLI invocations. In `position`
and `window`, count `reads` for metered local operations. The generic
`tools` statistic counts host actions, including refusals. It can differ
from either count. A common limit on calls does not equalize bytes read,
bytes returned, parsing work or inference time. For example, a window
can return up to 1,024 serialized bytes and a whole-read response up
to 4,096 bytes.

## Results on mixed questions

Each model ran the 24 questions four times with all four policies, for
768 attempts. The first conservative selector initiated a useful read on
only five inputs and deferred 19. On every deferral, both it and the
planner saw the same prompt and produced the same replies. The values
below compare the selector to model planning. Pass counts and tokens
are per order. Elapsed changes include all four orders and failures.

| Model | Planner → selector | Both ends | Sample and focus | Logical saved | Fresh saved | Total time saved |
|---|---|---:|---:|---:|---:|---:|
| 4B | 13 → 14 of 24 | 8 | 10 | 13.49% | 9.39% | 8.88% |
| 1.5B | 7 → 6 of 24 | 3 | 7 | 10.81% | 4.77% | 0.89% |

Always returning both ends was cheaper. For 4B the selector used
11,065 fresh tokens against 7,934 for both ends, gaining seven passes
and losing one. For 1.5B it used 9,962 against 8,476, gaining five
and losing two. The number of
reads allowed differed by policy. No arm passed any of the four
middle-row questions. This motivated testing explicit position and
length support on different inputs with the same two-read limit.

### Explicit positions

On 32 new receipts, all four policies paid for the initial operation
within a two-read limit. The revised selector changed the initial
conversation on 14 of the 32 questions compared with planning. It
deferred 18. All four orders yielded the same grades and tokens,
giving 1,024 attempts. Savings compare the revised selector to the
planner. Negative savings mean extra work.

| Model | Plan | Both ends | Conservative | Revised | Logical saved | Fresh saved | Total time saved |
|---|---:|---:|---:|---:|---:|---:|---:|
| 4B | 17 | 15 | 19 | 22 | 25.97% | 13.01% | 14.38% |
| 1.5B | 1 | 8 | 5 | 11 | 16.51% | −2.27% | 5.98% |

The winning policy depended on the question. On the 16 questions
about the first, last or both entries, fixed endpoint reads beat
revised selection 15 to 10 for 4B and 8 to 4 for 1.5B. On the other
16 questions, fixed endpoint reads passed none. The revised selector
passed 12 and 7. On the four questions about a unique middle entry,
it passed 2 and 1, respectively. One 4B regression came from recognizing
only the last item in a request for both the opening and closing headings.
The subsequent adapter defers that partial match to a broader policy
only if the host has explicitly authorized it.

Relative to fixed endpoint reads the revised selector lost five
previously passing questions on each model. It took 14.88% longer on
4B and 4.46% longer on 1.5B. Its fresh usage rose 10.60% and fell
4.11%, respectively.

### Does the task add value over file size alone?

The last 36-receipt comparison used a new, balanced set of synthetic
sources. It included 12 receipts per size tier, with six questions in
each language per tier. The three policies ran in three rotations on
both models, for 648 attempts. The static policy returned either a
whole short file or a bounded view. The task policy tried an explicit
position or metadata request before the same size-based fallback.

| Model | Policy | Passed | Bare JSON passes | Logical | Fresh | Total seconds |
|---|---|---:|---:|---:|---:|---:|
| 4B | Planner | 7/36 | 7 | 37,010 | 19,882 | 467.30 |
| 4B | Size | 20/36 | 20 | 19,701 | 17,803 | 384.01 |
| 4B | Task and size | 26/36 | 26 | 18,257 | 16,830 | 366.96 |
| 1.5B | Planner | 2/36 | 2 | 26,076 | 14,249 | 150.56 |
| 1.5B | Size | 8/36 | 2 | 17,437 | 17,437 | 159.48 |
| 1.5B | Task and size | 15/36 | 6 | 16,460 | 16,460 | 155.65 |

Passes and tokens are per order. Times sum all three orders. Compared
with size alone, 4B gained six passes and 1.5B gained seven, with zero
losses. Logical tokens fell 7.33% and 5.60%, fresh tokens fell 5.47%
and 5.60%, and total time fell 4.44% and 2.40%. Median-based time fell
4.07% and 2.98%. Across the three orders, 4B saved 4.30%, 4.47% and
4.58% of time. The 1.5B model saved −2.93%, 6.50% and 3.65%.
Against model planning it took 3.38% longer and used 15.52% more fresh
tokens. It passed 15 new questions and lost both planner successes.

Only ten initial responses changed. They covered four explicit ordinals,
two middle entries, two metadata requests, one last entry and one pair.
On these ten questions, 4B went from 4 to 10 passes and 1.5B from 2
to 9. Fresh use fell 20.60% and 20.18% on that subset. The other 26
questions had identical prompts, replies and tokens within each model.
Their total time still rose by 0.31% and 6.19%. Small differences in
elapsed time can arise even when the observed model conversation matches.
As a separate timing check, omit the single question with the slowest
attempt on either path across all rotations. The remaining 35 questions
saved 4.52% and 1.92% of time, respectively. The main totals include
every attempt.

The following breakdown uses 12 receipts per tier and the same size
baseline throughout. Fresh tokens are per rotation. Seconds include
all three rotations. The largest files account for most of the time
savings. These tiers contain different tasks, so the result does not
establish a latency threshold.

| Model | Raw bytes | Passes | Fresh tokens | Seconds | Time saved |
|---|---|---|---|---|---:|
| 4B | ≤512 | 5 → 8 | 5,269 → 4,963 | 114.39 → 114.72 | −0.29% |
| 4B | 513–4,096 | 7 → 8 | 6,619 → 6,412 | 129.06 → 127.27 | 1.39% |
| 4B | >4,096 | 8 → 10 | 5,915 → 5,455 | 140.56 → 124.97 | 11.09% |
| 1.5B | ≤512 | 3 → 6 | 5,491 → 5,190 | 52.31 → 52.41 | −0.20% |
| 1.5B | 513–4,096 | 0 → 1 | 5,940 → 5,689 | 50.95 → 55.31 | −8.55% |
| 1.5B | >4,096 | 5 → 8 | 6,006 → 5,581 | 56.22 → 47.92 | 14.75% |

The [host example](ROUTING.md#compare-two-authorized-first-reads)
exposes the two policies as `size` and `task`. To compare all 72
initial reads against the study driver without an inference run, use
`python3 -B tests/route_lab/test_window_adapter.py target/release/praxis-next`.
This checks the evidence and its presentation before the study adds the
remaining-read message.

### Where to put the evidence

Swapping the two initial user messages changed 74 of the 80 first
prompts on the fair set and all 36 on the window set. The other six
started with the same planning prompt. The two rotations reproduced
the same grades for each layout across 928 attempts. In the table the
request comes first on the left and evidence comes first on the right.
Only the content order changes. The initial read stays the same.

| Set | Model | Passed | Bare JSON passes | Logical saved | Fresh saved | Total time saved |
|---|---|---:|---:|---:|---:|---:|
| Fair, 80 | 4B | 74 → 71 | 74 → 71 | 0.01% | 0.01% | −0.42% |
| Fair, 80 | 1.5B | 27 → 37 | 25 → 23 | 4.52% | 3.54% | 12.91% |
| Window, 36 | 4B | 26 → 26 | 26 → 26 | 12.84% | 5.45% | 6.02% |
| Window, 36 | 1.5B | 15 → 12 | 6 → 4 | 1.06% | 1.06% | 3.86% |

On the fair set with 4B, one answer improved and four regressed. With 1.5B, 17
improved and seven regressed. The latter model finished without a
usable object on 15 questions, down from 37. Passes that depended on
stripping a JSON fence rose from two to 14. Requiring bare JSON reversed
the direction of the change. The 1.5B model generated 29.37% fewer
output tokens in total. On the 20 questions both layouts passed it
took 14.10% longer. This subset is selected after observing outcomes.

On the window set the 4B model made three fewer follow-up reads.
Evidence coverage fell from 33 to 31. Two answers improved and two
regressed. On 1.5B, four improved and seven regressed. Among the eight
questions both layouts passed it took 10.31% longer. The placement
effect depended on the model, task set and permitted response format.
The default workflow keeps the request first.

## Check the published numbers

The [aggregate file](standalone-routing.json) records model revisions,
input manifest digests, policy totals for every order and paired changes.
From the repository root, run this with Python 3 using only its standard
library.

~~~sh
python3 -B tests/route_lab/check_results.py --table
python3 -B tests/route_lab/check_results.py --per-pass
python3 -B tests/route_lab/check_results.py --overview
~~~

The first command prints paired changes, including both pass rules. The
second divides all observed costs by the number of successes on each path.
An arm with zero successes shows `NA`. Strict scoring uses the same traces
and costs. A client that stops immediately on a fenced reply would need a
separate measurement.

The third command checks all six adjacent reports, including
[miss notices](deferred-routing.json), [large-file recovery](candidate-routing.json)
and [explicit tool arguments](signature-routing.json). The
[repository](repository-routing.json) and [counting](counting-routing.json)
reports add per-question measurements.
It prints mean passes per order, mean bare-JSON passes and percent savings
over all paired attempts. Negative savings indicate increases. The
`explicit_signature` follow-up reuses the 24 large-file questions.
The 24 miss-notice inputs and the 24 independent planning questions
are separate sets. The [repository test](ROUTING_REPOSITORY.md) uses
24 additional receipts. Its counting check reuses the four ordinal
questions. Do not average these rates across studies.

The main aggregate check expects both models, every policy and all
15 original comparisons. It
recomputes batch totals and the main rates from the reported counts,
checks that passes, gains and losses agree, and checks token accounting.
It cannot re-grade responses or verify a stopwatch reading. For that
level of inspection, repeat the experiment and keep the original traces.

The `auto` column is the candidate for that study. `manual` means the
model plans the first read. `full` starts with an attempted whole read,
`fixed` supplies both ends, and `static` uses file size. In the endpoint
and mixed comparisons `prior` uses the earlier sample and focus policy.
In the position study it uses the conservative endpoint selector. In a
placement study `prior` puts the request first and `auto` puts successful
evidence first. Counts named `attempts` include all rotations.

## Run locally

Use the [standalone preparation instructions](ROUTING_EVALUATION.md)
with a complete Git clone. Retain the same `BIN`, `T` and `RUN`. This
step generates three additional datasets once, independently of the
models. All commands below use Bash.

~~~sh
python3 -B "$T/mixed_inputs.py" --old "$BIN" --folder "$RUN/mixed"
python3 -B "$T/position_inputs.py" "$BIN" "$RUN/position"
python3 -B "$T/field_inputs.py" "$BIN" "$RUN/window"
~~~

The first group uses the existing standalone run directory. The others
use their own data directories. A command without `--model` or `--replay`
validates the comparison without loading a model.

~~~sh
for suite in fair mixed position window; do
  folder="$RUN/$suite"
  if [[ "$suite" == fair ]]; then folder="$RUN"; fi
  python3 -B "$T/controlled.py" --suite "$suite" --binary "$BIN" --folder "$folder"
done
~~~

Set `MODEL` to the first model directory, `LABEL=qwen3` and
`mirror=()`. For the second pass use its absolute directory,
`LABEL=qwen25` and `mirror=(--mirror)`. Run serially. Do not overwrite
previous runs.

~~~sh
for suite in fair mixed position window; do
  folder="$RUN/$suite"
  case "$suite" in
    fair) folder="$RUN"; rounds=2 ;;
    window) rounds=3 ;;
    *) rounds=4 ;;
  esac
  driver=(python3 -B "$T/controlled.py" --suite "$suite" --binary "$BIN" --folder "$folder")
  logs=()
  for ((i=1; i<=rounds; i++)); do
    path="$RUN/$LABEL-$suite-$i.jsonl"
    "${driver[@]}" --model "$MODEL" --order "$i" "${mirror[@]}" --out "$path"
    logs+=("$path")
  done
  "${driver[@]}" --replay "${logs[@]}"
  python3 -B "$T/replicates.py" "${logs[@]}"
done
~~~

Replay runs the tools again, reconstructs the conversation and parses
the saved replies. It cannot measure inference time again or authenticate
an independently supplied model. Keep model and input digests with the
measurements. Each replay file can be checked on its own. For a combined
measurement pass one file per order to `replicates.py`. It checks suite,
orientation, rotation numbers and the position of each policy for each
question. Summarize the second model separately.

Use `vs[baseline].all.latency_drop` for total elapsed savings across all
attempts. The following secondary measures explain sensitivity to slow
attempts and position effects. We added these diagnostics after seeing
several slow attempts on the first 4B planning-example run.

- `median_wall_drop` compares two sums of per-question median durations.
  Two rotations give the same percentage as the total elapsed comparison.
- `timing_sensitivity.median_question_saved_pct` sums the elapsed time
  for each question across rotations, computes a percentage change for
  each question, then takes the median of those percentages.
- `remaining_time_saved_pct` omits one question per 20, rounding down.
  Rank by the longest single attempt in either arm. Remove the entire
  question on both paths across all rotations. With fewer than 20
  questions this field is null.
- `candidate_first_saved_pct` and `candidate_second_saved_pct` compare
  the same two policies when prefetch runs first or second, respectively.
  They are present as numbers for labeled two-policy rotations only.

To run the paired placement comparison, pass `--prompt-order` to the
driver for both inference and replay. Use a new log prefix and orders
1 and 2 only.

~~~sh
for suite in fair window; do
  folder="$RUN/$suite"
  if [[ "$suite" == fair ]]; then folder="$RUN"; fi
  driver=(python3 -B "$T/controlled.py" --prompt-order --suite "$suite" --binary "$BIN" --folder "$folder")
  logs=()
  for i in 1 2; do
    path="$RUN/$LABEL-$suite-placement-$i.jsonl"
    "${driver[@]}" --model "$MODEL" --order "$i" "${mirror[@]}" --out "$path"
    logs+=("$path")
  done
  "${driver[@]}" --replay "${logs[@]}"
  python3 -B "$T/replicates.py" "${logs[@]}"
done
~~~

### Reproduce the planning examples

First freeze the new public inputs from a checkout with the pinned history.
The driver checks the fixed manifest and recomputes answers from input bytes.
Use fresh output paths for each model. Run the ordinary fair comparison
above for its plain condition. Keep the first request before the evidence
in all these runs.

~~~sh
python3 -B "$T/guidance_inputs.py" "$BIN" "$RUN/independent"
python3 -B "$T/guidance_inputs.py" --check "$RUN/independent"
for suite in fair independent; do
  folder="$RUN/independent"
  if [[ "$suite" == fair ]]; then folder="$RUN"; fi
  for mode in plain example reminder; do
    if [[ "$suite" == fair && "$mode" == plain ]]; then continue; fi
    driver=(python3 -B "$T/controlled.py" --suite "$suite" --guidance "$mode" --binary "$BIN" --folder "$folder")
    logs=()
    for i in 1 2; do
      path="$RUN/$LABEL-$suite-$mode-$i.jsonl"
      "${driver[@]}" --model "$MODEL" --order "$i" "${mirror[@]}" --out "$path"
      logs+=("$path")
    done
    "${driver[@]}" --replay "${logs[@]}"
    python3 -B "$T/replicates.py" "${logs[@]}"
  done
done
~~~

For timing comparisons alternate model and prompt order between rotations.
Compare the two policies within each condition. Absolute elapsed time
across separately run prompts can also reflect changes in machine load.
