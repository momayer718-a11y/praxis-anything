# Measuring task-based evidence selection

Praxis can do the first bounded read when a task clearly specifies a field,
a count or a literal. Ambiguous requests go back to the planner. Replacing
a working query with model planning can be a loss. Compare with the host
you actually use.

## Standalone benchmark

The standalone project uses public inputs pinned to commit
`462cc70153482dd7ee61dd8d10b2525166189c6a`. Its test driver checks 80
questions on 76 distinct input contents. The packaged binary has passed
the model-free preflight. Inference results for this corpus must be
calculated from standalone transcripts.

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

All arms use the same model, question, file, menu and limits. A size-aware
planning message warns against an impossible whole read. A model can
request at most two queries. No question identifier, answer key or reference
pointer is passed to the host. Only the task and authorized input are visible.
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

For model inference use a local MLX environment. The earlier experiment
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
The comparison driver counts failures, verifies file and task pairings
and reports individual runs alongside aggregate and median-based changes.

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
