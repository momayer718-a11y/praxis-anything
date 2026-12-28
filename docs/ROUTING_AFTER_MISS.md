# How should a host respond when the first lookup misses?

**Report the miss and ask for a different query.** On 24 new questions
that started without evidence, this recovered a net five answers for
Qwen3 4B and six for Qwen2.5 1.5B. It also cost 14.70% and 34.01% more
fresh tokens. A further suggestion about the file format and size did
not increase either pass count. The helper now uses the shorter notice
by default. It is an opt-in host feature.

The [earlier comparison](ROUTING_GUIDANCE.md) prompted this check.
All three 4B questions that passed under model planning but failed under
prefetch on the original 80 with the answer reminder showed the same
pattern. The model spent its remaining call on the original hint again.

## Controlled recovery after a miss

This follow-up asks what a host should tell the model when the first
authorized lookup has already returned `needs_query`. It uses the same
two local models, binary, generation settings and scoring as the
[planning prompt comparison](ROUTING_GUIDANCE.md).

The six previous misses include two questions about the same TOML
manifest and four JSON questions. They exposed the repeated operation
and serve as regressions. The next 24 inputs are new, synthetic JSON
documents deliberately selected for a deferred first hint. In each of
three size tiers eight questions ask for one or two named scalar values,
half in English and half in Chinese. All values can be found with one
typed projection. The test checks this with the executable before
inference. It also checks that answering without the projection or
other supporting evidence fails.

One native call has already been spent on the same failed hint. Each
policy leaves exactly one native call. Permissions, model menu, scoring,
the answer reminder and retry limits stay the same. The following
messages are alternatives in the planning step.

| Label | Planning message |
|---|---|
| `prior` | Keep the earlier example of a valid `focus` request. |
| `fixed` | Say the first lookup gave no evidence and ask for a different query. |
| `auto` | Add a suggestion based on file type, size and the existing grants. |

