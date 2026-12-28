# Controls for task-driven prefetch

The installed executable does not choose the model, start inference or select
a file for the caller. These source-tree experiments test when a **host**
should fetch evidence for an already authorized file. The two models are
local, four-bit MLX builds. Nothing here changes a client profile.

## What changes between comparisons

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

The 80-question control reuses the standalone inputs. The three smaller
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
