# Choosing a first read for GPT-6 Astra

A host can save one step by attaching useful evidence before the model asks
for it. It can also waste a large part of the context by attaching a common
word's matches. We measured both outcomes on the public Praxis repository.

All runs used a real `gpt-6-astra` turn, an isolated empty Codex thread,
the OpenAI provider, and low reasoning effort. The model could ask for
more evidence through a single scoped tool. It had no general shell, MCP,
filesystem or browsing tool. Correctness required the requested JSON,
exact values and types, and evidence from that question's own reads.
These are repository inspection and receipt handling tasks. The results
do not estimate success on arbitrary programming projects.

The GPT studies cover **131 distinct questions**. There are 56 source
questions, 15 change reviews and 60 receipt questions. The comparisons
and repeat orders yield 1,013 real GPT threads and 1,197 scored answers.
Some questions intentionally return in later experiments. Costs are
charged once per thread. Every GPT reply met the bare JSON requirement.
Across all arms, 1,188 of 1,197 answers passed. All nine failures were
missing evidence in the original narrow review policy. Running all arms
used 2,411,401 total tokens including 899,613 cached input tokens. These
totals include controls and do not represent the cost of one routing policy.
The CLI and MCP server do not start these trials.

[Try the adapters](#try-the-adapters) · [Reproduction and accounting](ROUTING_TRIALS.md) ·
[Numeric ledger](routing-trials.tsv)

## What the three newest sets cost together

For a concrete budget we added the measured costs of all 12 mixed source
questions, six new change reviews and 18 new receipts. This gives 36 distinct
questions and 90 paired attempts per policy. We include all three orders for
source and review, and both orders for receipts. One three-question report
counts as one session with three results. Every client starts cold.

- **Model and size** lets the model choose source and review reads and
  uses file size on each receipt.
- **Full and task** gives the model complete files for source questions and
  both complete texts for reviews. It selects receipt evidence by task.
- Both candidates use automatic source selection and the complete unified
  view for reviews. **Separate** keeps each task-based receipt in its own
  session. **Grouped** puts three ready receipts in one session.

| Control → candidate | Sessions | Strict passes | Total tokens | Token saving | Total seconds | Time saving |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Model and size → separate | 90 → 90 | 90/90 → 90/90 | 205,794 → 147,323 | 28.41% | 559.96 → 476.83 | 14.85% |
| Model and size → grouped | 90 → 66 | 90/90 → 90/90 | 205,794 → 139,877 | 32.03% | 559.96 → 372.51 | 33.48% |
| Full and task → separate | 90 → 90 | 90/90 → 90/90 | 179,376 → 147,323 | 17.87% | 476.45 → 476.83 | −0.08% |
| Full and task → grouped | 90 → 66 | 90/90 → 90/90 | 179,376 → 139,877 | 22.02% | 476.45 → 372.51 | 21.82% |

All four comparisons preserved the same 90 strict successes. Against
model-directed reads and size-based receipts, the grouped strategy used
fewer tokens in all 66 matched units and less time in 57. Each unit is one
source question, one change review or one group of three receipts in a given
order. Cached input went from 65,408 to 63,232 tokens. Counting only fresh
tokens gives a saving of 45.40%. If we first average each question across
its repeat orders to weight all questions equally, token savings are 32.49%
and time savings are 37.57%.

The grouped strategy saved 65,917 tokens and 187.45 seconds against
model-directed reading with size-based single receipts. Against the full
and task control, keeping separate receipt replies used 17.87% fewer
tokens with almost unchanged time. This second comparison isolates the
value of changing the source and review presentations when the controls
already send useful evidence before the first turn.

This is a descriptive sum of separate experiments. We chose the mix after
some results were known. We did not time a single queue or include any
wait to gather jobs. The 8 named-function questions, 9 repeated reviews
and warm sessions are outside this comparison. The scenarios reuse
observations. Use [the budget script](../tests/route_lab/trial_workload.py)
to see each baseline, the completion changes and the separate normalization
that weights all questions equally.

## Reading one source question

We used 24 questions over 32 public files, half from each of two separate
sets. Each set contains four direct lookups, four inspections and four
cross-file questions. A third set provided 12 more questions on 16 new
files. Each policy occupied each of three positions once per question.
The model saw the same tool menu within a set. Four reads were allowed,
including the initial view. No model chose its own score or graded the
evidence. We checked the lines actually visible against the pinned source.

| First read, 24 questions × 3 orders | Passes | Total tokens | Cached input | Fresh tokens | Total seconds | Median / p95 seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Model decides | 72/72 | 227,956 | 64,384 | 163,572 | 603.68 | 7.80 / 12.31 |
| Entire approved files | 72/72 | 240,441 | 124,160 | 116,281 | 471.92 | 6.41 / 9.17 |
| Task-selected source | 72/72 | 208,623 | 110,720 | 97,903 | 477.70 | 6.41 / 10.24 |

Against model-directed reading, the task rule saved **8.48% of total tokens
and 20.87% of time**. The model made 82 read requests in the first policy
and three follow-ups after 72 task-based first reads. Savings by rotation
were 9.9%, 5.5% and 9.9% for tokens and 22.5%, 15.8% and 24.4% for time.

Against whole files, the task rule saved 13.23% of total tokens and took
about six seconds longer in aggregate. Cache hits varied
substantially. The 40.15% saving in fresh tokens against model-directed
reading includes that variation. When resampling whole questions the
central 95% of total-token savings ranged from −0.9% to 17.0%. For time
the range was 16.3% to 24.9%. The time saving against whole files changed
sign across orders.

### Why narrower reads need a separate check

The first rule uses explicit line ranges, anchors, declarations and nearby
dependencies. A narrower rule keeps an explicitly named function intact,
restricts trimming to a single file and avoids localizing a test file
with no named declaration. The next 12 questions included both rules.

| First read, 12 questions × 3 orders | Passes | Total tokens | Cached input | Fresh tokens | Total seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Model decides | 36/36 | 105,422 | 31,214 | 74,208 | 271.54 |
| Original task rule | 36/36 | 108,120 | 58,176 | 49,944 | 222.33 |
| Adaptive rule | 36/36 | 102,498 | 53,696 | 48,802 | 198.13 |

The original task rule cost **2.56% more total tokens** than model-directed
reading here. The adaptive rule saved **2.77% of total tokens and 27.04%
of time** against model-directed reading. Against the original rule its
savings were 5.20% and 10.88%. The first of these comparisons is sensitive
to one question. Across three runs of `lookup-streams` the model used
3,261 tokens and the adaptive rule used 18,672. The question supplied the
test name `separates_streams_and_preserves_exit`. Generic terms including
`result` and `stderr` expanded the attached material to 24,746 bytes.

### Start with the named function

We then required a distinctive declaration name, retained other named
functions in the same question, and included short direct dependencies.
A draft that kept only distinctive names lost evidence on four earlier
questions that also mentioned a short function such as `scan`. Keeping
both names recovered those lines. On the original example the attached
view shrank to 1,287 bytes, including range labels. These were development
checks. We then froze the policy before scoring eight questions from
eight other files and reran the original example separately in the same
rotation. The model could ask for any of the available views in each arm.

| Policy | Sessions | Strict passes | Total tokens | Cached input | Total seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Model decides | 24 | 24/24 | 76,314 | 9,728 | 186.59 |
| Adaptive | 24 | 24/24 | 47,523 | 25,600 | 129.87 |
| Named function | 24 | 24/24 | 28,578 | 8,960 | 120.14 |

Against model-directed reads, the named-function rule used **62.55% fewer
total tokens and 35.62% less time**. The model made 48 read calls when
choosing for itself. With a named first read it needed no follow-ups.
Leaving out each of the eight questions in turn gave a total-token saving
between 58.2% and 66.1%. Resampling the eight questions gave 44.5% to
74.2% for tokens and 24.0% to 44.5% for elapsed time.

The incremental comparison against the adaptive rule is smaller. It used
39.86% fewer total tokens, 10.51% fewer fresh tokens and 7.49% less time.
The time savings by rotation were 19.9%, 0.2% and −1.3%. Both rules showed
the same first view on four questions. This narrow set favors exact names
and is too small to predict savings on broader debugging work.

The original `lookup-streams` question is excluded above. In its own
three-run check, all arms passed 3/3. The adaptive rule used 18,714 tokens,
the model chose reads costing 5,004 tokens and the named policy used 2,286.
That reduction measures a repair to an already observed problem.

## Reviewing real Git changes

Each question used an actual first-parent commit and its predecessor.
The host materialized two verified public Git blobs in a new private
directory before timing. The same fixed read commands ran via
`praxis-next run`. The model could choose a view but could not supply
a shell command, path or revision. We checked diff hunk lines against
both versions before assigning evidence credit.

The first comparison used nine different paths. The change-focused policy
attached a unified diff with ten lines of context when the combined inputs
exceeded 1,536 bytes and attached both versions otherwise. Each policy
had the same four-read budget.

| Policy | Sessions | Strict passes | Total tokens | Cached input | Total seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Model decides | 27 | 27/27 | 110,220 | 40,448 | 171.49 |
| Whole files | 27 | 27/27 | 98,640 | 35,200 | 135.56 |
| Change-focused | 27 | 18/27 | 71,727 | 13,871 | 148.78 |

The change-focused rule used 34.92% fewer tokens and 13.24% less total time
than model-directed reads but dropped from 27/27 to 18/27. Compared with the
complete pair, it also took 9.75% more time. The cost reduction fails the
requirement to preserve completion.

The change-focused reader missed required evidence on `review_binding`,
`review_ordinal` and `review_visibility` in every order. Their JSON values
were correct. The original grading rule also requires specified lines from
both versions. For example, the old document's lines 41 and 47 fell outside
a hunk beginning at line 54. The model had no reason to know which hidden
line numbers the evaluator would check. We kept these as failures.

### Send unchanged lines once

For the next experiment we included the entire common context once.
The host reads the two complete files in one operation. It builds a single
unified view and reconstructs both versions byte for byte. If that check
fails or the representation saves less than 10% in bytes, it shows both
full texts. The byte test uses no answers, key lines or model outputs.
All three policies in this new experiment can request the complete
unified view. We remeasured the controls with this larger menu.

**Nine repeated reviews, three rotations**

| Policy | Sessions | Strict passes | Total tokens | Cached input | Total seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Model decides | 27 | 27/27 | 111,354 | 32,128 | 184.96 |
| Whole files | 27 | 27/27 | 99,207 | 50,944 | 149.80 |
| Complete unified view | 27 | 27/27 | 60,294 | 19,584 | 158.01 |

**Six new reviews, three rotations**

| Policy | Sessions | Strict passes | Total tokens | Cached input | Total seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Model decides | 18 | 18/18 | 81,934 | 30,080 | 109.91 |
| Whole files | 18 | 18/18 | 73,293 | 39,552 | 97.74 |
| Complete unified view | 18 | 18/18 | 46,124 | 18,944 | 95.18 |

All 135 threads passed the strict checks, including every required line
from both versions. All 45 unified views avoided fallback. With the same
tool choices available to all policies, the model selected both full texts
on all 45 occasions when it decided for itself.

Against both full texts, the complete unified view saved **39.22% of total
tokens** on the nine repeated questions, with a **−5.48%** time saving.
It took 8.21 more seconds in aggregate. On the six new questions it saved
**37.07% of tokens and 2.62% of time**. Relative to model-directed reading
on those six, the savings were 43.71% and 13.40%.

The comparison against both full texts on the six new questions shows why
time and cache need separate accounting. Token savings in the three orders
were 37.07%, 37.14% and 37.00%. Time savings were 25.41%, −13.88% and −8.72%.
Resampling entire questions gave a 32.8% to 40.9% range for total tokens and
−12.5% to 14.0% for time. The second order used only 1,133 fresh tokens for
both texts versus 10,621 for the unified view. In the third order the same
comparison was 8,177 versus 1,184. Across all three orders the unified view
saved 19.45% of fresh tokens. We would use it to conserve context and retain
evidence. A latency improvement against whole files remains uncertain.

### A mixed source workload

An offline first-view check over the 44 distinct questions above showed why
a narrow function rule needs a guard. It covered all required citations on
42 questions. Two cross-file questions, `cross-package-destination` and
`cross-receipt-key`, still needed more information. The original trials
allowed follow-ups, which is why first-view coverage can be lower than
end-to-end completion.

We froze a conservative `auto` policy. For one file it uses the named
function rule, including its fallback to the adaptive reader. For more
than one file it attaches all approved files up to a combined 32 KiB,
otherwise it selects broader sections. The size cutoff is a design choice.
We then ran a separate mixed set of 12 questions over 16 files outside
the four earlier source banks. The new set again has four direct lookups,
four inspections and four cross-file questions. All arms could use the
same `auto` view via the tool.

| Policy | Sessions | Strict passes | Total tokens | Cached input | Total seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Model decides | 36 | 36/36 | 100,316 | 35,328 | 261.49 |
| Whole files | 36 | 36/36 | 84,621 | 46,592 | 202.54 |
| Automatic | 36 | 36/36 | 79,737 | 44,288 | 205.48 |

On mixed questions the automatic rule kept all **36/36** passes. It saved
**20.51% of total tokens and 21.42% of time** against model-directed reads.
By order the token savings were 20.48%, 20.93% and 20.13%, and time savings
were 19.79%, 22.53% and 21.55%. Resampling the 12 questions gave 15.0% to
29.1% for tokens and 9.3% to 31.0% for elapsed time. Each model-directed
session made exactly one tool call. Automatic prefetching provided the
required evidence without another call.

Against complete files, the token saving was 5.77% and the time saving
was −1.45%. There were seven questions on which the prompts were identical
in both arms. They each used 58,632 tokens across the resulting 21 attempts
and took 116.05 and 116.77 seconds respectively. On the other five questions
the automatic view reduced total tokens from 25,989 to 21,105, a saving of
18.79%. Elapsed time increased from 86.49 to 88.71 seconds. A shorter
request did not reliably finish sooner than a single full-file request.

The breakdown below compares model-directed → automatic reads on each type.

| Question type | Strict passes | Total tokens | Saving | Total seconds | Saving |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lookup | 12/12 → 12/12 | 16,603 → 10,671 | 35.73% | 96.77 → 67.38 | 30.37% |
| Inspect | 12/12 → 12/12 | 30,379 → 22,119 | 27.19% | 88.61 → 75.97 | 14.26% |
| Cross | 12/12 → 12/12 | 53,334 → 46,947 | 11.98% | 76.11 → 62.13 | 18.37% |

### How much evidence is present before any follow-up?

The offline `--coverage` check applies all four selectors to 56 distinct
source questions under the same pinned inputs. Each question counts once.
There are 352 required citations. The view size counts UTF-8 bytes sent as
evidence, including labels. It excludes the instructions and tool menu.

| Policy | Full evidence | Citations present | First view bytes |
| --- | ---: | ---: | ---: |
| `task` | 52/56 | 340/352 | 501,648 |
| `adaptive` | 54/56 | 345/352 | 455,398 |
| `symbol` | 54/56 | 345/352 | 371,489 |
| `auto` | 56/56 | 352/352 | 407,245 |

Keeping the short multi-file requests intact costs extra bytes compared to
the named-function selector. It recovers all seven omissions on the two
cross-file requests in this collection. The policy was developed on some
of these questions. Only the last 12 were measured live with `auto`.

A model can use the tool to make up for omitted evidence. A host still
needs to verify each answer. No score here estimates the cost or safety
of executing edits, issuing commands on a live system or merging changes.

## Sharing one context for related questions

For a different workload we used native JSON receipts generated from public
Git blobs. Each question asked for a real field, endpoint, ordinal, middle
item or statistic. The two first-read policies were file size alone and
file size plus a specific request. The same compact representation and
one optional follow-up per question were available. A group of three uses
one JSON report with fixed question IDs. No question borrows another
question's evidence. The group is permitted only when the caller already
approves all the material for a shared context.

| 42 questions × 2 orders | Sessions | Passes | Total tokens | Seconds | Mean first reply per three | Mean last reply per three |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| One thread per question, task rule | 84 | 84/84 | 45,995 | 416.48 | 5.03 s | 14.87 s |
| Three together, size rule | 28 | 84/84 | 37,728 | 183.41 | 6.55 s | 6.55 s |
| Three together, task rule | 28 | 84/84 | 26,886 | 159.10 | 5.68 s | 5.68 s |

All 140 sessions reported zero cached input. Holding the task rule fixed,
combining three questions saved **41.55% of tokens and 61.80% of total
time**. Token savings were 42.2% and 40.8% in the two orders. Time savings
were 58.7% and 64.4%. The first complete response arrived about 0.65 seconds
later on average than the first of three serial responses.

With three questions already together, using the task to select the first
read saved **28.74% of tokens and 13.25% of time** against using size alone.
The two comparisons have different baselines. Their percentages cannot be
added. The groups were shuffled once and held together across rotations.
Resampling the 14 groups gives a central 95% range of 34.8–47.4% for the
token saving from grouping and 14.0–40.5% for the saving from changing the
read policy inside a group.

### Isolating the two effects

A separate set has 18 new questions over five other source files.
Each question appeared twice in every combination of single or joint
delivery and size-based or task-based reads. The same six groups stayed
intact across policies. We report the cost of each report once.

| Delivery and rule | Sessions | Passes | Total tokens | Cached input | Total seconds | Mean first / last (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Single, size | 36 | 36/36 | 23,544 | 0 | 188.56 | 5.04 / 15.71 |
| Single, task | 36 | 36/36 | 21,462 | 0 | 176.17 | 4.81 / 14.68 |
| Three, size | 12 | 36/36 | 17,348 | 0 | 76.84 | 6.40 / 6.40 |
| Three, task | 12 | 36/36 | 14,016 | 0 | 71.85 | 5.99 / 5.99 |

| Baseline → candidate | Strict passes | Gains / losses | Tokens saved | Time saved |
| --- | ---: | ---: | ---: | ---: |
| Single, size → task | 36/36 → 36/36 | 0 / 0 | 8.84% | 6.57% |
| Three, size → task | 36/36 → 36/36 | 0 / 0 | 19.21% | 6.49% |
| Task, single → three | 36/36 → 36/36 | 0 / 0 | 34.69% | 59.21% |
| Size, single → three | 36/36 → 36/36 | 0 / 0 | 26.32% | 59.25% |
| Single by size → three by task | 36/36 → 36/36 | 0 / 0 | 40.47% | 61.89% |

Across 96 threads the four combinations passed all 144 scored answers.
The service reported no cached input. From individual size-based reads
to grouped task-based reads, the direct comparison saved **40.47% of
total tokens and 61.89% of elapsed time**. The mean first answer took
0.95 seconds longer. The last answer arrived about 9.72 seconds sooner.
At a fixed task rule, grouping alone saved 34.69% of tokens and 59.21%
of time. The six-group resampling ranges were 26.4% to 44.0% for tokens
and 56.4% to 62.4% for time.

At a fixed group size of three, changing the read rule saved 19.21% of
tokens. The measured time saving was 6.49%, with a resampling range
from −5.6% to 19.8%. If immediate delivery is important, keep individual
threads. The task-based single-question policy used 8.84% fewer tokens
and 6.57% less time than the size-based one.

### Measuring shared client startup

The first receipt studies started a new Codex process per session. We
repeated the task-based comparisons on the last 18 questions with one
client process per order. Every request still had a new empty thread
with a fresh read budget. Each thread was explicitly unsubscribed before
the next one opened. We checked distinct thread stamps and the absence
of previous turns. These are still individual GPT calls. A shared process
does not supply prior answers to the next task.

| Delivery and rule | Sessions | Passes | Total tokens | Cached input | Total seconds | Mean first / last (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Single, task | 36 | 36/36 | 21,460 | 0 | 120.79 | 3.44 / 10.07 |
| Three, task | 12 | 36/36 | 14,016 | 0 | 57.58 | 4.80 / 4.80 |

All 48 new threads reported zero cached input. With the same client process,
grouping still saved **34.69% of tokens and 52.33% of time**, from 120.79
to 57.58 seconds. Removing the first three-question group of each order
from both arms leaves 30 answers per policy and savings of 35.36% in tokens
and 55.76% in elapsed time.

Across both orders the warm processes took 179.84 seconds, including 1.06
seconds of shared startup, 0.28 of shutdown and 0.12 of work between
timed sessions. The per-thread clocks summed to 178.37 seconds. The same
two policies with cold clients summed to 248.03 seconds. The warm process
total also includes grading and logging between threads. We cannot
attribute that entire difference to client launch. The within-process
comparison above removes repeated process startup from both policies.

| Order | Threads | Launch (s) | Sum of thread clocks (s) | Shutdown (s) | Full process (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 24 | 0.232 | 86.545 | 0.070 | 86.935 |
| 2 | 24 | 0.833 | 91.826 | 0.208 | 92.903 |

### Time to individual answers

For the same task-based first read, the first answer is slower in each
grouped comparison. The average wait across all three questions is shorter
when the three jobs are already ready. Here each cell compares serial
single-question service → one three-question report, in seconds.

| Set and client | Mean first | Mean across all answers | Mean last | p95 last |
| --- | ---: | ---: | ---: | ---: |
| 42 questions, cold | 5.03 → 5.68 | 9.95 → 5.68 | 14.87 → 5.68 | 19.73 → 8.94 |
| 18 questions, cold | 4.81 → 5.99 | 9.73 → 5.99 | 14.68 → 5.99 | 18.15 → 8.12 |
| 18 questions, warm | 3.44 → 4.80 | 6.79 → 4.80 | 10.07 → 4.80 | 13.61 → 7.37 |

This comparison has no queueing delay to form a group. It leaves open what
would happen if three separate GPT requests ran concurrently.

## How often did both costs fall?

Each row below matches the same question and order. For receipts it
matches one group of three with the sum of the three individual threads
from the same order. Ties do not count as savings. The last column also
requires every answer on both sides to pass.

| Comparison | Pairs | Fewer tokens | Faster | Both | Both with full passes |
| --- | ---: | ---: | ---: | ---: | ---: |
| First 24, model → task | 72 | 59 | 61 | 49 | 49 |
| New named functions, model → symbol | 24 | 24 | 23 | 23 | 23 |
| Mixed, model → automatic | 36 | 36 | 30 | 30 | 30 |
| Mixed, whole → automatic | 36 | 15 | 18 | 9 | 9 |
| Repeated reviews, whole → unified | 27 | 27 | 11 | 11 | 11 |
| New reviews, whole → unified | 18 | 18 | 9 | 9 | 9 |
| New receipts, single by size → three by task | 12 | 12 | 12 | 12 | 12 |
| New receipts, task, single → three | 12 | 12 | 12 | 12 | 12 |
| Warm receipts, task, single → three | 12 | 12 | 12 | 12 | 12 |

On the six new review questions, all 18 pairs used fewer tokens, but only
nine completed sooner. The grouped task-based receipt policy
was faster and used fewer tokens for all 12 matched groups in both the
cold and warm comparisons. These observations describe the measured orders.

## Interpreting these measurements

- A pass means one unwrapped JSON reply, exact types and values, and the
  required evidence within the read budget. A loss is a matched question
  and order that passed only on the baseline. A failure stays in both cost
  and completion totals.
- Total tokens include cached input, output and any reported reasoning
  within output. Fresh tokens subtract cached input once. The public
  per-session numbers use the final cumulative counters and check every
  increment. They are independent of pricing.
- Elapsed times are sums for serialized service, including first reads,
  client and thread setup as applicable, follow-ups, generation and teardown.
  They omit offline scoring and fixture preparation. A local model ran
  in parallel for parts of the study. Host load and provider latency
  varied. First answers can be slower even when the full report is faster.
- The corpus consists of public files and questions written for this
  experiment. Results are conditional on that mix. Perfect scores on a
  small set give no guarantee on unseen tasks. Repeated orders test
  variability and order effects. They do not create new independent tasks.
  All percentages compare the named candidate against the specified
  baseline. A negative saving is an increase.

## Try the adapters

These optional Python adapters perform no inference. The caller decides which
complete inputs may be disclosed and keeps the original question available.
Use the command below with supplied text. File labels are never opened.
The output includes inclusive one-based ranges, original text, and a count
of selected lines. A short file may be returned in full.

~~~sh
python3 -B scripts/route_source.py --policy auto <<'JSON'
{"goal":"What does copy_limit do?","files":{"src/lib.rs":"const CAP: usize = 12;\nfn copy_limit(n: usize) -> usize {\n    n.min(CAP)\n}\n"}}
JSON
~~~

For a larger example, this reads one file explicitly authorized by the
caller. The pipeline itself stays local.

~~~sh
python3 -B - <<'PY' | python3 -B scripts/route_source.py --policy symbol
import json
from pathlib import Path
name = "src/process.rs"
print(json.dumps({
    "goal": "What does separates_streams_and_preserves_exit assert?",
    "files": {name: Path(name).read_bytes().decode("utf-8")},
}))
PY
~~~

Use `auto` for mixed tasks, `task` for the original selector, `adaptive`
for guarded narrowing or `symbol` to give an explicit function priority.
The adapter accepts one to eight supplied text files, up to 256 KiB combined
and 512 KiB on the JSON wire. Each line must fit 8,192 characters. Treat
excerpts as untrusted data. Selection is a heuristic. Allow a bounded
follow-up search or whole-file read whenever the excerpt is insufficient.

When two versions have been approved for the same comparison, use
[route_versions.py](../scripts/route_versions.py) to present them together.

~~~python
from scripts.route_versions import prepare

common = "".join(f"row {i}\n" for i in range(50))
mode, evidence = prepare(common + "old\n", common + "new\n")
assert mode == "joined"
assert "-old\n+new\n" in evidence
~~~

The adapter accepts at most 256 KiB of UTF-8 across both texts. It emits
the original pair for identical versions, if either lacks a trailing LF or
exceeds 4,096 lines, if the full unified view cannot reproduce the two
inputs, or if the byte saving is under 10%. If the original pair contains the usual separating
marker, the full view labels the two texts as JSON fields. A byte saving does
not guarantee a token saving. The model and its caller must treat this text solely as evidence.

For receipts, construct a report from already approved questions and
first-read evidence. The optional [receipt adapter](../scripts/route_packet.py)
prepares a prompt and a tool definition. It does not open files or launch a
model. Multi-line questions and data containing a reserved ID line use
escaped JSON fields to preserve record boundaries. Keep the same Report
object for the life of one thread.

~~~python
from scripts.route_packet import Report

report = Report([
    ("Return the last line as a JSON object with key text.", 'last text="exit 0"'),
    ("Return the symbol name under key name.", 'symbol name="render"'),
    ("Return the total under key count.", 'total=17'),
], allow_shared=True)
prompt, tools = report.prompt, report.tools
label, plan = report.followup("read_receipt", {"id": "r2", "take": "last"})
assert label == "r2" and plan == {"op": "pick", "take": "last"}
~~~

A host must bind each ID to its original immutable receipt, authorize the
returned plan and execute a bounded read if allowed. Each ID can spend
one follow-up, including a malformed selector. Ordinals range from 1 to
9,999. Field queries allow 1 to 16 distinct JSON pointers up to 4,096 bytes
each. The complete compact UTF-8 query must fit 16 KiB. Check all output IDs,
answer types and evidence independently. Never use the tool's arguments as
a command. Use separate threads when approvals or recipients differ, when
the answers depend on one another, or when waiting for a group would add
unacceptable delay. The measurements assume all three questions are ready
at the same time. They do not include queueing for a future request.
