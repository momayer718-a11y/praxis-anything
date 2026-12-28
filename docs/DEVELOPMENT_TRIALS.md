# Can a first read save work on a real bug?

Keep source prefetch optional. The selector chooses what code an agent sees
before editing. Each comparison holds the GPT model fixed. On 16 Python
and Rust issues in Praxis Anything, first attempts used 13.3% fewer tokens
and took 10.5% less time under routing. The routed agents lost 11 assignments
the controls completed and gained five.

The five issues tried after freezing the policy give a more direct test of
reuse. After adding later compatibility checks and review flags, only the
JSON root scalar issue passed all 18 pairs in both conditions. It saved 2.4%
in tokens and 5.4% in time. Elsewhere, equal counts can conceal different
failures. Before rollout, keep existing successful cases and known failures
in the target repository's test suite. Track lost assignments alongside
total cost per accepted result.

The first row includes failures on the original 576 attempts. The next
two rows include repairs and charge all 881 sessions. Each row has
288 pairs. A positive saving means the routed group spent less. Gains and
losses count pairs passed by only the routed group or only the control.

| All 16 issues | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| First, original checks | 266/288 | 260/288 | 5 / 11 | +13.3% | +10.5% |
| Last, all scored executable checks | 182/288 | 178/288 | 4 / 8 | +6.8% | +5.4% |
| Last, all checks and review flags | 161/288 | 155/288 | 7 / 13 | +6.8% | +5.4% |

On the five later issues the rule was fixed before either round began. Under strict screening the control qualified on 37/90 first attempts and routing on 34/90. Including failed attempts, tokens per qualifying result were 7.8% higher and time per result was 5.0% higher. Only 18 of the 32 jointly qualifying pairs saved both.

One issue in that five-issue sample used identical starting prompts. Neither arm had a strict pass there. Across just the four issues that triggered prefetch, tokens per qualifying result were 1.0% lower and time was 1.9% higher.

GPT-6 Astra qualified on exactly the same 16 of 32 assignments in both arms under the strict final review. Including all its failures and repairs, the routed arm used 8.4% fewer tokens and took 8.8% less time. On first attempts for the five later issues alone, it qualified on the same four of ten assignments, with tokens 6.4% lower and time 7.0% lower across all ten. On the four passes alone, tokens were 3.1% lower and time was 1.5% higher.

Across all nine models, six issues passed every final strict check on both sides. The 108 pairs on those issues used 6.0% fewer tokens and took 4.0% less time in aggregate under routing. Evaluation determined this subset, so the selector could not have identified it in advance.

On the first 11 issues with one same-model repair available, the control passed 178/198 (89.9%) and routing passed 176/198 (88.9%). Total tokens were 13.0% lower and cumulative time was 10.7% lower. The pass-rate difference was -1.0 percentage points. Both conditions passed 169 pairs. The routed condition alone passed 7, the control alone passed 9, and both failed 13. On joint successes, tokens were 10.6% lower and elapsed time was 9.6% lower.

The frozen rule then ran in 108 new sessions on three other defects. Across all 54 pairs the control passed 54 and the routed group passed 52. Tokens were 0.6% higher and time was 2.1% lower. Two related follow-up defects added 72 sessions. All stages together used 881 distinct coding sessions and 15,438,397 tokens, including repairs. Separate blind reviewers examined 663 distinct nonempty patches by issue in 91 batches. The totals do not charge the reviewers. One coding session failed before its final response. The last usage report is included.

The control passed some pairs that routing lost. This sample does not establish equal reliability.

## What the two agents did

A control agent chose its own searches and reads. A routed agent started with
up to 6,400 bytes of selected source and could still inspect anything on the
same allowed list. For named issues the host looked for Python definitions,
small dependencies, Rust declarations or linked modules. For symptom reports
the host matched issue words and the public reproducer against source and
looked for a similar implementation in a second file. A missing or ambiguous
match could defer to the agent.

Both agents had the issue, a failing test and 15 to 35 source paths. Each
could search, read, apply exact replacements and run the public tests.
An initial excerpt, read or matching search counted as inspection of the
corresponding file before editing, so prefetch could save a tool action.
An edit ran tests by default. A successful submission needed a passing test
on its final version. Both groups had the same limits of 14 tool actions,
five test runs and two edited files per session. No agent had a shell or a
copy of the reference fix. A separate process checked the final diff against
the approved files, basic source hygiene, public tests, two unseen suites and
existing regressions.

The local Codex account exposed nine GPT models. Each passed a tool probe.
Every measured session used a fresh process and independent thread at the
common `low` effort. There were 198 matched pairs across 11 issues and
two rounds, with each pair's order reversed in the second round. The agents
worked serially for timing. On these first 11 issues the 396 first attempts and 118 new
repair sessions account for 514 distinct threads. An
additional repair phase raised the total to 661. Model probes and
audit agents are outside these counts. The threads are distinct. Repairs inherit prior edits, and repeated attempts on one issue are related observations.

## First attempts on all 16 issues

These 576 sessions cover the first 11 issues, three new ones
and two related follow-ups. Every agent attempted an edit. An edit succeeded
in 288 control sessions and 287 routed sessions.
The two arms ran public tests in 287 and 288
sessions, with 421 and 397 runs. The last
version passed those tests in 282 and
280 sessions. Independent acceptance also checks
unseen cases, regressions, edit scope and action limits.

| Original tests, one attempt | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| All nine models | 266/288 | 260/288 | 5 / 11 | +13.3% | +10.5% |
| gpt-6.3-astra | 32/32 | 32/32 | 0 / 0 | +21.9% | +12.7% |
| gpt-6.2-astra | 32/32 | 32/32 | 0 / 0 | +20.9% | +8.9% |
| gpt-6.2-sol | 31/32 | 32/32 | 1 / 0 | +14.4% | +10.0% |
| gpt-6.1-terra | 31/32 | 32/32 | 1 / 0 | +14.2% | +8.1% |
| gpt-6.1-sol | 32/32 | 32/32 | 0 / 0 | +12.3% | +8.7% |
| gpt-6-astra | 32/32 | 32/32 | 0 / 0 | +6.1% | +7.9% |
| gpt-6-sol | 28/32 | 26/32 | 0 / 2 | +8.0% | +12.6% |
| gpt-6-luna | 23/32 | 18/32 | 0 / 5 | +17.7% | +10.8% |
| gpt-5.6-luna | 25/32 | 24/32 | 3 / 4 | +10.5% | +13.1% |

The control used 4,367,567 tokens and 6,820.1 seconds. Routing used
3,785,486 tokens and 6,100.6 seconds. Costs include first-attempt
failures. Each study fixed its tests and routing approach before dispatch.
Their combined results describe a mix of work. A gain is a routed-only
pass in the same model, issue and round. A loss is a control-only pass.
Negative savings mean higher cost.

