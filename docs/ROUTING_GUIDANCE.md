# Can the planner close the gap?

The first equal-budget test exposed avoidable problems with tool requests.
We kept the file and query permissions, parser, scoring rule, per-turn
generation limit and two-call budget fixed and repeated the comparison
with two changes to the prompt. Every row compares a model planning its
first read on the left with the host initiating a task-based read on the
right. Both can use the same operation. Both pay for every native call.

- **Plain** keeps the original menu and budget notice.
- **Example** adds a valid `{"op":"focus"}` request at the planning step and
  explains that the file is already bound. Both policies receive this
  message if they need an initial model decision. A successful first read
  skips this step.
- **Reminder** also adds a short instruction after a complete tool result.
  It asks for a bare JSON answer if the evidence is sufficient, or another
  lookup within budget. All extra text is counted. There is no new retry.

We picked the reminder comparison as the primary follow-up before running
either variant. The full set of conditions is reported below. Plain on the
80 existing questions reuses 640 previous attempts. The other five
conditions add 1,856, giving 2,496 attempts in these comparisons. The
two rotations per model repeat the same questions. Counts and tokens
are per rotation. Time is the sum across both rotations, including failures.
Negative savings indicate extra work.

[Method and reproduction](ROUTING_CONTROLS.md#reproduce-the-planning-examples) ·
[Results by order](standalone-routing.json) ·
[Standalone study](ROUTING_EVALUATION.md)

## Results on 80 existing questions

| Model | Prompt | Passed | Bare JSON passes | Gain (pp) | Logical saved | Fresh saved | Time saved |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 4B | plain | 54 → 74 | 54 → 74 | +25.00 | 57.89% | 24.41% | 20.42% |
| 4B | example | 69 → 70 | 69 → 70 | +1.25 | 63.94% | 32.94% | 46.04% |
| 4B | reminder | 64 → 72 | 64 → 72 | +10.00 | 57.67% | 28.87% | 30.30% |
| 1.5B | plain | 2 → 27 | 1 → 25 | +31.25 | 49.90% | 6.11% | 13.92% |
| 1.5B | example | 13 → 26 | 13 → 24 | +16.25 | 62.34% | 25.52% | 23.93% |
| 1.5B | reminder | 37 → 49 | 37 → 26 | +15.00 | 57.58% | 21.88% | 25.61% |

The 4B planner went from 54 to 69 passes after receiving a legal request
example. Prefetch went from 74 to 70. The comparison narrowed to one
extra pass. With the reminder the difference was eight. A claim that
prefetch adds 20 passes regardless of the planning prompt would overstate
the result. The 1.5B model was particularly sensitive to the output format.

## Results on 24 independent questions

| Model | Prompt | Passed | Bare JSON passes | Gain (pp) | Logical saved | Fresh saved | Time saved |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 4B | plain | 16 → 20 | 16 → 20 | +16.67 | 61.75% | 32.86% | 39.82% |
| 4B | example | 18 → 20 | 18 → 20 | +8.33 | 65.16% | 36.59% | 36.67% |
| 4B | reminder | 17 → 21 | 17 → 21 | +16.67 | 61.38% | 33.88% | 33.68% |
| 1.5B | plain | 3 → 13 | 3 → 8 | +41.67 | 39.79% | 0.58% | 21.80% |
| 1.5B | example | 7 → 13 | 7 → 8 | +25.00 | 59.82% | 25.08% | 36.92% |
| 1.5B | reminder | 12 → 15 | 12 → 13 | +12.50 | 43.11% | 6.78% | 17.41% |

The new set uses 18 command receipts, three source files for first-match
lookups and three short excerpts. It has 24 new content digests. Twelve
questions are in Chinese and twelve in English. All 24 initial automatic
reads produced evidence. The planner alone saw the example on this set.
The automatic traces were identical between plain and example, including
the generated tokens. With the reminder, switching to bare JSON reduced
the 1.5B gain from three passes to one. Other repositories, large hosted
models and long multi-file tasks still need their own measurements.

## Cost of the reminder comparison

| Questions | Model | CLI calls | Logical | Fresh | Total seconds |
| --- | --- | --- | --- | --- | --- |
| 80 | 4B | 106 → 91 | 65,876 → 27,884 | 37,136 → 26,414 | 564.13 → 393.20 |
| 80 | 1.5B | 118 → 89 | 67,585 → 28,672 | 33,973 → 26,540 | 195.15 → 145.18 |
| 24 | 4B | 31 → 26 | 21,018 → 8,118 | 12,278 → 8,118 | 175.19 → 116.19 |
| 24 | 1.5B | 22 → 26 | 14,331 → 8,153 | 8,746 → 8,153 | 49.65 → 41.01 |

The 1.5B model spent **four more native calls** on the new inputs with
prefetch, while its model turns fell from 44 to 24. A model can end a
conversation early with an incorrect answer or make no query at all.
Both behaviors count towards the measured totals.

| Questions | Model | Gained | Lost | More fresh | Both passed | Time saved on common passes |
| --- | --- | --- | --- | --- | --- | --- |
| 80 | 4B | 11 | 3 | 0 | 61 | 26.59% |
| 80 | 1.5B | 19 | 7 | 5 | 30 | 22.70% |
| 24 | 4B | 5 | 1 | 0 | 16 | 30.22% |
| 24 | 1.5B | 4 | 1 | 6 | 11 | 24.22% |

Gains and losses count questions per rotation. “More fresh” counts
questions that used more tokens after prefix reuse. Time on common
passes is a retrospective comparison on the intersection of two sets
of successes. The main percentages include all failures.

### Output format can reverse the cost per success

On 1.5B with the reminder and 80 questions, 23 of the automatic policy's
49 passes needed removal of one enclosing fence on the **final reply**.
The planner's 37 passes all used bare JSON. In each rotation the planner
used 33,973 fresh tokens and prefetch used 26,540. Dividing the full
observed cost by passes gives two different answers.

| Scoring | Planner fresh/pass | Auto fresh/pass | Planner s/pass | Auto s/pass |
|---|---:|---:|---:|---:|
| One fence allowed | 918.19 | 541.63 | 2.637 | 1.481 |
| Bare JSON only | 918.19 | 1,020.77 | 2.637 | 2.792 |

Counting all failures, fresh tokens per success fell 41.01% under the
first rule and rose 11.17% under the second. Seconds per success fell
43.82% or rose 5.87%. These are alternative scores on the same attempts.
A host that terminates on a formatting error could incur different costs.
See `check_results.py --per-pass` for both scores on every policy.

## What changed at the planning and answer steps?

First focus counts the planner's exact `{"op":"focus"}` requests as
its first action. Planner errors count tool responses labeled
`request_or_open_failed`, including invalid requests. One question
can cause multiple errors. “No object” counts final replies without a
usable JSON object. A scalar does not meet the output contract.

### Existing 80

| Model | Prompt | First focus | Planner errors | Evidence | No object | Turns |
| --- | --- | --- | --- | --- | --- | --- |
| 4B | plain | 0 | 7 | 63 → 78 | 0 → 0 | 194 → 86 |
| 4B | example | 4 | 4 | 77 → 74 | 0 → 0 | 200 → 86 |
| 4B | reminder | 4 | 0 | 77 → 74 | 0 → 0 | 185 → 86 |
| 1.5B | plain | 0 | 86 | 14 → 76 | 5 → 37 | 189 → 89 |
| 1.5B | example | 30 | 18 | 67 → 72 | 2 → 37 | 218 → 89 |
| 1.5B | reminder | 30 | 10 | 67 → 72 | 3 → 4 | 198 → 88 |

On 74 questions the automatic lookup returned usable input for the
first prompt. The example never reached the model on those questions,
and all replies matched the plain version. On the six initial misses
the example could suggest repeating a lookup that had just failed.
With the reminder, all three 4B losses against planning involved this
repeat and exhausted the remaining call. On another question the same
repeat occurred and both policies failed. Among the four remaining
4B failures, two lacked sufficient evidence after sampling and two had
the evidence but supplied an incorrect answer.

### Independent 24

| Model | Prompt | First focus | Planner errors | Evidence | No object | Turns |
| --- | --- | --- | --- | --- | --- | --- |
| 4B | plain | 0 | 1 | 22 → 22 | 1 → 0 | 56 → 24 |
| 4B | example | 0 | 1 | 23 → 22 | 0 → 0 | 57 → 24 |
| 4B | reminder | 0 | 0 | 23 → 22 | 1 → 0 | 55 → 24 |
| 1.5B | plain | 0 | 8 | 5 → 22 | 3 → 1 | 42 → 24 |
| 1.5B | example | 16 | 2 | 16 → 22 | 0 → 1 | 52 → 24 |
| 1.5B | reminder | 16 | 0 | 16 → 22 | 0 → 0 | 44 → 24 |

The 1.5B planner made the exact focus request first on 16 new questions
with an example. The 4B planner never made that request first on this
set. A better planning prompt can affect other operations too. A change
in the error count alone cannot explain every difference in passes.

## Sensitivity to timing and order

| Questions | Model | Prompt | Order 1 / 2 | Median saving per question | Without slowest questions | Candidate first / second |
| --- | --- | --- | --- | --- | --- | --- |
| 80 | 4B | plain | 15.69% / 24.89% | 23.84% | 24.98% | 23.44% / 17.58% |
| 80 | 4B | example | 51.59% / 39.50% | 37.48% | 40.60% | 45.50% / 46.64% |
| 80 | 4B | reminder | 31.53% / 29.27% | 27.23% | 27.71% | 30.29% / 30.31% |
| 80 | 1.5B | plain | 14.13% / 13.70% | 16.16% | 14.04% | 15.98% / 11.88% |
| 80 | 1.5B | example | 21.79% / 26.02% | 28.12% | 20.76% | 23.71% / 24.16% |
| 80 | 1.5B | reminder | 25.84% / 25.36% | 22.20% | 22.21% | 24.67% / 26.48% |
| 24 | 4B | plain | 43.43% / 34.83% | 34.14% | 35.42% | 40.28% / 39.33% |
| 24 | 4B | example | 37.24% / 36.11% | 37.01% | 35.14% | 37.45% / 35.90% |
| 24 | 4B | reminder | 33.08% / 34.34% | 30.78% | 32.67% | 33.16% / 34.22% |
| 24 | 1.5B | plain | 21.01% / 22.59% | 5.14% | 13.45% | 20.67% / 22.85% |
| 24 | 1.5B | example | 37.69% / 36.20% | 29.33% | 27.53% | 39.09% / 34.78% |
| 24 | 1.5B | reminder | 20.09% / 14.24% | 19.00% | 15.43% | 20.18% / 14.51% |

These are [additional diagnostics](ROUTING_CONTROLS.md#run-locally).
The slowest-question check removed four matched questions from 80 and
one from 24 across both orders, ranked by the slowest single execution on
either path. We selected this check after observing slow calls. In the
first 4B example rotation 13 planner attempts and one automatic attempt
exceeded ten seconds. The 46.04% total reduction fell to 40.60% in the
sensitivity check. The reminder comparison on the same questions
showed 30.30% and 27.71%, respectively. Run times are paired within
each prompt condition. Absolute differences between prompt conditions
can reflect machine load.