In this fully authorized experiment the last policy suggests trying
`read` up to 4,096 raw bytes and a JSON fields query for larger files.
A raw file at the limit can still overflow the response envelope.
The [optional helper](ROUTING.md#after-a-deferred-hint) returns text
only. No policy performs an automatic second read or blocks the model
from repeating an unhelpful request.

Each question ran in all three positions per policy, in three shuffled
rotations. The two models use mirrored orders. This gives 108 attempts
on the six regressions and 432 on new inputs. Neither subset measures
how often a first lookup misses in ordinary use. The primary comparison
is the size and format suggestion versus the fixed miss notice on the
new 24. The previous example is reported separately.

## What changed in the answers

Arrows follow **prior → fixed → specific** (`auto` in the logs).
Counts are per rotation. A repeated hint is a second native invocation
that reproduced the same unhelpful receipt. Evidence means that the
requested facts were visible. Passing also requires a correct answer.
Both scoring rules gave the same pass counts here. Each model repeated
the same responses and token counts across rotations. The six prior
controls also reproduced the earlier prompts, receipts and replies.

| Questions | Model | Passed | Evidence | Repeated hints |
| --- | --- | --- | --- | --- |
| 6 | 4B | 2 → 6 → 6 | 2 → 6 → 6 | 4 → 0 → 0 |
| 24 | 4B | 10 → 15 → 15 | 10 → 16 → 16 | 11 → 0 → 0 |
| 6 | 1.5B | 0 → 3 → 2 | 0 → 4 → 4 | 2 → 0 → 0 |
| 24 | 1.5B | 1 → 7 → 7 | 1 → 9 → 10 | 21 → 0 → 0 |

The 1.5B model gained seven new answers and lost one with the fixed
message. Among those 24 questions the specific advice swapped one
pass for one failure. It yielded evidence for one more question.
Among the six old questions it cost the smaller model one pass.

| Raw bytes | Model | Passed | Evidence | Repeated hints |
| --- | --- | --- | --- | --- |
| ≤512 | 4B | 4 → 7 → 7 | 4 → 8 → 8 | 4 → 0 → 0 |
| 513–4,096 | 4B | 6 → 8 → 8 | 6 → 8 → 8 | 2 → 0 → 0 |
| >4,096 | 4B | 0 → 0 → 0 | 0 → 0 → 0 | 5 → 0 → 0 |
| ≤512 | 1.5B | 0 → 4 → 4 | 0 → 5 → 6 | 8 → 0 → 0 |
| 513–4,096 | 1.5B | 1 → 3 → 3 | 1 → 4 → 4 | 5 → 0 → 0 |
| >4,096 | 1.5B | 0 → 0 → 0 | 0 → 0 → 0 | 8 → 0 → 0 |

**No policy recovered a single large input.** With the fixed notice,
the 4B model tried eight whole reads over the output limit. Given the
specific advice it still tried seven, plus one nonexistent field.
The 1.5B model with specific advice produced two over-limit reads,
four rejected reads and two cases without a second native call. None
gave the model the facts it needed. These sizes apply to the JSON
inputs here. They do not define a general cutoff for other operations.

## Costs and timing

The [published results](deferred-routing.json) count all three orders,
including failed attempts. The table below shows paired gains and
losses per rotation. A negative saving means an increase.

| Questions | Model | Comparison | Gained / lost | Logical saved | Fresh saved | Time saved |
| --- | --- | --- | --- | --- | --- | --- |
| 6 | 4B | Fixed vs prior | 4 / 0 | −29.71% | −51.26% | −25.93% |
| 6 | 4B | Specific vs fixed | 0 / 0 | −5.03% | −3.72% | −5.04% |
| 24 | 4B | Fixed vs prior | 5 / 0 | −9.09% | −14.70% | −0.80% |
| 24 | 4B | Specific vs fixed | 0 / 0 | −4.90% | −3.80% | 0.68% |
| 6 | 1.5B | Fixed vs prior | 3 / 0 | −25.61% | −59.16% | −35.80% |
| 6 | 1.5B | Specific vs fixed | 0 / 1 | 9.84% | 3.87% | −11.05% |
| 24 | 1.5B | Fixed vs prior | 7 / 1 | −0.53% | −34.01% | −25.27% |
| 24 | 1.5B | Specific vs fixed | 1 / 1 | 10.37% | −0.64% | 14.18% |

Logical and fresh tokens are per rotation. Fresh tokens exclude the
prefix reused within the same attempt. Total seconds sum all three
orders. The last column sums the per-question median time across the
three runs, roughly the duration of one run.

| Questions | Model | Prompt | Logical | Fresh | Total seconds | Sum of medians (s) |
| --- | --- | --- | --- | --- | --- | --- |
| 6 | 4B | Prior | 3,497 | 2,027 | 61.45 | 19.78 |
| 6 | 4B | Fixed | 4,536 | 3,066 | 77.39 | 25.89 |
| 6 | 4B | Specific | 4,764 | 3,180 | 81.29 | 27.61 |
| 24 | 4B | Prior | 17,020 | 10,523 | 310.37 | 92.23 |
| 24 | 4B | Fixed | 18,567 | 12,070 | 312.86 | 99.29 |
| 24 | 4B | Specific | 19,476 | 12,529 | 310.74 | 100.69 |
| 6 | 1.5B | Prior | 3,917 | 1,785 | 21.82 | 7.29 |
| 6 | 1.5B | Fixed | 4,920 | 2,841 | 29.64 | 10.67 |
| 6 | 1.5B | Specific | 4,436 | 2,731 | 32.91 | 11.67 |
| 24 | 1.5B | Prior | 18,918 | 7,986 | 106.04 | 36.23 |
| 24 | 1.5B | Fixed | 19,019 | 10,702 | 132.84 | 47.48 |
| 24 | 1.5B | Specific | 17,046 | 10,771 | 114.00 | 40.12 |

The machine was under unusually high load during part of this study.
The 4B prior policy on the new questions took 137.74, 99.93 and 72.71
seconds in successive rotations. The direction of the 4B time effect
depends on the order. On the new 24 the 1.5B specific notice saved time over fixed
in all three orders, despite the extra fresh tokens. These are observed
latencies on one machine. Use the spread when interpreting small changes.

| Questions | Model | Comparison | Order 1 | Order 2 | Order 3 | Sum of medians |
| --- | --- | --- | --- | --- | --- | --- |
| 6 | 4B | Fixed vs prior | −10.90% | −42.51% | −30.33% | −30.89% |
| 6 | 4B | Specific vs fixed | −0.11% | −1.93% | −16.21% | −6.63% |
| 24 | 4B | Fixed vs prior | 4.21% | −0.72% | −10.42% | −7.66% |
| 24 | 4B | Specific vs fixed | 9.08% | −8.99% | −1.01% | −1.41% |
| 6 | 1.5B | Fixed vs prior | −41.61% | −36.98% | −31.21% | −46.46% |
| 6 | 1.5B | Specific vs fixed | −4.90% | −11.44% | −14.31% | −9.32% |
| 24 | 1.5B | Fixed vs prior | −22.32% | −21.95% | −30.91% | −31.08% |
| 24 | 1.5B | Specific vs fixed | 3.71% | 13.04% | 21.41% | 15.51% |

## Reproduce the follow-up

Use the [standalone preparation](ROUTING_EVALUATION.md) for the
original 80-question inputs. Use a clean output directory. As in the
[other controls](ROUTING_CONTROLS.md#run-locally), set `MODEL`, `LABEL`
and the Bash array `mirror` separately for each model. Use a different
label for each model.

~~~sh
python3 -B "$T/defer_inputs.py" --binary "$BIN"
driver=(python3 -B "$T/controlled.py" --suite defer --binary "$BIN" --folder "$RUN")
"${driver[@]}"
logs=()
for i in 1 2 3; do
  path="$RUN/$LABEL-deferred-$i.jsonl"
  "${driver[@]}" --model "$MODEL" --order "$i" "${mirror[@]}" --out "$path"
  logs+=("$path")
done
"${driver[@]}" --replay "${logs[@]}"
python3 -B "$T/defer_summary.py" "${logs[@]}"
~~~

Check the [published aggregate](deferred-routing.json) without a model
or any raw transcripts.

~~~sh
python3 -B tests/route_lab/defer_summary.py --check docs/deferred-routing.json
~~~

The arithmetic check adds all three size tiers back to the 24-question
set. It checks per-order totals, common passes, gains, losses, tokens
and elapsed percentages. It cannot authenticate the outputs or timings.