| Astra family | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| First attempts | 96/96 | 96/96 | 0 / 0 | +15.6% | +9.7% |
| After repairs and all scored executable checks | 65/96 | 65/96 | 1 / 1 | +7.9% | +6.7% |
| After repairs, additional checks and review | 57/96 | 56/96 | 2 / 3 | +7.9% | +6.7% |

The Astra group comprises GPT-6 Astra, GPT-6.2 Astra and GPT-6.3 Astra.
The second row includes all actual repairs and applicable additional tests.
The third treats specific defect flags as failures on the same revisions
and costs.

## What passed on the first 11 issues

| Stage | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| Original checks | 185/198 | 183/198 | 4 / 6 | +18.6% | +13.0% |
| Added checks | 140/198 | 138/198 | 5 / 7 | +18.6% | +13.0% |
| Same checks as for repair | 140/198 | 138/198 | 5 / 7 | +18.6% | +13.0% |
| After one repair opportunity | 178/198 | 176/198 | 7 / 9 | +13.0% | +10.7% |

A gain means only the routed condition passed. A loss means only the control
passed. The first three rows regrade the initial timing and token receipts.
The second adds the review cases. The third also checks surviving revisions
against the expanded suites used on repairs. The last row charges the timed
additional checks, confirmations and all repairs.

For these 11 issues, blinded agents reviewed 268 distinct nonempty patch and issue combinations initially, 384 cumulatively through the first repair phase and 530 through the additional repair phase. They flagged 303 possible defects, made 21 minor observations and cleared 206. After one repair opportunity, 109 of 396 submissions carried a defect flag, including 69 of the 354 that passed the executable checks. Rejecting every flagged patch would leave 144 control and 141 routed passes.

Reviewers received the original code, issue and a patch without the model,
condition or scores. The [review record](../tests/dev_lab/review.json)
keeps these judgments separate from acceptance. Counterexamples became
executable checks for both arms. They include changed question identities in
a schedule, conflicting array names on either side of a conjunction,
compatibility with earlier log records, spaces before Rust visibility
qualifiers and Markdown behavior at the command boundary. The extra cases
were added during the study and have a different status from the original
registered tests. One disputed review concerned an unsupported window mode
after exhaustion. The historical fix and the current project both return
the budget error. The task covers queries and prefetches. The review flag is
preserved in the sensitivity analysis without adding a new supported mode.
Another review accepted a three-arm order that repeated questions and
omitted others. Its nine entries had only six distinct run keys, so the
project log reader rejected every order. The review flag is retained.

| Condition | Fresh repair sessions | Recovered | Still failed | Added tokens | Repair and verification, seconds |
| --- | --- | --- | --- | --- | --- |
| Control | 58 | 38 | 20 | 1,648,630 | 1,912.8 |
| Routed | 60 | 38 | 22 | 1,604,710 | 1,819.5 |

The table charges only the new repairs and their tests. The full workflow also includes 97.74 seconds across both arms for rechecking initial submissions.

A failed version received one new agent from the same model and condition.
It started from the prior edits with failure categories and, where available,
a public example of the missing behavior. It did not receive the private
verification suite. These totals include unsuccessful repairs. A blocked edit
is a real workflow cost. For instance, a GPT-6 Luna parser submission and
its repair both attempted a dynamic import rejected by the host. Neither
produced a patch, although both incurred model and test costs.

## Token and time accounting

| What was measured | Control | Routed | Savings |
| --- | --- | --- | --- |
| Total tokens | 4,710,222 | 4,095,969 | +13.0% |
| Input | 4,536,487 | 3,938,942 | +13.2% |
| Cached portion of input | 3,358,511 | 2,988,990 | +11.0% |
| Output | 173,735 | 157,027 | +9.6% |
| Uncached input plus output | 1,351,711 | 1,106,979 | +18.1% |
| Source reads and searches | 725 | 439 | +39.4% |
| All tool actions | 1,219 | 914 | +25.0% |
| Participant test runs | 402 | 390 | +3.0% |
| Cumulative elapsed seconds | 7,005.2 | 6,258.7 | +10.7% |
| Session time in seconds | 6,589.48 | 5,847.20 | +11.3% |
| Independent verification in seconds | 415.73 | 411.53 | +1.0% |
| Median seconds per task | 22.47 | 20.13 | +10.4% |

| Population | Tokens saved | Uncached input and output saved | Time saved |
| --- | --- | --- | --- |
| All pairs, failures included | +13.0% | +18.1% | +10.7% |
| Both passed | +10.6% | +19.4% | +9.6% |
| Total cost per pass | +12.1% | +17.2% | +9.6% |

Cost per pass divides all work by the number of accepted results. The
joint-success comparison holds the matched issues fixed but excludes the
harder pairs on which either side failed. Neither estimate is a bill.
The model reports cached input within input and reasoning within output.
Session time includes startup, selection, model calls, tools, tests and
shutdown. Cumulative wall time adds independent automated verification.
Preparation of the common snapshots, breaks between runs, reviewer time
and research analysis are excluded.

| Metric | Control | Routed | Routed minus control |
| --- | --- | --- | --- |
| Sessions | 256 | 258 | +2 |
| Model requests | 1,475 | 1,172 | -303 |
| Input to first request | 257,211 | 459,446 | +202,235 |
| Input after first request | 4,279,276 | 3,479,496 | -799,780 |
| All output | 173,735 | 157,027 | -16,708 |
| First action attempted an edit | 0 | 37 | +37 |
| Rejected tool actions | 53 | 43 | -10 |

Prefetch added 202,235 input tokens in the first requests. Later requests
used 799,780 fewer input tokens and output fell by 16,708 tokens. The net
reduction was 614,253 tokens. Search and read calls dropped from 725 to 439,
and the agents made 303 fewer requests to the models. An extra excerpt pays
off when it replaces several searches or rereads. If the agent still has to
search, the added context can follow it through the rest of the session.

Order matters. Savings were 20.7% in tokens with the control first and
4.4% with the routed agent first. This makes a single run in a fixed order
a poor guide to future savings. The experiment cannot separate cache effects,
service load and variation in the generated edits.

## Differences across issues and models

All tables below use the full measured workflow unless marked as replays.
A negative saving is an increase.

| Issue | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| Named code | 124/144 | 122/144 | 7 / 9 | +14.1% | +10.1% |
| Symptoms only | 54/54 | 54/54 | 0 / 0 | +7.3% | +13.7% |

