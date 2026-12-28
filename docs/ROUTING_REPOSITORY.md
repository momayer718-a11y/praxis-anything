# Receipt reads on repository files

## Question and design

Does the [task-aware first read](ROUTING_CONTROLS.md#does-the-task-add-value-over-file-size-alone)
still help on receipts from existing engineering files? The initial
36 receipts came from generated inputs. Keep the two shipped policies
and their model interface fixed at [1d5a221](https://github.com/momayer718-a11y/praxis-anything/tree/1d5a2211c55f9282a4b10c25ff0f528eb9d14270).
An independent author selects the questions without using the selector
or the earlier answers. Use public Git blobs from that revision. The
questions are written for this evaluation. No personal activity logs
are used.

- Use 24 different inputs, six per command (`digest`, `outline`,
  `slice`, `compact`). Keep each command's actual JSON stdout intact.
  Include 12 English and 12 Chinese requests. Ask four questions each
  about the last item, both ends, the first item, an explicit ordinal,
  the unique middle item and metadata. All positions refer to ordered
  entries in the receipt.
- Compare `static` with `auto`. Both reuse the
  [same implementation](../tests/route_lab/window_host.py) with at
  most two reads including prefetch and failures. The size rule reads a
  receipt up to 512 bytes whole and requests a bounded window otherwise.
  The task rule tries a position or metadata lookup first and uses the
  size rule when the selector declines. Both arms have permission to
  display the entire file. A tool call cannot grant access.
- Use the [same two local models, cache and scoring rules](ROUTING_EVALUATION.md).
  A pass needs exactly the requested JSON values with evidence. Accept
  a single JSON fence in the main score. Also require bare JSON on every
  turn in the strict score. A last or middle element needs visible
  evidence of the array boundary or length.
- Pair both policies on every question. Use both orders, balance
  positions within each order and reverse the first policy for the
  smaller model. Use 1.5B then 4B for order one and 4B then 1.5B for
  order two. Run serially, giving 192 attempts on 24 questions.
- Report the change in completion in percentage points and the fraction
  saved in logical tokens, fresh tokens and total elapsed time for each
  model. Count every attempt including failures. Use all 24 questions
  for the primary comparison. Inspect cost per success, both-success
  pairs, first-prompt equality, order and sensitivity to individual files
  separately. Do not pool the result with the earlier 36.

The procedure and policies are fixed before scoring the new inputs.

## What changed on the new files?

**On 24 receipts, both models processed about 12.5% fewer tokens.**
The task rule improved completion on both models when one JSON code
fence was accepted. On 1.5B a consumer requiring bare JSON got one
fewer pass. The 4B completion improvement rested on one question.

The comparison design was fixed at `7450284` and the inputs at
`23aa2db`. Six initial receipts matched earlier input digests and
were replaced before inference. The final 24 receipt digests are
distinct from the previous 256. The original files may have appeared
in other views. Receipts ranged from 225 to 14,555 bytes. Four were at
most 512 bytes, ten were 513 to 4,096 and ten were larger. Question
wording and size distribution differ from the generated set.

Counts and token measurements are per order. Elapsed changes cover
both orders and all failures. The policies had identical menus.
Every attempt used one read and one model turn. There was no prefix
reuse, so logical tokens and fresh tokens coincide here. Most of the
difference is the 1,385 input tokens saved per order for each model.

| Model | Passed | Strict | Gained / lost | Change (pp) | Logical saved | Fresh saved | Time saved |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 4B | 20 → 21 | 19 → 21 | 1 / 0 | +4.17 | 12.53% | 12.53% | 11.50% |
| 1.5B | 13 → 15 | 2 → 1 | 4 / 2 | +8.33 | 12.51% | 12.51% | 11.16% |

| Model | Policy | Evidence | Passed | Strict | Input | Output | Fresh | Order 1 (s) | Order 2 (s) | Total (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4B | Size | 20 | 20 | 19 | 10,699 | 271 | 10,970 | 82.19 | 70.11 | 152.30 |
| 4B | Task and size | 21 | 21 | 21 | 9,314 | 282 | 9,596 | 69.80 | 64.99 | 134.79 |
| 1.5B | Size | 20 | 13 | 2 | 10,699 | 628 | 11,327 | 20.03 | 36.18 | 56.21 |
| 1.5B | Task and size | 21 | 15 | 1 | 9,314 | 596 | 9,910 | 18.29 | 31.65 | 49.94 |

The task policy selected a specific row or pair on 13 questions and
metadata on four. It used the same window as the size policy on the
other seven. Those seven gave identical first prompts and answers.
Even there, runtime varied. The both-pass row overlaps the other rows
and conditions on the observed outcome.

| Model | Subset | Questions | Passed | Fresh saved | Total seconds | Time saved |
| --- | --- | --- | --- | --- | --- | --- |
| 4B | Different first read | 17 | 16 → 17 | 17.89% | 107.69 → 89.12 | 17.25% |
| 4B | Same first read | 7 | 4 → 4 | 0.00% | 44.61 → 45.67 | −2.38% |
| 4B | Both passed | 20 | 20 → 20 | 14.08% | 125.31 → 109.44 | 12.67% |
| 1.5B | Different first read | 17 | 11 → 13 | 18.02% | 37.35 → 31.52 | 15.61% |
| 1.5B | Same first read | 7 | 2 → 2 | 0.00% | 18.86 → 18.41 | 2.36% |
| 1.5B | Both passed | 11 | 11 → 11 | 11.76% | 22.20 → 19.86 | 10.55% |

The next table charges all failures to the cost of the successful
answers. A bare-JSON consumer of 1.5B would spend much more per usable
answer. Of 15 passing task-policy replies, 14 used a code fence.
The size policy had 11 fenced successes out of 13.

| Model | Policy | Fresh / pass | Seconds / pass | Fresh / strict pass | Seconds / strict pass |
| --- | --- | --- | --- | --- | --- |
| 4B | Size | 548.50 | 3.807 | 577.37 | 4.008 |
| 4B | Task and size | 456.95 | 3.209 | 456.95 | 3.209 |
| 1.5B | Size | 871.31 | 2.162 | 5,663.50 | 14.053 |
| 1.5B | Task and size | 660.67 | 1.665 | 9,910.00 | 24.968 |

The two orders produced the same per-question answers, token counts
and grades. The first two columns below are time savings within each
order. The next two group pairs by which policy ran first. The last
two show the range after excluding each question once, keeping both
orders. These ranges check sensitivity to one input. They do not
predict performance on a new population.

| Model | First order | Second order | Task first | Size first | Omit one, time saved | Omit one, fresh saved |
| --- | --- | --- | --- | --- | --- | --- |
| 4B | 15.08% | 7.29% | 10.01% | 12.81% | 10.02% – 13.08% | 11.90% – 13.14% |
| 1.5B | 8.73% | 12.51% | 14.63% | 7.65% | 10.00% – 12.64% | 11.82% – 13.21% |

### Where answers changed

The table includes all changes in either scoring rule. The IDs omit
the `public-` prefix used in [the cases](../tests/route_lab/public_inputs.py).
For `batch-record`, a 33rd run was absent from the default window.
Both models copied it successfully after a specific read. The 4B
strict gain on `native-sample` came from the reply format.

| Model | ID suffix | Bytes | Passed | Strict | Fresh |
| --- | --- | --- | --- | --- | --- |
| 4B | batch-record | 8948 | 0 → 1 | 0 → 1 | 515 → 417 |
| 4B | native-sample | 5690 | 1 → 1 | 0 → 1 | 484 → 358 |
| 1.5B | atomic-read | 10438 | 1 → 0 | 0 → 0 | 510 → 391 |
| 1.5B | batch-record | 8948 | 0 → 1 | 0 → 0 | 539 → 425 |
| 1.5B | compact-opening | 5097 | 0 → 1 | 0 → 0 | 469 → 362 |
| 1.5B | contract-size | 14555 | 0 → 1 | 0 → 0 | 489 → 380 |
| 1.5B | stats-anchor | 280 | 1 → 0 | 1 → 0 | 368 → 345 |
| 1.5B | native-sample | 5690 | 0 → 1 | 0 → 0 | 504 → 366 |

Both 1.5B regressions had sufficient evidence. On `atomic-read`, it
returned the output size (10,438) for the scanned byte count (7,139).
On `stats-anchor`, it returned 1 for the last heading's line number
(28). Do not treat a successful projection as a successful answer.

## Follow-up on counting from one

Three Chinese ordinal questions mentioned both the starting point
and one requested position. The selector treated the extra ordinal
as a possible second target. A size-based window missed the requested
row in all three cases. The fourth ordinal question was already handled.

An optional [host setting](ROUTING.md#counting-from-one) recognizes
a separate counting clause in a trusted receipt request. The model
continues to see the original task. Keep the same two-read limit,
grants, tool text and evidence checks. The change was tested against
the previous task policy on **all four ordinal questions**, in two
orders per model. These 32 attempts revisit known cases. They add no
independent questions and do not alter the results for the 24 above.

| Model | Evidence | Passed | Strict | Fresh | Fresh saved | Total seconds | Time saved |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 4B | 1 → 4 | 1 → 4 | 1 → 4 | 1811 → 1508 | 16.73% | 15.29 → 12.88 | 15.74% |
| 1.5B | 1 → 4 | 1 → 4 | 0 → 0 | 1850 → 1540 | 16.76% | 7.69 → 6.80 | 11.63% |

| Model | Order 1 (s) | Order 2 (s) | First order saved | Second order saved |
| --- | --- | --- | --- | --- |
| 4B | 7.66 → 6.34 | 7.63 → 6.54 | 17.16% | 14.31% |
| 1.5B | 3.02 → 2.60 | 4.67 → 4.20 | 14.02% | 10.08% |

The previous policy reproduced its original prompts, replies, receipts,
grades and tokens on all four questions. The English query kept the
same evidence in both policies. All eight 1.5B replies with the option
enabled were fenced. Answer correctness and strict compatibility still
need separate checks. All 24 public inputs were also checked through
the host adapter, comparing all three first reads to the study driver.
The optional setting changes three first reads.

## Repeat the comparison

Use a full clone containing the source revision, a release build and
the [local model environment](ROUTING_EVALUATION.md). Run these Bash
commands from the checkout root. Freezing the receipts uses only local
Git objects and the four read-only commands. The input module checks
the original source hashes, exact receipt bytes and question bindings
against a pinned manifest. Use a new directory for each run.

~~~sh
T=tests/route_lab
BIN="$PWD/target/release/praxis-next"
RUN="$(mktemp -d)"
python3 -B "$T/public_inputs.py" "$BIN" "$RUN/inputs"
driver=(python3 -B "$T/controlled.py" --suite public --binary "$BIN" --folder "$RUN/inputs")
"${driver[@]}"
~~~

Set `MODEL4` and `MODEL15` to the corresponding local model directories.
Each model invocation performs its own warm-up. Keep the resulting
transcripts private. Replay the saved model replies and check evidence
before extracting numeric measurements.

~~~sh
logs=()
for i in 1 2; do
  sequence=(15 4)
  if [[ $i == 2 ]]; then sequence=(4 15); fi
  for m in "${sequence[@]}"; do
    mirror=()
    model="$MODEL4"
    if [[ $m == 15 ]]; then model="$MODEL15"; mirror=(--mirror); fi
    path="$RUN/public-$m-$i.jsonl"
    "${driver[@]}" --model "$model" --order "$i" "${mirror[@]}" --out "$path"
    logs+=("$path")
  done
done
"${driver[@]}" --replay "${logs[@]}"
python3 -B "$T/public_summary.py" "$RUN"/public-4-?.jsonl
python3 -B "$T/public_summary.py" --mirror "$RUN"/public-15-?.jsonl
~~~

### Check the published results offline

The [numeric observations](repository-routing.json) include all 192
measurements. Under each model, `items` maps the public question name to
its size in bytes, first operation for each arm, first-prompt equality
and two observations per arm in order. The top-level `fields` list names
each column. Wall time uses microseconds. A strict pass requires every
reply to be bare JSON and the final answer to satisfy the evidence rule.
Logical tokens equal input plus output. Fresh tokens subtract cached input.

~~~sh
python3 -B tests/route_lab/public_summary.py --check docs/repository-routing.json
python3 -B tests/route_lab/check_results.py --overview
~~~

These commands recompute totals and matched outcomes from the numeric
rows. They cannot re-grade a private response or reproduce CPU load.

### Recheck the counting change

Use the same variables and input directory. Keep the separate log names.

~~~sh
driver=(python3 -B "$T/controlled.py" --suite counting --binary "$BIN" --folder "$RUN/inputs")
"${driver[@]}"
logs=()
for i in 1 2; do
  sequence=(15 4)
  if [[ $i == 2 ]]; then sequence=(4 15); fi
  for m in "${sequence[@]}"; do
    mirror=()
    model="$MODEL4"
    if [[ $m == 15 ]]; then model="$MODEL15"; mirror=(--mirror); fi
    path="$RUN/counting-$m-$i.jsonl"
    "${driver[@]}" --model "$model" --order "$i" "${mirror[@]}" --out "$path"
    logs+=("$path")
  done
done
"${driver[@]}" --replay "${logs[@]}"
~~~

For the two replayed orders per model, use `--counting`. The final
command checks the [32 published observations](counting-routing.json)
without transcripts or models. The policy revision used for this
follow-up was `55de7de`.

~~~sh
python3 -B "$T/public_summary.py" --counting "$RUN"/counting-4-?.jsonl
python3 -B "$T/public_summary.py" --counting --mirror "$RUN"/counting-15-?.jsonl
python3 -B "$T/public_summary.py" --counting --check docs/counting-routing.json
~~~
