# Measuring task-based evidence selection

Praxis can do the first bounded read when a task clearly specifies a field,
a count or a literal. A host may also grant broader reads such as a short
file or a sample. If neither works, the model plans the next request.
Keep a working query when it already returns exactly what is needed.

For the incremental effect of the question itself, see the
[comparison with a size-only policy](ROUTING_CONTROLS.md#does-the-task-add-value-over-file-size-alone).
On 36 new receipts it changed ten initial reads, gained six and seven
passes on the two models and saved about 5.5% of fresh tokens. The
larger savings against a model that must plan its own read include
the effect of skipping a model turn.

The [stronger planning comparison](ROUTING_GUIDANCE.md) changes the
prompt while keeping both policies within two native calls. On 24
additional file questions the 4B model improved from 17 to 21 passes,
used 33.88% fewer fresh tokens and took 33.68% less time. The 1.5B
model improved from 12 to 15, used 6.78% fewer fresh tokens and took
17.41% less time. Requiring bare JSON reduced the latter gain to one
question. On the original 80 the same requirement reversed its gain.
Both scoring rules and [aggregate checks](ROUTING_CONTROLS.md#check-the-published-numbers)
are available for all 7,792 attempts across 212 questions.

A [follow-up on initial misses](ROUTING_AFTER_MISS.md) adds 540 attempts,
reusing six questions and adding 24. Together these studies cover 8,332
attempts on 236 questions. A short miss notice eliminated repeat hints
on the new inputs at a higher fresh-token cost. More specific advice
did not raise the pass count. Keep these selected misses separate from
unconditional estimates of completion or cost.

The [large JSON comparison](ROUTING_CANDIDATES.md) adds 1,024 attempts
using eight of those misses and 24 new questions. On those 24, calling
a key projection directly instead of relying on a model with the same
operation and an example raised passes from 0 to 6 on 4B and from 1 to 4
on 1.5B. Every pass came from the eight named-key questions. Four queries
spent the last call without any evidence. These failures also contributed
to the observed time savings.

An [additional 192 attempts](ROUTING_CANDIDATES.md#does-a-more-explicit-tool-contract-close-the-gap)
reused the same 24 questions after observing invalid tool arguments.
Making the no-argument rule explicit raised the 4B planner to the same
six passes as direct selection. On 1.5B, the planner dropped to zero
and direct selection still passed four. These are diagnostic repeats.

The [repository test](ROUTING_REPOSITORY.md) adds 192 attempts on
24 previously untested receipt contents from existing project files.
Against size-only selection, 4B passed 20 → 21 and 1.5B passed 13 → 15.
The models processed 12.53% and 12.51% fewer tokens, respectively.
An opt-in counting rule was then tested in 32 additional attempts on
the same four ordinal questions. Keep this diagnostic separate.

The six reports contain 9,772 attempts on 284 questions with 280
distinct file contents. Run the [overview](ROUTING_CONTROLS.md#check-the-published-numbers)
to check all six reports and compare the main matched sets.

## Standalone benchmark

The packaged executable from `9435f7f` ran on public fixtures based on
`462cc70153482dd7ee61dd8d10b2525166189c6a`. The benchmark contains 80
questions on 76 distinct inputs. Of the 80, 68 use JSON files and 24 use
files over 4,096 bytes. The test is limited to answering questions about
one file at a time.

- 24 engineering questions use deterministic views of the manifest,
  dependency lockfile, Rust implementation and tests. Numbered source
  listings are fixtures. They are not measured build or test results.
- 24 questions use captured command receipts from fixed local commands.
- 16 transfer questions use different files and unmarked requests.
- 16 further questions use separate sources. They are reported separately
  and also included in the 80. This tests transfer within a repository.
- A separate set of 16 receipts tests questions that require the final
  element or both ends of a primary array. Four old endpoint cases serve
  as regressions. Neither set adds new questions to the 80.

### Controls and scoring

| Arm | Initial decision |
|---|---|
| manual | The model sees an applicable typed tool menu and plans the read. |
| full | Try a whole read up to 4,096 bytes. If the complete envelope does not fit, ask the planner. |
| auto | Try precise extraction and authorized short reads, bounded samples or a single ordinal lookup. Defer unsupported cases. |

The three policies see the same task and authorized file and use the same
model. A size-aware planning message warns against an impossible whole read.
Each model can request two queries. The automatic policy can also sample a
receipt and locate a particular row before inference. Initial reads are extra.
This comparison measures the whole workflow. The [equal-budget control](ROUTING_CONTROLS.md)
gives the planner access to the same selection operation and counts initial
and failed calls towards two native calls. It also removes the exact byte
count from the size warning. No selector sees a question ID, answer key or
reference pointer.

The [planning prompt checks](ROUTING_CONTROLS.md#reproduce-the-planning-examples)
also test a legal request example and an answer reminder. These help
distinguish errors in using the tool interface from errors in the final
answer. They leave the scoring rule and file permissions unchanged.
Every question occupies each arm position once over three different orders.
The second model keeps the first position fixed and swaps the remaining two
for each rotation. Repetitions measure variability, not additional tasks.

Passes require evidence coverage and exact JSON keys, types and values.
The adapter allows one JSON fence with no surrounding prose. Strict scores
require bare JSON on every turn. A score concerns the file question only.
It is not an estimate of completion on an entire software project.

Logical tokens count every templated prompt and generated token, including
stops. Fresh tokens subtract only prefixes actually reused in the same task
and arm. Each new conversation starts with an empty cache. Neither number
predicts a hosted invoice. Time runs from the first policy decision through
the final model answer, including local tools and failures. It excludes
fixture generation, model loading, warm-up, scoring and replay.

### Three-policy results

The two local models each ran all 80 questions in three orders, for
1,440 attempts. The prompts, saved replies, tool evidence, grades and
token counts for each policy matched across orders. Counts below are
for one order. Median seconds sum each question's median across orders.
Total seconds sum all three orders including failed attempts.

| Model | Policy | Passed | Evidence | Turns | Logical | Fresh | Median seconds | Total seconds |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen3 4B | manual | 52/80 | 60 | 175 | 43,623 | 25,569 | 243.38 | 740.88 |
| Qwen3 4B | full | 50/80 | 60 | 120 | 32,800 | 23,853 | 213.94 | 654.92 |
| Qwen3 4B | auto | 73/80 | 78 | 86 | 20,521 | 19,575 | 166.50 | 506.98 |
| Qwen2.5 1.5B | manual | 16/80 | 35 | 171 | 40,632 | 22,847 | 97.21 | 297.77 |
| Qwen2.5 1.5B | full | 24/80 | 56 | 112 | 32,116 | 24,730 | 98.54 | 311.06 |
| Qwen2.5 1.5B | auto | 47/80 | 77 | 86 | 21,191 | 20,240 | 78.07 | 239.55 |

| Model | Auto vs | Pass gain (pp) | Logical saved | Fresh saved | Median time saved | Total time saved |
|---|---|---:|---:|---:|---:|---:|
| 4B | manual | +26.25 | 52.96% | 23.44% | 31.59% | 31.57% |
| 4B | full | +28.75 | 37.44% | 17.93% | 22.17% | 22.59% |
| 1.5B | manual | +38.75 | 47.85% | 11.41% | 19.69% | 19.55% |
| 1.5B | full | +28.75 | 34.02% | 18.16% | 20.77% | 22.99% |

Most of the logical savings came from fewer prompts. For 4B the planner
used 41,759 prompt and 1,864 generated tokens. Prefetch used 19,554 and
967. The planner already reused 18,054 tokens within those conversations.
Prefetch reused only 946. This explains why the two measures differ.

The evidence column uses the stricter replay check. The original 4B
manual and full records counted 61 questions with evidence each. Both
queried `"fn"` when the question required `"fn "` including a trailing
space. The returned line happened to match. Requiring the literal as well
removed one evidence credit in each of these two arms per order. All six
affected answers were already wrong. The pass counts did not change.

### Limits and counterexamples

- **Correct answers on both paths.** Against manual planning, 4B gained
  22 and lost one. On the 51 questions both passed, median time fell
  26.90%. The 1.5B model gained 33 and lost two. On the 14 questions both
  passed, median time fell 33.07%. These subsets depend on outcomes.
- **Evidence versus answers.** With prefetch, 4B missed five questions
  despite having evidence. It reversed a boolean about a Python source
  listing that the planner got right. The 1.5B model missed 30 with
  evidence. Requiring bare JSON on every turn changed its score from
  47 to 40 and its planning baseline from 16 to 14. All 4B scores held.
- **Task mix.** On the 16 held-out inputs passes rose from 8 to 13 and
  from 2 to 5. On the 24 large files, 4B passed 20 instead of five but
  saved only 1.59% fresh tokens. The 1.5B model passed 13 instead of zero
  and used 3.89% more fresh tokens. On its 17 sample-only selections,
  fresh use rose 38.13% and median time rose 25.42% for four extra passes.
- **Dependence on specific files.** Equal weighting of the 76 input
  contents gave gains of 25.66 and 36.84 points. Removing any one file
  and retaining equal file weights gave ranges of 24.67–27.33 and
  36.00–38.67 points. Removing both questions where the exact size
  warning could be informative gave 4B 52 to 71 passes and 1.5B 16 to
  47 out of 78. These are retrospective checks.

### Asking for the last row or both ends

On 16 other command receipts, both arms could invoke the same endpoint
operation. The host recognized 10 questions on its own. The six deferrals
produced identical model conversations in both arms. Each question ran
in two orders. Initial prefetch was extra in this study.

| Model | Planned → prefetched | Evidence in both | Logical saved | Fresh saved | Total time saved |
|---|---:|---:|---:|---:|---:|
| 4B | 5 → 10 of 16 | 14/16 | 33.98% | 26.26% | 18.91% |
| 1.5B | 2 → 5 of 16 | 15/16 | 38.87% | 26.24% | 21.30% |

The two policies obtained sufficient evidence on the same questions for
each model. All gains came from the ten recognized requests. Nine of
the 16 arrays fit the ordinary whole-array projection. A set made up
entirely of endpoint questions cannot tell us when to skip this operation.

In a separate three-way comparison the new helper fell back to the old
sampling policy. This changes both tool access and selection. Against old
sampling, 4B went from 1 to 8 passes on the 16 questions, with 16.03%
fewer logical tokens and 8.92% less total time. The 1.5B model went from
0 to 3 passes, with 9.36% fewer logical tokens and **0.28% more** total time.
The whole-read-first arm passed 5 and 0 questions respectively.

On four repeated questions from the main set, 4B improved from 2 to 4.
The 1.5B model saw sufficient evidence on all four with the helper and
still passed none. These two comparisons ran in three orders, accounting
for 288 and 72 attempts. The shared-tool study above accounts for 128.

### Equal native call limits

We ran 640 more attempts on the same 80 questions, in two orders. Both
policies could use `focus` with a limit of two CLI calls including failures
and prefetch. The planning prompt disclosed no exact file size. Call and
token counts below are per order. Times are actual totals for both orders.

| Model | Policy | Passed | CLI calls | Model turns | Logical | Fresh | Total seconds |
|---|---|---:|---:|---:|---:|---:|---:|
| 4B | manual | 54/80 | 114 | 194 | 62,414 | 33,035 | 492.18 |
| 4B | auto | 74/80 | 91 | 86 | 26,284 | 24,970 | 391.70 |
| 1.5B | manual | 2/80 | 109 | 189 | 58,427 | 28,374 | 248.44 |
| 1.5B | auto | 27/80 | 91 | 89 | 29,272 | 26,640 | 213.87 |

The 4B model gained 23 passes and lost three. Logical tokens fell 57.89%,
fresh tokens fell 24.41% and time fell 20.42%. Both policies passed 51
of the same questions, taking 14.39% less time on those with prefetch.
On the 16 held-out files, passes rose from 7 to 14.

The 1.5B model gained 27 passes and lost two. Logical tokens fell 49.90%,
fresh tokens fell 6.11% and time fell 13.92%. Its two policies had no
common passes. The planner's low score deserves scrutiny. In the first
order, 47 questions accounted for 86 rejected requests. Of these, 79
were read requests with extra fields and seven were malformed focus
requests. On 32 questions it repeated the same invalid request twice.
The automatic policy still ended 37 questions without a usable answer
object. Both models used a well-formed focus request only on the second
step, never on the first. This motivated the planning example control.

## Earlier local preview experiment

The following results were measured on a **different build and corpus**
before the standalone port. That run used 80 questions on 71 distinct
inputs. Some engineering inputs depended on local logs. The standalone
fixtures above replace them. The two corpora must be reported separately.

The models ran on an Apple Silicon Mac with MLX 4-bit weights, temperature
zero and up to 128 generated tokens per turn. There were 1,440 attempts
across two models, three policies and three orders. Task-level scores and
token totals matched across orders. Each row describes one block of 80.
Time sums the per-question median of the three runs for each arm.

| Model | Arm | Passed | Logical | Fresh | Seconds |
|---|---|---:|---:|---:|---:|
| Qwen3 4B | manual | 54/80 | 46,030 | 28,251 | 181.64 |
| Qwen3 4B | full | 52/80 | 35,481 | 26,580 | 161.05 |
| Qwen3 4B | auto | 73/80 | 21,277 | 20,695 | 122.65 |
| Qwen2.5 1.5B | manual | 14/80 | 42,971 | 24,652 | 71.41 |
| Qwen2.5 1.5B | full | 26/80 | 35,279 | 27,232 | 73.74 |
| Qwen2.5 1.5B | auto | 43/80 | 21,650 | 21,006 | 54.92 |

| Model | Baseline | Pass gain (pp) | Logical saved | Fresh saved | Median-based time saved |
|---|---|---:|---:|---:|---:|
| Qwen3 4B | manual | +23.75 | 53.78% | 26.75% | 32.48% |
| Qwen3 4B | full | +26.25 | 40.03% | 22.14% | 23.84% |
| Qwen2.5 1.5B | manual | +36.25 | 49.62% | 14.79% | 23.09% |
| Qwen2.5 1.5B | full | +21.25 | 38.63% | 22.86% | 25.53% |

The complete three-round elapsed totals fell by 37.05% and 22.96% against
manual planning. The first 4B order included 69 of 240 attempts longer
than ten seconds. We kept that order. Repeating the whole order yielded
the same inputs, queries, parsed answers, scores and token usage in all
240 cases. Substituting its timing would give a 32.18% reduction. A separate
interrupted 41-attempt 1.5B start was rerun in full. Those 41 observations
matched the restart and were not counted twice.

### What failed

- Qwen3 gained 21 correct answers and lost two against model planning.
  One answer reported two visible items where the source stated a total of
  23 lines. Qwen2.5 gained 34 and lost five. On 32 questions it failed
  despite receiving the required evidence.
- On the 16 held-out inputs, passes rose from 6 to 12 and from 2 to 6.
  Qwen2.5 was 3.04% slower than whole-read-first by the median measure.
  Seven of those 16 inputs used more fresh tokens than model planning.
  Aggregate fresh tokens fell by 13.81%, but averaging each input's
  individual savings rate yielded only 0.52%.
- In a separate 27-case prepared comparison Qwen3 with a prewritten jq
  workflow passed 27 and used 5,718 logical tokens. Native prefetch passed
  26 and used 5,816. Retain an accurate existing selector when available.
- Three Qwen3 failures needed array endpoints outside the original sample.
  This motivated an opt-in host experiment. Its scores are separate.

## Reproduce a standalone run

Use a full Git clone containing the pinned commit, a local release binary,
Python 3.11+ and jq. Run commands from the repository root with assertions
enabled. The preparation step runs fixed local commands and checks evidence.
It does not load a model. Use a new run directory each time and reuse its
frozen input bytes across arms, orders and models. Recreating receipts can
change timing fields.

~~~sh
cargo build --release --locked
T=tests/route_lab
BIN="$PWD/target/release/praxis-next"
RUN="$PWD/private/standalone-run"
python3 -B "$T/prepare.py" --binary "$BIN" --run "$RUN"
~~~

For model inference use a local MLX environment. The standalone experiment
used Python 3.12.13, mlx 0.33.0, mlx-lm 0.32.2, transformers 5.27.1 and
tokenizers 0.23.3. The model revisions were
`mlx-community/Qwen3-4B-Instruct-2507-4bit` at
`50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b` and
`mlx-community/Qwen2.5-1.5B-Instruct-4bit` at
`8b403126fc14f14cfc99bb4cfa72ecbc129ea677`.
Supply an existing absolute model directory through `MODEL`. For the second
model, change `LABEL` and pass `--mirror` on each inference invocation.

~~~sh
LABEL=qwen3
confirm_run() {
  python3 -B "$T/confirmation.py" --binary "$BIN" --receipts "$RUN/receipts" \
    --folder "$RUN/transfer" --heldout "$RUN/heldout" "$@"
}
for n in 1 2 3; do
  confirm_run --model "$MODEL" --order "$n" --out "$RUN/$LABEL-$n.jsonl"
done
confirm_run --replay "$RUN"/"$LABEL"-[123].jsonl
python3 -B "$T/replicates.py" "$RUN"/"$LABEL"-[123].jsonl
~~~

Replay rebuilds prompts, reruns the tool requests and parses saved replies.
It checks input and evidence digests. Keep replies and raw logs private.
Only for logs produced at `9435f7f`, add `--replay-9435f7f` to the
`confirm_run --replay` command. This checks the recorded line-based
grades and separately reports evidence counts using the current rules.
New runs always require the requested literal.
The comparison driver counts failures, verifies file and task pairings
and reports individual runs alongside aggregate and median-based changes.
The `content_sensitivity` field groups questions by the SHA-256 digest of
the input. It first reduces each question across its orders, averaging
passes and token counts and taking the median time. One check then gives
every input the same weight. The token and time changes use ratios of
the weighted totals. A second check removes one input and all its
questions at a time. Two ranges show what remains under equal weighting
of questions and under equal weighting of distinct files. This gives
no confidence interval for other workloads.

### Isolate the value of automatic selection

The `--shared-tool` comparison exposes exactly the same endpoint operation
to the model planner and the automatic arm. An unsupported hint returns
to identical planning. This controls for the increase in reachable evidence
when the primary array cannot be returned in full. The three-arm version
compares the earlier automatic policy, whole-read-first and the new helper.
It changes both selection and tool access.

~~~sh
edge_run() {
  python3 -B "$T/endpoint_study.py" --binary "$BIN" --folder "$RUN/endpoints" "$@"
}
for n in 1 2; do
  edge_run --shared-tool --model "$MODEL" --order "$n" --out "$RUN/$LABEL-shared-$n.jsonl"
done
edge_run --shared-tool --replay "$RUN"/"$LABEL"-shared-[12].jsonl
python3 -B "$T/replicates.py" "$RUN"/"$LABEL"-shared-[12].jsonl
~~~

For the three-arm comparison omit `--shared-tool`, use orders 1, 2 and 3,
and select a distinct output prefix. For the four regression cases pass
`--regression` and use the held-out input directory. Do not combine those
observations with the new input group.