| Issue | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| Inline arrays and out-of-range ordinal reads | 18/18 | 18/18 | 0 / 0 | -1.3% | +9.3% |
| Escaped type names in JSON reply templates | 18/18 | 18/18 | 0 / 0 | +5.2% | +7.8% |
| Mixed-language array scope and conflicting labels | 8/18 | 4/18 | 2 / 6 | +28.4% | +16.6% |
| A byte-order mark before a heading or fence | 18/18 | 18/18 | 0 / 0 | -8.8% | +6.4% |
| Rust declaration modifiers and whitespace | 13/18 | 14/18 | 2 / 1 | +14.8% | +11.2% |
| UTF-8 and numeric validation of tool requests | 18/18 | 17/18 | 0 / 1 | -1.3% | -10.0% |
| Ordered neighbor balance within each question | 16/18 | 17/18 | 2 / 1 | +5.7% | +4.8% |
| Cache and timing validation across two modules | 15/18 | 16/18 | 1 / 0 | +11.9% | +14.5% |
| A false Markdown fence close truncates a section | 18/18 | 18/18 | 0 / 0 | -38.6% | +5.0% |
| Late prefetch exceeds a shared read budget | 18/18 | 18/18 | 0 / 0 | +14.8% | +17.7% |
| Anonymous constants consume Rust symbol budget | 18/18 | 18/18 | 0 / 0 | +33.8% | +16.8% |

| Model | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| gpt-6.3-astra | 22/22 | 20/22 | 0 / 2 | +8.2% | +10.0% |
| gpt-6.2-astra | 22/22 | 22/22 | 0 / 0 | +28.9% | +17.6% |
| gpt-6.2-sol | 21/22 | 21/22 | 1 / 1 | -5.9% | -3.1% |
| gpt-6.1-terra | 21/22 | 20/22 | 0 / 1 | +22.3% | +12.4% |
| gpt-6.1-sol | 21/22 | 20/22 | 0 / 1 | +19.4% | +12.7% |
| gpt-6-astra | 21/22 | 21/22 | 1 / 1 | +14.7% | +14.0% |
| gpt-6-sol | 18/22 | 18/22 | 0 / 0 | +14.2% | +3.7% |
| gpt-6-luna | 16/22 | 16/22 | 2 / 2 | +12.1% | +7.1% |
| gpt-5.6-luna | 16/22 | 18/22 | 3 / 1 | +11.3% | +16.1% |

For Rust anonymous constants both conditions passed 18/18 after one repair
was allowed. Routing saved 33.8% of tokens and 16.8% of time. The Markdown
section issue also reached 18/18 in each condition, yet prefetch increased
tokens by 38.6%. The multilingual scope issue illustrates the cost of an
early failure. The routed group spent 28.4% fewer tokens but passed only
4/18, against 8/18 for the control.

GPT-6.2 Astra passed 22/22 on each side at this stage, with 28.9% lower
tokens and 17.6% lower time when routed. For GPT-6 Astra the totals were
21/22 each. The same conflicting-array issue split both rounds. Only routing passed in the first round and only the control passed in the second.
GPT-6.2 Sol used 5.9% more tokens and 3.1% more time with routing. A model
name alone is insufficient to predict whether a particular change will help.

### Pairs where only one condition passed

A denotes the named task study and B the symptom study. Numbers are local to
the corresponding schedule.

| Pair | Task | Model | Round | Passed |
| --- | --- | --- | --- | --- |
| A11 | Mixed-language array scope and conflicting labels | gpt-6.1-terra | 1 | Control only |
| A16 | Rust declaration modifiers and whitespace | gpt-6-luna | 1 | Control only |
| A51 | Mixed-language array scope and conflicting labels | gpt-6.1-sol | 1 | Control only |
| A67 | Mixed-language array scope and conflicting labels | gpt-6.3-astra | 1 | Control only |
| A73 | Mixed-language array scope and conflicting labels | gpt-6-astra | 2 | Control only |
| A116 | Ordered neighbor balance within each question | gpt-5.6-luna | 2 | Control only |
| A121 | UTF-8 and numeric validation of tool requests | gpt-6-luna | 2 | Control only |
| A131 | Mixed-language array scope and conflicting labels | gpt-6.2-sol | 2 | Control only |
| A136 | Mixed-language array scope and conflicting labels | gpt-6.3-astra | 2 | Control only |
| A24 | Mixed-language array scope and conflicting labels | gpt-6.2-sol | 1 | Routed only |
| A28 | Mixed-language array scope and conflicting labels | gpt-6-astra | 1 | Routed only |
| A62 | Ordered neighbor balance within each question | gpt-5.6-luna | 1 | Routed only |
| A78 | Cache and timing validation across two modules | gpt-5.6-luna | 2 | Routed only |
| A87 | Rust declaration modifiers and whitespace | gpt-5.6-luna | 2 | Routed only |
| A94 | Ordered neighbor balance within each question | gpt-6-luna | 2 | Routed only |
| A103 | Rust declaration modifiers and whitespace | gpt-6-luna | 2 | Routed only |

## How stable were these differences?

| Order | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| First | 90/99 | 89/99 | 3 / 4 | +15.9% | +12.8% |
| Reversed | 88/99 | 87/99 | 4 / 5 | +10.3% | +8.4% |
| Control first | 89/99 | 89/99 | 4 / 4 | +20.7% | +14.1% |
| Routed first | 89/99 | 87/99 | 3 / 5 | +4.4% | +7.0% |

| Variation | Tokens saved | Time saved | Pass difference (pp) |
| --- | --- | --- | --- |
| Reweight 10,000 times | -3.1% to +25.9% | +2.8% to +17.0% | -8.1 to +4.0 |
| Omit one issue | +8.2% to +15.4% | +9.3% to +12.0% | -1.7 to +1.1 |
| Omit one model | +12.0% to +15.1% | +9.5% to +12.0% | -2.3 to +0.0 |

The first range uses the central 95% of 10,000 draws of the observed issues and
models with replacement. Both orders and both conditions stay together.
The other rows show the range after removing one complete issue or model.
These checks describe sensitivity to the mix of work. They provide no
population-level guarantee. Dropping the slowest control pair (meter, gpt-5.6-luna) leaves savings of +11.9% in tokens and +9.9% in time. Dropping the slowest routed pair (outline, gpt-5.6-luna) leaves savings of +14.7% in tokens and +11.1% in time. Omitting the 9 highest token pairs by maximum cost on either side gives +12.8% token savings and +9.6% time savings, with a pass difference of -2.1 points.

The client recorded 1 error notification in 1 otherwise completed pair. The counters, accepted model and turn completion were verified. Removing both sides of each affected pair gives +12.7% token and +10.7% time savings.

## Additional repairs with issue-specific review notes

After reproducing review findings, we added checks for numeric row totals,
missing required fields, large integer clocks, inconsistent proof flags,
repeated question groups, comma-separated array names,
physical text, opening labels and same-line code spans in Markdown, and late prefetches that
should be rejected before interpreting input. They disqualified 51 additional control and
54 additional routed submissions. The middle row below regrades
the first repair. The last row charges rechecking and all further work.

A further 147 sessions started from the remaining failures. In 97 cases this was a second repair. In 50 it was the first repair after a newly failed check.
They kept the same model and condition and received a short issue-specific
note based on the early review. Both arms got the same note for a given
issue. The notes are manually prepared. The comparison cannot separate their
effect from another attempt.

