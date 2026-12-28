# Large JSON after a failed first hint

**A clearer tool description closed the 4B completion gap.** On the
[same 24 questions with explicit argument rules](#does-a-more-explicit-tool-contract-close-the-gap),
both 4B policies passed the same six. Direct selection still saved a
planning turn when the host could run the search. For 1.5B, the more
explicit planner passed zero and direct selection passed four.

**In the original comparison** on 24 fresh questions the
4B model passed 6 instead of 0 with the same tool and an example. The
1.5B model passed 4 instead of 1. The other 16 questions, about positions
and context, remained unanswered under all four policies on both models.
The new operation is opt-in and requires authorization to disclose values
from anywhere in the JSON file.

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

## Model results

The table compares **guided → auto**. The 24 new inputs are primary.
The eight prior failures are a separate regression check. Both models
generated the same replies, tool requests and token counts across
rotations within each condition. Passes and gains below are per rotation.
Time includes all four rotations, refusals, errors and failed answers.
Strict scoring requires bare JSON on every turn.

| Questions | Model | Passed | Strict | Gained / lost | Logical saved | Fresh saved | Time saved |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 8 | 4B | 1 → 8 | 1 → 8 | 7 / 0 | 49.96% | 6.45% | 19.68% |
| 24 | 4B | 0 → 6 | 0 → 6 | 6 / 0 | 25.25% | 6.51% | 16.89% |
| 8 | 1.5B | 0 → 6 | 0 → 5 | 6 / 0 | 61.05% | 10.20% | 43.01% |
| 24 | 1.5B | 1 → 4 | 1 → 3 | 4 / 1 | 29.38% | 7.85% | 21.98% |

All six 4B gains on the new questions were in the named-key group.
For 1.5B all four new successes were in that same group. One question
that passed with the planner's exact pointer query regressed despite
seeing the same facts. The model answered with the string `"false"`
instead of the boolean `false`. Another response used source names in
place of the requested output keys. One otherwise passing 1.5B answer
needed removal of an enclosing JSON fence.

| New inputs | Model | Automatic calls | Candidates | Evidence | Passed | Fresh saved | Time saved |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Named keys | 4B | 7 | 6 | 0 → 6 | 0 → 6 | 6.51% | 25.49% |
| Positions | 4B | 1 | 0 | 0 → 0 | 0 → 0 | 3.32% | 1.57% |
| Context | 4B | 2 | 0 | 0 → 0 | 0 → 0 | 9.64% | 22.58% |
| Named keys | 1.5B | 7 | 6 | 1 → 6 | 1 → 4 | 13.65% | 43.51% |
| Positions | 1.5B | 1 | 0 | 0 → 0 | 0 → 0 | 1.99% | 2.65% |
| Context | 1.5B | 2 | 0 | 0 → 0 | 0 → 0 | 7.16% | 8.61% |

## How much of the speedup came from earlier failure?

The next split was added after observing that four automatic calls
returned no values. It groups the same paired questions by the automatic
host decision, independently of final answer grades. The first three
rows per model partition the new 24. The last combines returned and
skipped. It is a sensitivity check. All four failures stay in the
primary result.

| Model | Automatic lookup | Questions | Passed | Fresh saved | Total seconds | Time saved | Seconds saved |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 4B | Returned | 6 | 0 → 6 | 3.63% | 84.34 → 66.86 | 20.72% | +17.48 |
| 4B | Empty | 4 | 0 → 0 | 32.07% | 76.53 → 31.83 | 58.41% | +44.70 |
| 4B | Skipped | 14 | 0 → 0 | 0.00% | 208.92 → 208.64 | 0.14% | +0.29 |
| 4B | Excluding empty | 20 | 0 → 6 | 1.10% | 293.26 → 275.50 | 6.06% | +17.76 |
| 1.5B | Returned | 6 | 1 → 4 | 12.40% | 52.86 → 28.52 | 46.04% | +24.34 |
| 1.5B | Empty | 4 | 0 → 0 | 27.04% | 27.16 → 13.43 | 50.55% | +13.73 |
| 1.5B | Skipped | 14 | 0 → 0 | 0.00% | 78.25 → 81.53 | −4.19% | -3.28 |
| 1.5B | Excluding empty | 20 | 1 → 4 | 4.11% | 131.11 → 110.05 | 16.06% | +21.06 |

The four empty lookups provided no answers on either side. They
accounted for 71.56% of the observed 4B seconds saved and 39.47%
of 1.5B seconds saved. Excluding them reduces fresh savings to 1.10%
and 4.11%, respectively. The 14 skipped questions generated identical
prompts, replies and token counts in both arms. Their elapsed differences
show the variability of this machine.

## What changes when the operation is only offered?

Each cell below counts questions per rotation. A search call spends a
native operation. A candidate response means the model saw at least one
matching value. Evidence requires the specific facts in the question,
including the right path. Neither condition guarantees a correct answer.

| Questions | Model | Policy | Search calls | Candidates | Evidence | Passed | Strict |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 8 | 4B | Fixed | 0 | 0 | 0 | 0 | 0 |
| 8 | 4B | Menu | 0 | 0 | 0 | 0 | 0 |
| 8 | 4B | Guided | 1 | 1 | 1 | 1 | 1 |
| 8 | 4B | Auto | 8 | 8 | 8 | 8 | 8 |
| 24 | 4B | Fixed | 0 | 0 | 0 | 0 | 0 |
| 24 | 4B | Menu | 0 | 0 | 0 | 0 | 0 |
| 24 | 4B | Guided | 0 | 0 | 0 | 0 | 0 |
| 24 | 4B | Auto | 10 | 6 | 6 | 6 | 6 |
| 8 | 1.5B | Fixed | 0 | 0 | 0 | 0 | 0 |
| 8 | 1.5B | Menu | 0 | 0 | 0 | 0 | 0 |
| 8 | 1.5B | Guided | 0 | 0 | 0 | 0 | 0 |
| 8 | 1.5B | Auto | 8 | 8 | 8 | 6 | 5 |
| 24 | 1.5B | Fixed | 0 | 0 | 0 | 0 | 0 |
| 24 | 1.5B | Menu | 0 | 0 | 0 | 0 | 0 |
| 24 | 1.5B | Guided | 0 | 0 | 1 | 1 | 1 |
| 24 | 1.5B | Auto | 10 | 6 | 6 | 4 | 3 |

The guided 4B model tried to call `locate` on all 24 new questions
but supplied extra arguments every time. Nineteen requests added
`fields`, three added `pointer`, and two added `pointer` and `equals`.
The host accepts only `{"op":"locate"}`. All 24 requests were rejected.
The 1.5B model never issued a valid `locate` call on this set. Its
one success used a typed JSON pointer query. The advantage here
includes avoiding argument errors. Compared with the old fixed notice,
which had a shorter menu and no candidate search, auto used 14.39%
more fresh tokens for 4B and 7.51% more for 1.5B on those questions.
The old notice got zero correct on both. Savings depend on which
workflow is being replaced.

| Questions | Model | Policy | Model calls | Logical | Fresh | Total seconds | Sum of medians (s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 8 | 4B | Fixed | 16 | 4,781 | 2,529 | 91.15 | 23.38 |
| 8 | 4B | Menu | 16 | 5,457 | 2,880 | 100.14 | 25.09 |
| 8 | 4B | Guided | 16 | 5,883 | 3,147 | 108.87 | 27.14 |
| 8 | 4B | Auto | 8 | 2,944 | 2,944 | 87.44 | 22.17 |
| 24 | 4B | Fixed | 48 | 14,665 | 7,747 | 268.06 | 67.30 |
| 24 | 4B | Menu | 48 | 16,888 | 8,918 | 344.16 | 85.01 |
| 24 | 4B | Guided | 49 | 18,402 | 9,479 | 369.79 | 91.82 |
| 24 | 4B | Auto | 38 | 13,755 | 8,862 | 307.33 | 76.99 |
| 8 | 1.5B | Fixed | 21 | 6,682 | 2,875 | 56.65 | 13.63 |
| 8 | 1.5B | Menu | 20 | 7,165 | 3,262 | 77.41 | 18.56 |
| 8 | 1.5B | Guided | 20 | 7,571 | 3,284 | 65.71 | 15.09 |
| 8 | 1.5B | Auto | 8 | 2,949 | 2,949 | 37.45 | 8.81 |
| 24 | 1.5B | Fixed | 51 | 16,171 | 8,100 | 142.11 | 33.64 |
| 24 | 1.5B | Menu | 58 | 20,716 | 9,223 | 161.16 | 38.87 |
| 24 | 1.5B | Guided | 49 | 18,255 | 9,450 | 158.27 | 38.70 |
| 24 | 1.5B | Auto | 36 | 12,892 | 8,708 | 123.48 | 29.54 |

Model calls and token counts are per rotation. The rightmost column
sums medians of each question's four elapsed times. The table below
compares elapsed savings for **guided → auto**, including all failures.
A negative saving indicates a slowdown.

| Questions | Model | Order 1 | Order 2 | Order 3 | Order 4 | Sum of medians |
| --- | --- | --- | --- | --- | --- | --- |
| 8 | 4B | 21.91% | 13.19% | 21.14% | 21.78% | 18.32% |
| 24 | 4B | 18.17% | 18.54% | 12.92% | 17.87% | 16.14% |
| 8 | 1.5B | 46.27% | 40.59% | 36.95% | 46.29% | 41.61% |
| 24 | 1.5B | 23.86% | 23.27% | 21.95% | 19.67% | 23.66% |

Costs per pass include all attempted questions. A dash indicates zero
passes for that policy. Small pass counts make these ratios unstable.

| Questions | Model | Policy | Passes per order | Fresh per pass | Seconds per pass |
| --- | --- | --- | --- | --- | --- |
| 8 | 4B | Guided | 1 | 3,147.00 | 27.217 |
| 8 | 4B | Auto | 8 | 368.00 | 2.733 |
| 24 | 4B | Guided | 0 | — | — |
| 24 | 4B | Auto | 6 | 1,477.00 | 12.805 |
| 8 | 1.5B | Guided | 0 | — | — |
| 8 | 1.5B | Auto | 6 | 491.50 | 1.560 |
| 24 | 1.5B | Guided | 1 | 9,450.00 | 39.567 |
| 24 | 1.5B | Auto | 4 | 2,177.00 | 7.718 |

### Provenance

There were 256 attempts on eight regressions and 768 on 24 new inputs.
The source used for inference is `b8476f5`. The later changes to Unicode
word handling, error validation and reporting of withheld results left
the 32 host decisions and the replayed evidence unchanged. None of the
18 direct searches on these files required withholding a marked field.
The fixed-arm prompts, replies, native actions and scores on the eight
old questions matched their earlier runs. The measurement uses the
full-file permission only on these controlled inputs.

## Does a more explicit tool contract close the gap?

**For 4B, it closed the completion gap.** This post-hoc check followed
the observation that 4B added unsupported arguments to all 24 requests.
It reuses the same 24 inputs. It adds two balanced orders for each of
two policies on each of the two models, 192 attempts and no new questions.

The host still rejects extra arguments. The only change in a planning
turn was to spell out that `locate` accepts just the operation name,
uses the original question, and takes no `fields`, `pointer`, `equals`
or filename. Callers may request the separate `json` operation when
supplying a known field path. Both arms receive this addition whenever
a planning turn remains. The original ten automatic calls bypass this
message. They reproduced their original prompts, responses, evidence
and scores. On the 14 skipped inputs the two arms again had identical
conversations.

The following [results](signature-routing.json) compare **guided → auto**
within this control. Pass counts are per order. Savings include both
orders and all errors. Do not compare absolute seconds across the two
experiments. Machine load varied.

| Model | Passed | Strict | Change (pp) | Logical saved | Fresh saved | Time saved |
| --- | --- | --- | --- | --- | --- | --- |
| 4B | 6 → 6 | 6 → 6 | +0.00 | 20.37% | 12.54% | 7.63% |
| 1.5B | 0 → 4 | 0 → 3 | +16.67 | 31.51% | 12.43% | 23.71% |

The 4B planner's first request was a valid `locate` on every input.
Ten ran the key search, including the same six successful projections
as auto. Fourteen were ineligible, so the host kept the remaining
budget available for a different tool. The model passed exactly the
same six questions with either policy. Automatic selection saved a
model turn on the eligible requests.

The 1.5B planner made no valid initial `locate` requests. It requested
paths with missing fields on 18 inputs. On the one input where it
obtained sufficient evidence it returned path names as output keys.
It lost its earlier success. A longer planning prompt did not have a
uniform effect across the two models.

| Model | Policy | Extra arguments | Search calls | Candidates | Missing field | Evidence | Passed | Strict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4B | Guided | 0 | 10 | 6 | 3 | 6 | 6 | 6 |
| 4B | Auto | 0 | 10 | 6 | 3 | 6 | 6 | 6 |
| 1.5B | Guided | 0 | 0 | 0 | 18 | 1 | 0 | 0 |
| 1.5B | Auto | 0 | 10 | 6 | 10 | 6 | 4 | 3 |

An extra-argument error is a charged but invalid `locate` request.
Search calls count actual native projections, including empty ones.
The following token and call counts are per order. Elapsed seconds
are shown separately for each order and together.

| Model | Policy | Model calls | Logical | Fresh | First (s) | Second (s) | Total (s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 4B | Guided | 61 | 26,234 | 11,372 | 108.61 | 100.27 | 208.88 |
| 4B | Auto | 51 | 20,890 | 9,946 | 100.01 | 92.92 | 192.93 |
| 1.5B | Guided | 50 | 21,477 | 10,805 | 28.28 | 41.33 | 69.62 |
| 1.5B | Auto | 37 | 14,710 | 9,462 | 21.90 | 31.21 | 53.11 |

As above, removing the four empty lookups is a diagnostic only.
The last row for each model combines the returned and skipped groups.
For 4B, the six successful questions used 27.30% fewer fresh tokens
and 20.42% less time. Including the 14 identical fallbacks brings the
time saving down to 3.05%. Runtime can vary even on identical messages.

| Model | Automatic lookup | Questions | Passed | Fresh saved | Total seconds | Time saved |
| --- | --- | --- | --- | --- | --- | --- |
| 4B | Returned | 6 | 6 → 6 | 27.30% | 44.15 → 35.13 | 20.42% |
| 4B | Empty | 4 | 0 → 0 | 33.55% | 26.37 → 15.99 | 39.35% |
| 4B | Skipped | 14 | 0 → 0 | 0.00% | 138.36 → 141.80 | −2.49% |
| 4B | Excluding empty | 20 | 6 → 6 | 8.86% | 182.51 → 176.94 | 3.05% |
| 1.5B | Returned | 6 | 0 → 4 | 22.00% | 22.09 → 11.63 | 47.34% |
| 1.5B | Empty | 4 | 0 → 0 | 38.19% | 11.29 → 5.28 | 53.23% |
| 1.5B | Skipped | 14 | 0 → 0 | 0.00% | 36.24 → 36.20 | 0.10% |
| 1.5B | Excluding empty | 20 | 0 → 4 | 7.21% | 58.32 → 47.83 | 17.99% |

The follow-up used revision `0201135` and the same binary and model
files. The host strings are now [available to callers](ROUTING.md#offering-the-same-operation-to-a-model).
No live client settings change. To run this check, use the same `BIN`,
`T`, `RUN`, `MODEL4` and `MODEL15` as below, with fresh file names.

~~~sh
driver=(python3 -B "$T/controlled.py" --suite signature --binary "$BIN" --folder "$RUN")
"${driver[@]}"
logs=()
for i in 1 2; do
  sequence=(15 4)
  if [[ $i == 2 ]]; then sequence=(4 15); fi
  for m in "${sequence[@]}"; do
    mirror=()
    model="$MODEL4"
    if [[ $m == 15 ]]; then model="$MODEL15"; mirror=(--mirror); fi
    path="$RUN/signature-$m-$i.jsonl"
    "${driver[@]}" --model "$model" --order "$i" "${mirror[@]}" --out "$path"
    logs+=("$path")
  done
done
"${driver[@]}" --replay "${logs[@]}"
python3 -B "$T/candidate_summary.py" --signature "$RUN"/signature-4-?.jsonl
python3 -B "$T/candidate_summary.py" --signature "$RUN"/signature-15-?.jsonl
python3 -B "$T/candidate_summary.py" --signature --check docs/signature-routing.json
~~~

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

## Offline checks

The [published counts](candidate-routing.json) contain all four orders
and six paired contrasts per group. To summarize your own replayed logs
for one model or check the public totals, run the following.

~~~sh
python3 -B "$T/candidate_summary.py" "$RUN"/large-4-?.jsonl
python3 -B "$T/candidate_summary.py" "$RUN"/large-15-?.jsonl
python3 -B "$T/candidate_summary.py" --check docs/candidate-routing.json
python3 -B "$T/check_results.py" --overview
~~~

The first two commands require local transcripts. The last two work
from the repository alone. The checker verifies per-order totals, timing
and token arithmetic, call limits, overlapping subsets and matched gains
and losses. It cannot verify wall-clock observations or judge unseen
model responses.
