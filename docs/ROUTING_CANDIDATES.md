# Large JSON after a failed first hint

## Task and controls

The [miss notice study](ROUTING_AFTER_MISS.md) left all eight questions
over 4,096 bytes unanswered. Reuse those as regressions. The independent
set contains 24 different, synthetic JSON documents of 4,097 to 98,304
bytes. The [generator](../tests/route_lab/large_inputs.py) checks that
the original hint returns no evidence and one exact projection can
get all required values. That reference request is for verification only.

Each group of eight new questions has four in Chinese and four in English.
Half require one scalar and half require two. The groups cover named
keys, positions, and contextual requests including punctuation, similar
branches and unique conditions. A separate author prepared the inputs.
The projection and prompt code were frozen before opening the new bank.
The original failures had already informed the design.

All strategies receive access to the same approved, stable file. One
initial native hint has already failed. Exactly one more native operation
is available. The model gets up to three turns in total. The host does
not receive an expected answer, a question ID or a reference pointer.

| Label | What happens after the miss |
|---|---|
| `fixed` | Use the previous short notice and original tools. |
| `menu` | Also offer the host's `locate` operation in the tool menu. |
| `guided` | Include that menu and an explicit example of requesting `locate`. |
| `auto` | Use `locate` directly when eligible. On a grammar rejection keep the same menu, example and remaining call as `guided`. |

**The primary comparison is auto versus guided on the 24 new questions.**
Both can run the same [bounded candidate projection](ROUTING.md#candidate-scalars-after-a-miss).
The fixed reference helps assess the combined change. Its menu lacks
the new operation. When the automatic call finds no useful fields it
still consumes the remaining budget. In that case the host requests an
empty answer and the attempt fails. A grammar rejection spends no call.

The [preflight](../tests/route_lab/candidate_host.py) verifies the two
ways of invoking the candidate lookup, including receipts, remaining
budget and evidence path values. On an ineligible request it checks
that the planning messages match. It also verifies that the first
native receipt is the same miss across all four arms. Each question
runs in four balanced orders. Each arm occupies every position once,
and each ordered pair appears adjacent once. Direction is reversed
for the second model. The two local models run serially with the same
[model, prefix and timing rules](ROUTING_EVALUATION.md) as before.

## What the operation can cover

Of the eight known failures, the native projection found the required
paths in eight. Of the 24 new inputs the grammar triggered on ten.
Six returned evidence, all in the group with explicit keys. Four used
the remaining call without obtaining values. Fourteen did not trigger
an extra read. A native response and a correct final answer are counted
separately.

The new set includes descriptive positions with no literal leaf key,
multiple ordinals, conditions, human labels and escaped key names.
The host leaves many of these for model planning. A typed pointer still
works for exact paths with special characters. Do not infer a value
from a missing path, a similar key or an unselected array element.

## Run the comparison

Use a release build of this checkout, Python 3.11 or later and the
[local inference environment](ROUTING_EVALUATION.md). These inputs are
generated independently of the other corpora. The following Bash commands
run the checks without loading models.

~~~sh
T=tests/route_lab
BIN="$PWD/target/release/praxis-next"
RUN="$(mktemp -d)"
python3 -B "$T/test_candidates.py" "$BIN"
python3 -B "$T/large_inputs.py" --binary "$BIN"
driver=(python3 -B "$T/controlled.py" --suite candidates --binary "$BIN" --folder "$RUN")
"${driver[@]}"
~~~

Set `MODEL4` and `MODEL15` to the local model directories. Run one
process at a time. Each output file must be new. The final command
checks native results, prompt fingerprints and verdicts against all
eight logs. It does not regenerate model output or wall times.

~~~sh
logs=()
for i in 1 2 3 4; do
  sequence=(4 15)
  if [[ $i == 1 || $i == 4 ]]; then sequence=(15 4); fi
  for m in "${sequence[@]}"; do
    mirror=()
    model="$MODEL4"
    if [[ $m == 15 ]]; then model="$MODEL15"; mirror=(--mirror); fi
    path="$RUN/large-$m-$i.jsonl"
    "${driver[@]}" --model "$model" --order "$i" "${mirror[@]}" --out "$path"
    logs+=("$path")
  done
done
"${driver[@]}" --replay "${logs[@]}"
~~~