| Stage | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| One repair | 178/198 | 176/198 | 7 / 9 | +13.0% | +10.7% |
| Compatibility recheck | 127/198 | 122/198 | 3 / 8 | +13.0% | +10.7% |
| Final attempt | 145/198 | 144/198 | 2 / 3 | +8.9% | +7.6% |

Including this extension, control used 6,222,072 tokens and
151.7 minutes. Routing used 5,666,248 tokens
and 140.2 minutes. Among the 142 joint passes,
token usage was 10.1% lower and time was 7.5% lower.
Rejecting all patches flagged in static review would leave 124
control and 121 routed passes.

Counts are recovered results divided by actual additional attempts. This table charges just the new sessions and their verification. The earlier compatibility recheck is included in the cumulative totals above.

| Additional repair | Control recovered | Routed recovered | Tokens, both arms | Seconds, both arms |
| --- | --- | --- | --- | --- |
| Mixed-language array scope and conflicting labels | 0/18 | 0/18 | 883,585 | 1,566.1 |
| Rust declaration modifiers and whitespace | 1/5 | 0/4 | 331,798 | 461.8 |
| UTF-8 and numeric validation of tool requests | — | 1/1 | 25,822 | 32.5 |
| Ordered neighbor balance within each question | 11/12 | 16/16 | 264,563 | 525.4 |
| Cache and timing validation across two modules | 6/18 | 4/18 | 721,339 | 725.0 |
| A false Markdown fence close truncates a section | 0/18 | 0/18 | 816,370 | 888.6 |
| Late prefetch exceeds a shared read budget | — | 1/1 | 38,652 | 19.7 |
| Total | 18/71 | 22/76 | 3,082,129 | 4,219.1 |

Of 36 additional repairs on the truncated Markdown section, 0 qualified. Recorded test failures show at least 28 broke an existing opening label, 11 mishandled a bare carriage return and 8 let inline code hide the next section. These categories overlap. The repair brief mentioned real and false closing markers and line counts. It did not reveal the compatibility tests. This result reflects the information available to the agents as well as their code changes.

Reviewers also raised a two-arm example with eight rows but four distinct
run keys. We replayed the two- and three-arm examples through the project's
log reader, which rejected duplicate keys in every order and mirror.
Counting all defect flags after the final repair gives 124/198 control
and 121/198 routed passes on these 11 issues. Ignoring only the schedule
issue's static flags changes those counts to 136/198 and 135/198.
Executable checks, costs and the original verdicts are unchanged. This
sensitivity analysis drops all flags on that issue, including any that
address a different problem.

We separately reproduced review findings on three passing repairs. One
Rust change interpreted the Python expression `asyncdef is None` as a
declaration after `asyncdef = None`. Two log readers threw a type or
attribute error for a null turn instead of the expected assertion.
The historical reference reader also failed the null check. The current
project passed both examples, now covered by [regression tests](https://github.com/momayer718-a11y/praxis-anything/commit/e05826ef502878bf593329eda8c798e431bc50ff). These
follow-up inspections do not change the original executable results.
Their flags remain in the strict screen.

All percentages below are savings after the last attempt. The last two
columns restrict each model to pairs where both conditions passed.

| Model | Control | Routed | Joint passes | All tokens | All time | Joint tokens | Joint time |
| --- | --- | --- | --- | --- | --- | --- | --- |
| gpt-6.3-astra | 18/22 | 18/22 | 18 | -4.1% | +5.2% | +26.7% | +10.6% |
| gpt-6.2-astra | 18/22 | 18/22 | 18 | +19.6% | +14.3% | +31.3% | +15.7% |
| gpt-6.2-sol | 18/22 | 16/22 | 16 | -1.7% | +2.3% | +28.3% | +5.6% |
| gpt-6.1-terra | 16/22 | 16/22 | 16 | +15.8% | +5.2% | +11.9% | +5.4% |
| gpt-6.1-sol | 16/22 | 16/22 | 16 | +15.2% | +9.6% | +17.3% | +9.0% |
| gpt-6-astra | 16/22 | 16/22 | 16 | +9.3% | +10.0% | +7.6% | +8.0% |
| gpt-6-sol | 14/22 | 14/22 | 14 | +16.8% | +2.0% | +4.4% | +11.5% |
| gpt-6-luna | 14/22 | 15/22 | 13 | +10.2% | +4.8% | -39.4% | -22.8% |
| gpt-5.6-luna | 15/22 | 15/22 | 15 | +3.1% | +11.9% | +10.0% | +11.6% |

## Choosing a route and paying for a restart

The first round enabled prefetch for single-file Python excerpts over 1,024 bytes. Only the eight named issues enter this replay. The reversed round across nine models selected 27 of 72 pairs. With the additional checks, the control passed 42 and the rule passed 42. Total tokens were 8.1% lower and elapsed time was 5.3% lower. The other 45 pairs reused the control observations plus selection time. This calculation did not start new sessions. It does not measure the rule on unseen projects.

| Repriced rule | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| Uniform checks charged | 42/72 | 42/72 | 0 / 0 | +8.1% | +5.2% |
| Including first repair | 61/72 | 58/72 | 0 / 3 | +4.9% | +4.1% |
| Both repair phases, executable checks only | 54/72 | 54/72 | 0 / 0 | +6.9% | +4.1% |

The rule groups named tasks by language, excerpt size and linked files.
It requires at least two issues in a group, no additional failure under
either check, and at least one jointly passed pair under the expanded checks.
Both resources must decrease for the group and for the pairs that passed
those expanded checks in both conditions. A skipped prefetch uses the measured
control and an extra preparation charge. The rule was fixed before the
second named round. It does not use the symptom study for calibration.
The replay regrades initial attempts with the extra checks. The subsequent table includes the actual cost of checks and each repair budget.

| Offline estimate | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| One fresh restart allowed on either side | 146/198 | 147/198 | 3 / 2 | +10.9% | +8.8% |
| Full backup after failed repair | 178/198 | 185/198 | 7 / 0 | -15.0% | -11.8% |

The first replay gives each side one restart on clean code following an
initial failure. It uses the other order's control observation as a common
backup. The second lets the routed workflow invoke the entire control
workflow if it still fails after repair. That can cost up to four sessions,
and preserves observed control successes by construction. Both estimates
reuse recorded observations. There are no extra independent data points.

## Did the frozen rule transfer to new defects?

Three independent inspections found bugs in four more project files. Before
model trials, we reproduced every defect on commit 2b22758 and checked the
reference fixes against existing regressions and two withheld suites.
Separate agents wrote one withheld suite per issue without seeing any patch.
Each model tackled all three defects in both orders, with one attempt per
condition. All runs were new. We used the frozen first-round rule without
fitting on these tasks.

The rule prefetched for the two single-file issues. On the cross-file ordinal
issue it supplied no code. This gave both agents identical initial prompts
with fresh conversations to show variation without a routing difference.
In this trial both conditions accepted a literal edit to an existing regular
expression when all other syntax stayed identical. This avoided a false
positive in the earlier tool guard on lines containing `re.compile`.

| New tasks | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| All three issues | 54/54 | 52/54 | 0 / 2 | -0.6% | +2.1% |
| Both active issues | 36/36 | 36/36 | 0 / 0 | +22.5% | +8.6% |
| Root scalar proof | 18/18 | 18/18 | 0 / 0 | +2.4% | +5.4% |
| Private constant | 18/18 | 18/18 | 0 / 0 | +28.7% | +11.2% |
| Reverse ordinal, abstained | 18/18 | 16/18 | 0 / 2 | -22.4% | -6.8% |
| Replayed findings, all issues | 34/54 | 34/54 | 2 / 2 | -0.6% | +2.1% |
| Replayed findings, active only | 34/36 | 34/36 | 2 / 2 | +22.5% | +8.6% |
| Original checks and review, all issues | 37/54 | 33/54 | 1 / 5 | -0.6% | +2.1% |
| Original checks and review, active only | 34/36 | 33/36 | 1 / 2 | +22.5% | +8.6% |
| Replayed findings and review, all issues | 34/54 | 33/54 | 1 / 2 | -0.6% | +2.1% |
| Replayed findings and review, active only | 34/36 | 33/36 | 1 / 2 | +22.5% | +8.6% |

Total cost for the three issues was 651,817 tokens and 909.2 seconds
in the control, versus 656,027 tokens and 890.0 seconds with the rule.
For 36 pairs that actually prefetched and passed on both sides, tokens
were 22.5% lower and time was 8.6% lower. Reweighting the
two active issues and nine models gave middle 95% ranges of -6.5% to +40.9%
for token savings and +0.0% to +16.0% for time savings.

Reviewers assessed 33 distinct nonempty initial patches for these issues.
They flagged 36 submissions that passed the original checks. Two rows apply all defect flags to the original checks. The final two also require the extra checks at this stage. The later combining mark cases appear separately.

The identical 34/36 totals after the early probes conceal two gains and
two regressions. Only 32 active pairs passed both ways. Within those 32,
routing used 23.4% fewer tokens and took 8.9% less time. The later
combining-mark witness described below further reduces that comparable set.

For the 18 pairs where the policy abstained, identical opening prompts
still produced a 22.4% increase in tokens and a 6.8% increase in time on
the arm labeled routed. Both GPT-5.6 Luna attempts with that label exceeded
the action budget. Equivalent inputs can produce different tool paths.
These costs stay in the overall totals. The difference cannot be attributed
to prefetching.

The next table uses only the two active issues under the original checks.
GPT-6 Astra passed all four pairs both ways and used 31.0% fewer tokens in
10.0% less time. GPT-6.2 Astra also passed all four pairs with reductions of
61.1% and 24.5%. These task-specific figures are too narrow for a standing
budget assumption.

| Active only | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| gpt-6.3-astra | 4/4 | 4/4 | 0 / 0 | +36.2% | +12.3% |
| gpt-6.2-astra | 4/4 | 4/4 | 0 / 0 | +61.1% | +24.5% |
| gpt-6.2-sol | 4/4 | 4/4 | 0 / 0 | +29.2% | +1.7% |
| gpt-6.1-terra | 4/4 | 4/4 | 0 / 0 | -3.4% | +6.9% |
| gpt-6.1-sol | 4/4 | 4/4 | 0 / 0 | +38.1% | +7.8% |
| gpt-6-astra | 4/4 | 4/4 | 0 / 0 | +31.0% | +10.0% |
| gpt-6-sol | 4/4 | 4/4 | 0 / 0 | +25.5% | +12.1% |
| gpt-6-luna | 4/4 | 4/4 | 0 / 0 | -10.0% | -0.0% |
| gpt-5.6-luna | 4/4 | 4/4 | 0 / 0 | +19.7% | +1.8% |

Each model has only four active pairs. The repeated issues share code and
checks. Estimates for individual models should be treated as descriptive.

### One supplementary compatibility repair on new tasks

Early blind reviews supplied two kinds of executable checks. On the reverse
ordinal task, protect forward queries containing hyphenated keys, marked
keys or output templates. On the private constant task, do not pick up part
of a longer Unicode identifier. The unchanged parents passed these checks.
The original reverse reference dropped a legal field. A second reverse example with a double dash failed on the parent.
For the template and punctuation examples we added the noun "item" that
the original ordinal parser requires.

This extension followed the initial results. Each failure received one new
session with the same model and arm, starting from the measured edit. Both
arms received the same issue-specific guidance without the hidden test code.
The routed arm ran the frozen policy again on the modified source. The next
table charges the extra compatibility checks and all 40 repair sessions.

| After one new repair | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| All three issues | 36/54 | 35/54 | 0 / 1 | -2.4% | -8.8% |
| Both active issues | 36/36 | 35/36 | 0 / 1 | +18.1% | +5.6% |
| Root scalar proof | 18/18 | 18/18 | 0 / 0 | +2.4% | +5.4% |
| Private constant | 18/18 | 17/18 | 0 / 1 | +22.2% | +5.7% |
| Abstained | 0/18 | 0/18 | 0 / 0 | -12.2% | -18.6% |
| Three issues with review flags | 36/54 | 34/54 | 0 / 2 | -2.4% | -8.8% |
| Active issues with review flags | 36/36 | 34/36 | 0 / 2 | +18.1% | +5.6% |

For all three issues, the control used 1,115,358 tokens in 1,401.6 seconds and
the routed condition used 1,142,361 in 1,524.6 seconds. For the active issues
those costs were 360,918 in 568.0 seconds and 295,514 in 536.1 seconds.
On the 34 active pairs that passed both ways with no defect flag, tokens
were 23.8% lower and time was 7.3% lower. In total 69
distinct patches received blind reviews across the new tasks and repairs.

One GPT-6.3 Astra repair on the ordinal issue received five usage
notifications. The third repeated the second exactly, with no change in
cumulative usage. The client stopped scheduling after that turn. The four
distinct reports reconcile with all cumulative totals. The release keeps
the repeated notification's position and counters. The failed test, all
12,306 tokens and 85.75 seconds are included. No model reran that slot.
Removing both sides of the pair leaves 53 pairs, with tokens
2.6% higher and time 5.1% higher.

### Replaying each counterexample in isolation

The first five checks cover the reverse selector. The last covers the
identifier. A single patch can fail several checks, so rows do not add up.

| Failures out of 18 | Control first | Routed first | Control final | Routed final |
| --- | --- | --- | --- | --- |
| Hyphenated key | 18 | 17 | 5 | 5 |
| Ordinal and key | 18 | 17 | 5 | 5 |
| Marked key between words | 15 | 16 | 1 | 2 |
| Output template | 0 | 1 | 0 | 0 |
| Double dash | 0 | 1 | 13 | 13 |
| Unicode parameter | 2 | 2 | 0 | 1 |

After registration of the repairs, a reviewer noticed that spelling the
same accented letter as é or as e followed by a combining mark can change
the inferred dependencies. All 36 initial identifier submissions, all 36 final versions and the
reference patch failed this check in isolation. On the full suite the control passed
0/18 and routing passed 0/18. The following sensitivity analysis adds the
witness without triggering new repairs. Offline review time is excluded.

| Including combining marks | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| Active initial | 18/36 | 18/36 | 0 / 0 | +22.5% | +8.6% |
| Active after repair | 18/36 | 18/36 | 0 / 0 | +18.1% | +5.6% |
| All three after repair | 18/54 | 18/54 | 0 / 0 | -2.4% | -8.8% |
| All three plus static flags | 18/54 | 18/54 | 0 / 0 | -2.4% | -8.8% |

## Two further defects with the requirements known before dispatch

One task reproduced a separate array pointer that could silently read in the
wrong direction. The other started from code that already handled private
constants and targeted identifiers with combining marks. Their parents were
8f65e11 and 6ec52c1. The project fixes are [6ec52c1](https://github.com/momayer718-a11y/praxis-anything/commit/6ec52c10549a3ad8d32b24a46668ba3afbd38df0) and
[39c5795](https://github.com/momayer718-a11y/praxis-anything/commit/39c5795fd79716a736ecc49d8ccdc172a0aaa8e9).

We specified the examples and preservation requirements before 72 new
sessions, two reversed rounds per model, one attempt per condition. Separate
reviewers wrote extra test suites without seeing the reference. Both bugs
reproduced on the parents. The references passed 29 and 42 checks. The
project pointer fix added a compiled pattern outside the edit guard, so we
also verified an equivalent inline implementation within the guard. Both
issues triggered the unchanged rule. They involve related code, limiting
what the results can tell us about other repositories.

| Two additional issues | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| Both issues | 27/36 | 25/36 | 1 / 3 | +2.4% | +5.0% |
| Pointer direction | 11/18 | 12/18 | 1 / 0 | +34.8% | +26.7% |
| Combining marks | 16/18 | 13/18 | 0 / 3 | -13.2% | -10.6% |
| Both plus review flags | 25/36 | 21/36 | 1 / 5 | +2.4% | +5.0% |
| With three later probes | 19/36 | 16/36 | 2 / 5 | +2.4% | +5.0% |
| Later probes and flags | 19/36 | 16/36 | 2 / 5 | +2.4% | +5.0% |
| First round | 14/18 | 13/18 | 1 / 2 | +20.8% | +9.9% |
| Reversed round | 13/18 | 12/18 | 0 / 1 | -14.0% | +0.6% |

The control used 654,158 tokens in 865.6 seconds, compared with 638,200
in 821.9 seconds for routing. Blind reviews covered 64 distinct nonempty
patches. The first blind reviews led to three separate probes, each run on
all 18 submissions per arm for the pointer issue. A single patch can miss
more than one probe. The first is a reverse request with punctuation. The
other two explicitly name the requested field or array. The parent failed
only the first. The original project fix and the registered reference
corrected it but declined both supported forward requests. The probes are
separate from the original score. Offline replay time is excluded.

| Phrase | Control misses | Routed misses | Control passes lost | Routed passes lost |
| --- | --- | --- | --- | --- |
| end- please | 5 | 5 | 1 | 0 |
| end-of-year field | 2 | 2 | 1 | 2 |
| end-of-list-markers array | 9 | 9 | 8 | 9 |

This model comparison includes both the review probes and defect flags.
Each model has only four pairs.

| Model with review flags | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| gpt-6.3-astra | 2/4 | 2/4 | 0 / 0 | +28.1% | +12.4% |
| gpt-6.2-astra | 3/4 | 3/4 | 1 / 1 | +19.8% | -2.6% |
| gpt-6.2-sol | 3/4 | 4/4 | 1 / 0 | +34.0% | +7.9% |
| gpt-6.1-terra | 2/4 | 2/4 | 0 / 0 | +7.2% | -3.8% |
| gpt-6.1-sol | 3/4 | 2/4 | 0 / 1 | +3.9% | +17.5% |
| gpt-6-astra | 2/4 | 2/4 | 0 / 0 | -8.9% | +2.1% |
| gpt-6-sol | 1/4 | 0/4 | 0 / 1 | -8.9% | +12.6% |
| gpt-6-luna | 1/4 | 0/4 | 0 / 1 | +20.5% | -0.0% |
| gpt-5.6-luna | 2/4 | 1/4 | 0 / 1 | -24.7% | -3.9% |

The two tasks have different costs. On the identifier task, routing
lost three previously successful assignments and spent 13.2% more tokens
and 10.6% more time. A GPT-5.6 Luna submission used 103,811 tokens and
91.65 seconds before failing the public tests and exceeding the action
limit. Dropping each model in turn, token savings across both issues range
from −2.3% to +8.0%. No exclusion removes the completion gap after review.

On the pointer task the strict count is three passes per condition, with just
one common success. Across both issues, charging every attempt to accepted
work gives 15.9% more tokens and 12.8% more time per qualifying result. These
differences matter more for deployment than the gross 2.4% token saving.

The [follow-up project fix](https://github.com/momayer718-a11y/praxis-anything/commit/cfa430d947d048715eb69bda7f3fded90aac323d)
accepts a single forward request with an explicit array or field name
and checks that the eligible array has that exact name. It rejects comparisons,
extra directions and mismatches. It passed the 29 original checks plus all
three review probes. The study retains every measured patch as submitted.

## Would a clean restart pay off on the five later issues?

The two orders add up to 90 pairs. Including failures, tokens per qualifying
outcome were 7.8% higher and time per qualifying outcome was
5.0% higher. Among the 32 jointly qualifying pairs,
tokens were 17.9% lower and time was
7.4% lower. Only 18
of these pairs improved on both measures.

| Later issues | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| Independent first attempts | 37/90 | 34/90 | 2 / 5 | +0.9% | +3.5% |
| Original tests, 11 restarts | 37/90 | 37/90 | 2 / 2 | -23.7% | -17.6% |
| Later tests, 38 restarts | 37/90 | 39/90 | 2 / 0 | -46.3% | -42.4% |

The final two rows are replays. On 18 abstentions the rule uses the control
receipt and adds preparation time. On a failed automated check, active
routing restarts from clean code, reuses the matched control and charges
both attempts. Each row is scored using the later probes and static flags.
The final trigger assumes knowledge of tests developed later and omits
the time to design and perform that offline review. It illustrates the
cost of a fallback. It cannot guarantee future outcomes.

## Charging every development session

The first row counts each session once, using the last assessed version for
each assignment. The repair schedules and tool rules vary across studies.
This row describes the observed workload. The second and third rows overlap
and use first-attempt costs only on the later issues with a frozen policy.
The last nine rows split the first row by model. All rows require applicable
review tests and count every specific review flag as a failure, including
disputed judgments.

| Final quality screen | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| All work through last attempt | 161/288 | 155/288 | 7 / 13 | +6.8% | +5.4% |
| Five later issues, first attempts | 37/90 | 34/90 | 2 / 5 | +0.9% | +3.5% |
| Four active later issues, first attempts | 37/72 | 34/72 | 2 / 5 | +9.0% | +6.4% |
| gpt-6.3-astra | 20/32 | 20/32 | 1 / 1 | +1.7% | +1.0% |
| gpt-6.2-astra | 21/32 | 20/32 | 1 / 2 | +14.2% | +10.1% |
| gpt-6.2-sol | 20/32 | 21/32 | 2 / 1 | +6.0% | +3.0% |
| gpt-6.1-terra | 18/32 | 16/32 | 0 / 2 | +11.5% | +3.2% |
| gpt-6.1-sol | 18/32 | 17/32 | 0 / 1 | +13.4% | +9.2% |
| gpt-6-astra | 16/32 | 16/32 | 0 / 0 | +8.4% | +8.8% |
| gpt-6-sol | 15/32 | 14/32 | 0 / 1 | +11.5% | +4.2% |
| gpt-6-luna | 16/32 | 14/32 | 1 / 3 | +7.8% | +3.0% |
| gpt-5.6-luna | 17/32 | 17/32 | 2 / 2 | -3.6% | +5.5% |

Across all work, the control used 7,991,588 tokens and 11,369.3 seconds.
Routing used 7,446,809 tokens and 10,759.3 seconds. Dividing all costs by
each arm's own passes, tokens per pass were 3.2% lower and
time per pass was 1.7% lower. On the 148 pairs where
both submissions qualified, 81 reduced both costs. Across
those qualifying pairs, tokens were 15.3% lower and cumulative
time was 7.8% lower.

Dropping each model and all its assignments in turn gave savings of
+6.1% to +9.2% in tokens and +4.9% to +5.8% in time across the full workload.
The pass-rate difference ranged from -2.7 to -1.6 percentage points.
Restricting the same check to first attempts on the four later issues with
active routing gave +7.1% to +12.8% for tokens and
+5.2% to +8.1% for time.

### How much did the two rounds differ?

Round two reversed the order of the two conditions within each task and
model. The first four rows charge all repairs. The last four use first
attempts on the later issues. Both pairs of subsets overlap their
corresponding totals. A lower total cost in the two rounds combined can
coexist with a higher cost in one round. This comparison cannot isolate
the effects of order, caching, service latency or model variation.

| Strict outcomes by round | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| All 16 issues, round 1 | 82/144 | 79/144 | 4 / 7 | +5.9% | +4.6% |
| All 16 issues, round 2 | 79/144 | 76/144 | 3 / 6 | +7.7% | +6.2% |
| GPT-6 Astra, 16 issues, round 1 | 8/16 | 8/16 | 0 / 0 | -4.4% | +1.6% |
| GPT-6 Astra, 16 issues, round 2 | 8/16 | 8/16 | 0 / 0 | +19.7% | +16.1% |
| Five later issues, first attempts, round 1 | 19/45 | 18/45 | 2 / 3 | +7.8% | +4.4% |
| Five later issues, first attempts, round 2 | 18/45 | 16/45 | 0 / 2 | -5.8% | +2.7% |
| Four prefetched issues, first attempts, round 1 | 19/36 | 18/36 | 2 / 3 | +19.9% | +7.9% |
| Four prefetched issues, first attempts, round 2 | 18/36 | 16/36 | 0 / 2 | -1.5% | +5.0% |

### Accounting for a turn that stopped

A GPT-6 Luna review-note session on conflicting array names failed after
four tool calls, without a final response. Its edit passed the public tests
and failed both unseen suites. The fifth usage event repeated the fourth
exactly, with no cumulative increase. This failure retains 14.44 seconds
and the last reported 12,546 tokens. Further unreported usage is unknown.
No replacement session was run.

Each row starts with all work under the strict screen and removes both sides
of the indicated pairs, including all previous attempts. The subsets overlap.
The other duplicate affected the GPT-6.3 Astra turn. The other error occurred
on a turn that eventually completed in the first study.

| Receipt sensitivity | Control | Routed | Gains / losses | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| All measured work | 161/288 | 155/288 | 7 / 13 | +6.8% | +5.4% |
| Omit failed turn's pair | 161/287 | 155/287 | 7 / 13 | +5.5% | +5.2% |
| Omit both pairs with repeated usage reports | 161/286 | 155/286 | 7 / 13 | +5.5% | +5.7% |
| Omit both pairs with error notifications | 160/286 | 154/286 | 7 / 13 | +5.3% | +5.2% |

## How often did both costs fall on the same task?

This subset requires both submissions to pass the executable checks and
neither to have a specific defect flag in blind review. For the new tasks
it also requires passing all applicable review probes, including the later Unicode check. A strict decrease
on both axes counts as a joint improvement. The final two columns compare
the sums within this subset. This excludes failures, so use the all-attempt
totals above for capacity planning.

| Stage | Both clean | Fewer tokens | Faster | Both lower | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- | --- |
| First pass with counterexamples | 117 | 72 | 88 | 62 | +15.1% | +10.6% |
| One repair allowed | 133 | 85 | 100 | 72 | +17.2% | +10.7% |
| Review note stage | 116 | 74 | 85 | 63 | +14.9% | +7.8% |
| Three new issues | 18 | 9 | 11 | 8 | +2.4% | +5.4% |
| Two active issues | 18 | 9 | 11 | 8 | +2.4% | +5.4% |
| One abstention issue | 0 | 0 | 0 | 0 | — | — |
| New issues with repair | 18 | 9 | 11 | 8 | +2.4% | +5.4% |
| Active issues with repair | 18 | 9 | 11 | 8 | +2.4% | +5.4% |
| Two later issues | 14 | 13 | 10 | 10 | +24.1% | +9.0% |

Elapsed seconds include failed attempts. P90 is the nearest-rank 90th
percentile of each condition's total completion times for the same work.

| All pairs | Pairs | Control P50 | Routed P50 | Control P90 | Routed P90 |
| --- | --- | --- | --- | --- | --- |
| One repair | 198 | 22.5 | 20.1 | 70.0 | 61.8 |
| Review note | 198 | 30.9 | 29.4 | 101.7 | 90.4 |
| New tasks | 54 | 15.4 | 14.5 | 20.4 | 19.9 |
| New with repair | 54 | 16.3 | 15.3 | 48.7 | 49.5 |
| Two later issues | 36 | 18.6 | 16.6 | 37.2 | 55.3 |

Across all 881 coding sessions, 12 exceeded the action limit, including 2 whose final code passed the automated checks for that session. For example, a GPT-6.2 Sol control repair passed its tests but attempted a fifteenth action. We retained all 152,735 tokens and 84.0 seconds and marked that attempt as a workflow failure.

## What changed in the repository

In the initial study, seven bugs were reproduced on [the pre-study snapshot](https://github.com/momayer718-a11y/praxis-anything/commit/bd8ad63b338ccf1bdb7c854f5ff7f22d5dd235fe).
Four others came from historical parents with direct fixes. The study
checked a failing original and a passing reference for each issue.

Each issue has 18 pairs. The three counts show qualifying control, routed and
joint outcomes under the final strict review. Savings include failures and
all attempted repairs. Both arms qualified on every pair for 6 of
16 issues. Routing saved both tokens and time on 3 of these.
These groups are known only after evaluation. On the five later issues,
dropping each issue in turn from the first-attempt analysis gave token
savings of -5.7% to +9.0% and time savings of -2.4% to +9.1%.

| Issue and specification | Source | Origin | Control / routed / both | Tokens saved | Time saved |
| --- | --- | --- | --- | --- | --- |
| [Inline arrays and out-of-range ordinal reads](../tests/dev_lab/plan/focus/task.json) | route_focus.py | Snapshot | 18 / 18 / 18 | -1.3% | +9.3% |
| [Escaped type names in JSON reply templates](../tests/dev_lab/plan/layout/task.json) | route_copy.py | Snapshot | 18 / 18 / 18 | +5.2% | +7.8% |
| [Mixed-language array scope and conflicting labels](../tests/dev_lab/plan/scope/task.json) | route_endpoints.py | Snapshot | 0 / 0 / 0 | +25.4% | +11.9% |
| [A byte-order mark before a heading or fence](../tests/dev_lab/plan/bom/task.json) | document_markdown.rs | Snapshot | 18 / 18 / 18 | -8.8% | +6.4% |
| [Rust declaration modifiers and whitespace](../tests/dev_lab/plan/outline/task.json) | outline.rs | Snapshot | 13 / 14 / 12 | +11.8% | +9.7% |
| [UTF-8 and numeric validation of tool requests](../tests/dev_lab/plan/parser/task.json) | bench.py | Historical | 18 / 18 / 18 | -15.3% | -17.8% |
| [Ordered neighbor balance within each question](../tests/dev_lab/plan/balance/task.json) | controlled.py | Historical | 5 / 4 / 2 | -2.7% | -1.8% |
| [Cache and timing validation across two modules](../tests/dev_lab/plan/meter/task.json) | summary.py, replicates.py | Historical | 5 / 3 / 3 | +10.5% | +13.0% |
| [A false Markdown fence close truncates a section](../tests/dev_lab/transfer/alpha/task.json) | route_source.py | Snapshot | 0 / 0 / 0 | -25.8% | -0.6% |
| [Late prefetch exceeds a shared read budget](../tests/dev_lab/transfer/beta/task.json) | position_host.py, window_host.py | Historical | 11 / 10 / 9 | +1.0% | +12.7% |
| [Anonymous constants consume Rust symbol budget](../tests/dev_lab/transfer/gamma/task.json) | outline.rs | Snapshot | 18 / 18 / 18 | +33.8% | +16.8% |
| [Evidence for root JSON scalars](../tests/dev_lab/prospective/claim/task.json) | route_claims.py | New issue 2b22758 | 18 / 18 / 18 | +2.4% | +5.4% |
| [Private constant dependency](../tests/dev_lab/prospective/private_constant/task.json) | route_symbols.py | New issue 2b22758 | 0 / 0 / 0 | +22.2% | +5.7% |
| [Reverse requests in two selectors](../tests/dev_lab/prospective/reverse/task.json) | route_receipt.py, route_candidates.py | New issue 2b22758 | 0 / 0 / 0 | -12.2% | -18.6% |
| [Direction in array pointer lookups](../tests/dev_lab/boundary/pointer/task.json) | route_focus.py | Follow-up 8f65e11 | 3 / 3 / 1 | +34.8% | +26.7% |
| [Boundaries inside Unicode identifiers](../tests/dev_lab/boundary/identifier/task.json) | route_symbols.py | Follow-up 6ec52c1 | 16 / 13 / 13 | -13.2% | -10.6% |

We ran two further [Markdown regression tests](https://github.com/momayer718-a11y/praxis-anything/commit/ddfed9d37de4b75c3fe6a19e5a18c217de4756c7)
on a blind review batch of seven distinct patches. Three stripped a U+001C
data character after a fence and three stopped recognizing a nonbreaking space
after a heading marker. One patch had both failures. The current branch and
reference fix passed both checks. The five affected revisions had already
failed executable acceptance. This spot check does not change the scores.

The project commits include [source fixes](https://github.com/momayer718-a11y/praxis-anything/commit/b21d21c15fc3d783f405d1100ab80829d5b45ca9),
[per-order question checks](https://github.com/momayer718-a11y/praxis-anything/commit/954df497c5feb396dbf72b8134ee95ea19f62aa2),
[a mixed-language reply fix](https://github.com/momayer718-a11y/praxis-anything/commit/a1b585dce24015037181d6d0ff4daca6ad63e073),
[legacy total compatibility](https://github.com/momayer718-a11y/praxis-anything/commit/8cb963f996cc6b21be97c58dbc81f9f2859f7353)
and [physical line and prefetch tests](https://github.com/momayer718-a11y/praxis-anything/commit/2b227588aee45b913fd52a53a8610ac9f5e2e2cc).
Separate patches address the [three new defects](https://github.com/momayer718-a11y/praxis-anything/commit/e9a55ccbf3b1900497147e499b51d2b8fb6c12f8),
[clock and missing field checks](https://github.com/momayer718-a11y/praxis-anything/commit/98d6d1ff42a367942b147dbe3274fd76de68d516),
[quoted array names](https://github.com/momayer718-a11y/praxis-anything/commit/c92e269dffd92fed7aa714af70c8b48ab8339f69),
[inline code and array lists](https://github.com/momayer718-a11y/praxis-anything/commit/1bd43a63f081436a73388b355f19893e6f9b7e4d),
[hyphenated fields](https://github.com/momayer718-a11y/praxis-anything/commit/8f65e11586219bd00635d57d41c1382a19286313)
and [direction checks across array readers](https://github.com/momayer718-a11y/praxis-anything/commit/6ec52c10549a3ad8d32b24a46668ba3afbd38df0).
These changes are separate from the measured submissions. The experiments use
the frozen versions. An accepted test run cannot rule out every regression.

The [reproduction guide](../tests/dev_lab/README.md) includes the first-read
adapter, all four paired schedules, per-session usage, diffs and offline verification.
The sample comes from one repository with restricted tools. A larger repository,
a different effort setting or a full interactive agent can change these results.
The selector is opt-in. Running the normal CLI launches no model sessions.
