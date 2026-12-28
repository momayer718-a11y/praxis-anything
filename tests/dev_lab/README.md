# Reproduce the GPT development study

This directory is an opt-in research harness for [Praxis Anything](../../README.md).
It separates a first-read suggestion, independent coding sessions, automated
acceptance, and a second look at the reviewed patches. The normal Praxis
commands do not start model sessions. Results and limitations appear in the
[development report](../../docs/DEVELOPMENT_TRIALS.md).

## Try the source selector

Use Python 3.11 or later. Run these commands from the repository root.
Supply only approved file labels and text. The adapter reads one JSON value
from standard input. It returns original source slices and inclusive, one-based
line numbers. No model, filesystem lookup of a submitted label, write or network
request is involved.

~~~sh
python3 -B tests/dev_lab/lab/first_read.py <<'JSON'
{"issue":"Check prices.total for negative items","files":{"prices.py":"def total(items):\n    return sum(items)\n"}}
JSON
~~~

For an issue without a named function, include a `reproducer` string with the
visible test. The adapter tries the named-symbol policy first, followed by
the reproducer policy when needed. The experiments measure the two policies
on separate task sets. `symbol` selects one file, `linked` selects related files,
and `discover` leaves source exploration to the agent. A guess grants no
permission to edit. The host still owns authorization, tests and review.
In the study, seeing a file in the initial excerpt counted as inspection,
just like an explicit read or a matching search. This can reduce the number
of actions before the first edit. The experiment measures both effects.

The default excerpt budget is 6,400 UTF-8 bytes. `budget` may be an integer
from 1 through 65,536. The adapter accepts at most 128 Python or Rust sources
and 2 MB of source text. Restrict inputs to trusted source snapshots. The
heuristics use Python's syntax tree and Rust declaration patterns. Aliases,
macros, generated code and implicit dependencies can require further reads.

## Check numeric results without a model

Run the bundled verifier from a full Git clone with Bash, Python 3.11 or
later, Git and `shasum`. It checks the file manifest, reconstructs prompts and
patches, validates the reviews and compares eight canonical JSON digests with
`results.json`. It prints a unique temporary directory where you can inspect the results.
The default command does not execute candidate patches or contact any model.

~~~sh
bash tests/dev_lab/reproduce.sh
~~~

To examine the calculations individually, set the environment once in your
terminal. No model credentials are needed.
The lightweight tests include negative controls for missing pairs, reuse of a
thread, impossible token counters and a test run on a stale edit.

~~~sh
D=tests/dev_lab
export PYTHONPATH="$D/lab:tests/route_lab"
python3 -B "$D/lab/test_methods.py"
python3 -B "$D/lab/analyze.py" "$D" --by model case round first
python3 -B "$D/lab/analyze.py" "$D/transfer" --by model case
python3 -B "$D/lab/overview.py" "$D" --quick --extended
python3 -B "$D/lab/review.py" "$D"
python3 -B "$D/lab/paired_costs.py" "$D"
python3 -B "$D/lab/fallback.py" "$D"
~~~

In `paired-costs.json` the `ledgers` section includes five descriptive
comparisons. `first` records the original first-attempt costs and acceptance
on all 16 issue specifications.
`executable` includes every attempt and the last available executable
checks for each slot. `actual` uses those same costs and also treats all
specific review flags on the final versions as failures. `frozen` restricts this to the
first attempts on the five later issue specifications. `frozen_active` keeps
only the four that triggered prefetch. These last three require the available
executable review checks and treat every specific defect flag as a failure.
The separate top-level `initial_steps` object records attempted edits,
successful edits and public test use. Its `last_edit_tested` count requires
a passing participant test on the final version.
The single-attempt views reuse the original costs. The later, untimed review
does not add a time charge. The overall ledger includes several different
repair schedules, so it cannot estimate a single deployment policy.
`joint` restricts a comparison to the pairs that passed on both sides.
`model_round` splits the same rows by model and round. A trailing `/2`
means the second round, which reverses each pair’s order.
`charged` retains all failures. Separate counts record how often both costs
strictly decreased within the same pair.

The `fallback` comparison reuses control attempts as clean restarts on
the five later issues. One trigger uses the original executable tests.
The second includes later compatibility checks. Both are scored on the
same strict outcomes, with the same review flags. No reviewer flag triggers
a restart. The later tests benefit from hindsight and their replay time
is excluded. Abstentions use the recorded control with selection time.
These estimates reuse existing attempts and do not initiate model calls.

Every row in `observations.jsonl` represents one isolated, metered turn.
The two rows of each pair share a model, task, revision and round. The
registration fixes order and the hashes of the host, client and cases.
`usage` lists the increments for input, cached input, output, reasoning
output and cache writes in that order. The private export checks the first
four counters and the total against cumulative session counts. The optional
cache-write field defaults to zero when missing and is not reconciled.
Cached input is included in input. Reasoning is included in output.
Neither is added a second time.

Two repairs caused the live client to stop. Each repeated the preceding
usage notification exactly. During offline export only the adjacent
duplicate is collapsed. The original receipts stay intact. The public
`duplicate_updates` entry retains the one-based position, last increment and
cumulative counters. They must equal the preceding event and its running
total. Other discrepancies remain errors. One turn completed and failed
its tests. The second ended with an error and no final assistant message.
Its `failed_turn` record identifies its 12,546 tokens as the last reported
usage. The final code failed both hidden suites. We count the failure and
all observed costs. Any unreported work after the last event is unknown.
Neither slot was replaced or rerun. In `paired-costs.json`, `exceptions`
shows results after excluding the full matched pairs for failed turns,
duplicate updates or interruptions, separately.

Times use monotonic microseconds. `session_us` includes first-read selection,
startup, the entire conversation, participant tests and shutdown. `total_us`
also includes an independent public replay, hidden tests, the second
independent suite, existing regressions and hygiene checks. Schedule gaps,
setup of the common frozen snapshots and unrelated review work are excluded.
The sums compare the cost of processing the same work in series.

`verification` lists triples of test count, success flag and microseconds per
suite. `tests` binds each participant check to a version digest. `patches.json`
deduplicates final changes by their full content digest. Each patch contains
zero-based half-open line ranges on the original source and replacement text.
A patch is evidence, including when it is incorrect. Inspect it before use.

The summary separates accepted repair sessions from distinct repaired
slots. A slot is one issue, model, round and arm. Even if two repairs in the
same slot both pass their respective checks, only the last outcome counts
towards final completion. The first action statistic includes rejected edit
attempts. The evidence checks also compare the number and duration of tests
with eligible actions, and calls plus preparation with session time.

The blind review record covers each distinct nonempty patch once per issue.
`review.py` checks the mapping to both initial and repaired revisions. It also
shows a sensitivity calculation treating every reported defect as a failure.
These labels are qualitative. Only the executable checks determine acceptance.

The paired cost check also rejects repeated thread digests across all stages.
It counts how often the same task finished faster and used fewer tokens.
The stricter subset requires both patches to pass and neither to have a
specific defect flag. It treats a tie on either axis as no joint improvement.
The reported P90 uses the nearest rank on each condition's own distribution.

## Check the additional studies

The named tasks and symptom reports have separate registrations. The latter
use the same tool menu and a first read based on the public reproducer and
the natural-language issue. The named-task calibration uses the first round
only. It refuses buckets with fewer than two issues, an additional failure
at either check, no jointly successful pair on the expanded checks, or a
lack of savings in tokens or elapsed time on all attempts and on joint
successes under those expanded checks. Replaying a fallback
retains the measured control and charges the initial preparation time of the
routed attempt. This conservative estimate can double-count common setup.

~~~sh
python3 -B "$D/lab/gate.py" verify --repo . --base "$D" --data "$D"
python3 -B "$D/lab/transfer.py" verify --repo . --base "$D/transfer"
python3 -B "$D/lab/challenge.py" --repo . --root "$D/transfer" --files "$D/challenges" --data "$D/transfer"
~~~

Add `--policy "$D/first-round-policy.json"` to the first-read command to
use the named-task calibration, with `PYTHONPATH` set as above. With this
switch the adapter abstains on uncalibrated cases and ignores a supplied
reproducer. Without the switch the adapter uses the two experimental
selectors. The small `prices.total` example returns `symbol` by default
and `discover` with the frozen policy.

For the measured policy keep the 6,400-byte budget and the released mapping.
It selects single-file Python excerpts totaling 1,025 to 6,400 UTF-8 bytes.
Use the actual route and returned blocks to identify a prefetch. An unusual
line separator in any file can make the adapter defer even a named match.
The standalone CLI accepts other budgets and validates the mapping's
structure. The study runner also verifies the exact policy hash. To check
the released policy before an independent run, use the repository root.

~~~sh
printf '%s  %s\n' 1c69ad16bc97370ca295b0346a9879c5b750d2c3b4ad44b42173c1e3bdbb2964 tests/dev_lab/first-round-policy.json | shasum -a 256 -c -
~~~

The host checks survivors on the same expanded public and extra suites that
apply during repair, with counts checked against the cases. The repair plan
records these results under `unified`. Each failure gets one fresh thread with its prior
edits applied. The restart retains the model and condition. `feedback` contains
the additional public examples. `challenges` are scored independently on every
relevant first attempt, with their timed cost included once in workflow results.
The required checks, including the challenges, apply to the final patch.
Combine the original agent cost, any extra checks and the restart when
interpreting totals. There is no charge for a restart that did not occur.
Reproduce these calculations and the bindings from original to edited versions
with the following commands. Add `--replay` to run tests on the revised code
after following the sandbox preparation steps below.

~~~sh
python3 -B "$D/lab/recovery.py" verify --repo . --base "$D" --data "$D" --root "$D/plan" --family primary --output "$D/recovery" --feedback "$D/feedback" --challenges "$D/challenges"
python3 -B "$D/lab/recovery.py" verify --repo . --base "$D/transfer" --data "$D/transfer" --root "$D/transfer" --family transfer --output "$D/recovery2" --feedback "$D/feedback" --challenges "$D/challenges"
python3 -B "$D/lab/overview.py" "$D" --out "${TMPDIR:-/tmp}/praxis-costs.json"
~~~

The separate review-note experiment checks surviving patches against any
additional cases in `compatibility`. This includes the historic representation
of row totals as floating point values equal to an integer, required log fields,
large integer times, inconsistent proof flags, repeated question groups,
comma-separated names in Chinese requests, physical lines in
Markdown examples (including bare CR, U+2028, inline spans and backtick labels) and
skipping input selection for a late hint. Every outstanding
failure then gets one fresh session. The last cost comparison charges all
additional checks and sessions. The model and condition stay fixed. The host adds
one short, manually written reminder per issue to the prompt. The same note
applies to both conditions, including both orders. These notes reflect review
of the specific issues. They do not establish an automatic repair system.
Use the following commands for this extra stage.

~~~sh
python3 -B "$D/lab/recovery.py" verify --repo . --base "$D" --data "$D" --root "$D/plan" --family primary --previous "$D/recovery" --output "$D/notes" --feedback "$D/feedback" --challenges "$D/challenges"
python3 -B "$D/lab/recovery.py" verify --repo . --base "$D/transfer" --data "$D/transfer" --root "$D/transfer" --family transfer --previous "$D/recovery2" --output "$D/notes2" --feedback "$D/feedback" --challenges "$D/challenges"
python3 -B "$D/lab/overview.py" "$D" --extended
python3 -B "$D/lab/fallback.py" "$D" --repo .
~~~

With a full checkout, passing `--repo .` to the fallback tool also prices
the frozen first-round rule on second-round checks and both repair budgets.
Two additional fallback estimates use the original sessions again. With the same
cap, both groups can restart once on a clean copy after a failed first attempt,
using the other round's measured control. These replays reuse the same records
across scenarios and arms. The extended estimate allows only the routed group
to restart the entire control workflow after a failed repair. It cannot lose
a measured control success by construction. It can spend up to four sessions.
Both estimates charge the independent checks and all executed attempts.

## Check the prospective trial

A separate trial pins three additional defects to commit
`2b227588aee45b913fd52a53a8610ac9f5e2e2cc`. It applies the actual named-task
policy from the first round. The runner checks the hash of the policy before
using it. Two new issues meet the long Python criterion. On the multi-file
issue the policy abstains. The prompts then agree, but both independent
sessions still run. That comparison measures ordinary session variation.
There are 54 pairs across two reversed orders. Each submission gets a single
attempt. All original checks, including a separate suite written without the reference
patch for each issue, are fixed before dispatch. The static review sensitivity
uses a separate set of blinded judgments.

Two supplementary suites came from early blinded reviews. Four forward
queries check hyphens, boundaries between marked keys and surrounding words,
and output templates. A reverse query tests double-dash punctuation. The
template and punctuation witnesses need the noun "item" for an ordinal in
the original parser. A separate check rejects a false dependency inside a
Unicode parameter name. The parents pass the forward and Unicode cases.
The parent fails the punctuation case. Its reference repair passes that
case and loses a supported forward lookup. All results are retained.

The three-task score still uses only the original tests. A supplementary
experiment then gave every failure under the expanded checks one new
same-model session. It kept the earlier edit and condition. The guidance
in `prospective_repair.py` describes the issue without providing the hidden
tests or the reference edit. The frozen policy sees the current sources.
Every repaired submission and every surviving version on the affected tasks
faces the expanded suite. The additional estimate includes the diagnostic
checks timed for each submission and all the new sessions. Review agent
time and the design of new tests remain outside the measured workflow.

The earlier tool host rejected even literal changes on lines containing
`re.compile(`. The prospective host admits such a change only when replacing
literal regular-expression patterns leaves the rest of the syntax tree
identical. Both conditions use that host. The earlier measurements retain
their original guard. Participant checks run in an offline sandbox. The
regressions use in-process suites. The full checkout also runs the command
line integration tests on the project fixes.

~~~sh
python3 -B "$D/lab/prospective_report.py" "$D/prospective"
python3 -B "$D/lab/prospective.py" verify --repo . --base "$D/prospective" --policy "$D/first-round-policy.json"
python3 -B "$D/lab/spot_checks.py" "$D/prospective" --repo . --policy "$D/first-round-policy.json"
python3 -B "$D/lab/prospective_repair.py" verify "$D/prospective" --repo . --policy "$D/first-round-policy.json"
~~~

The second command reconstructs the frozen sources and prompts from a full
clone. Append `--replay` to the last three commands to repeat all
sets of sandboxed checks as described below. Trial registrations, patches and observations stay separate from the
initial study and its repairs.

## What a later review found

An independent reviewer found that a Unicode combining mark can also
create a false word boundary. This arrived after the new-task repair plan
had been frozen. `later_check.py` tests the two equivalent spellings on
initial and final versions. It reports a further compatibility check,
without triggering more repairs or changing the earlier acceptance scores.
This inspection is part of the separate review, outside timed execution.

Two related project defects then received fully separate issue statements,
explicit public examples, independently written extra suites and two hidden
suites in total per issue. The first targets the array pointer function at
the revision immediately before its fix. The second targets Unicode names
in both reference selectors after support for private constants was already
in the code. Both are follow-ups from the same repository and share code
with earlier tasks. They are deliberately demanding tests of the active
policy. They cannot estimate its effect across unrelated repositories.

The new plan comprises 36 pairs across two rounds. It retains the same model
list, host, frozen policy, task limits and scoring, without retries. The
registered pointer reference uses an inline regular-expression search. The
historical implementation shares a compiled pattern with other selectors.
Adding a new compilation call was outside the edit guard. Registration and
replay exercise both implementations. The identifier reference comes from
the original direct child commit. Existing CLI tests requiring subprocesses
are run on the project checkout separately from the in-process sandbox.

~~~sh
python3 -B "$D/lab/later_check.py" "$D/prospective" --repo . --policy "$D/first-round-policy.json"
python3 -B "$D/lab/boundary.py" verify --repo . --base "$D/boundary" --policy "$D/first-round-policy.json"
python3 -B "$D/lab/direction_check.py" "$D/boundary" --repo . --policy "$D/first-round-policy.json"
python3 -B "$D/lab/boundary_report.py" "$D/boundary"
~~~

After the first round of this two-issue study, reviewers identified three
more pointer examples. `direction_check.py` records each example separately
for both rounds, including submissions that already failed. It checks the
unchanged parent, the registered reference, the matching historical
project commit and the later fix for explicitly named arrays. The original checks, costs and blind verdicts stay intact.
The strict ledger also requires these untimed review probes.

## Reconstruct the inputs and patches

Use a full clone that includes the historical parents. The checker reads
only pinned commits through Git. Retrieval of missing objects is disabled.
The incremental counters, prompt hashes, thread digests, file ranges and
public results can be checked offline. Private chat messages, account
identifiers, workstation paths and tool transcripts are excluded. The
public aggregates cannot authenticate the provider independently.

~~~sh
python3 -B "$D/lab/evidence.py" --base "$D" --repo .
python3 -B "$D/lab/challenge.py" --repo . --root "$D/plan" --files "$D/challenges" --data "$D"
~~~

## Rerun acceptance on the original patches

The following optional steps run untrusted candidate source. Review the
patches first. They require macOS, `/usr/bin/sandbox-exec`, Python, Apple's
linker, a matching Rust compiler and a populated offline Cargo cache.
After reviewing the scripts and diffs, use `bash tests/dev_lab/reproduce.sh --replay`
to rerun the published patch checks and review probes. This includes checking
the pointer follow-up at `cfa430d` on its 29 original tests and three more
review cases. Run `bash scripts/check-macos.sh` for project regression
tests at the current checkout. The steps below allow separate replays.
The sandbox was exercised with Homebrew Python 3.14 on Apple silicon.
Interpreters installed in a home directory or in a separate third-party
framework can be outside its allowed paths.

Run the individual scripts below only from a reviewed package with a valid
manifest. Check the manifest before using the stored plans. Some individual
entry points can run patches even without a replay flag. For instance,
registering repairs and exporting additional counterexample results run
tests. The original Python research drivers may accept abbreviated options.
Use full flag names. The one-command wrapper accepts only the full replay
flag and never starts a live model.

The submitted patches do not run through Cargo. Cargo builds trusted,
pinned dependencies once. The harness compiles the complete Rust modules
separately and uses the Python standard library for the other checks. It
runs each suite from a fresh temporary tree, denies network access and
allows scratch writes only inside a temporary directory. These controls
have been tested on the study host. Use an isolated machine when necessary.

~~~sh
private_dir="$(mktemp -d)"
export PATH="$(rustc --print sysroot)/bin:$PATH"
export PRAXIS_DEV_LIBS="$private_dir/deps"
python3 -B "$D/lab/dependencies.py" --repo . --output "$PRAXIS_DEV_LIBS"
python3 -B "$D/lab/evidence.py" --base "$D" --repo . --replay
python3 -B "$D/lab/challenge.py" --repo . --root "$D/plan" --files "$D/challenges" --data "$D" --replay
~~~

`plan` contains issue text, a public failure, two hidden suites, regression
paths and a reference or a direct child commit. Only the issue, public
failure, a list of authorized source labels and the condition's optional
first read enter the prompt. The process exposes only literal search, source
read, atomic exact replacement and a public test action. No participant can
ask for a shell, a different checkout, a reference patch or hidden test data.

## Optional live replication

The live client uses the existing local Codex login and consumes model
allowance. Model availability, service latency, cache hits and generated
patches can change. Confirm access and cost before invoking `run --live`.
Never store participant logs or login material in this repository. Use a
new private directory for each replication. `register` reruns the failing
originals and passing reference checks before creating its private plan.
Point `CODEX_BIN` at a compatible Codex executable.

~~~sh
(
set -e
D=tests/dev_lab
export PYTHONPATH="$D/lab:tests/route_lab"
: "${private_dir:?Prepare the private directory and Rust dependencies above}"
: "${PRAXIS_DEV_LIBS:?Prepare the offline dependencies above}"
: "${CODEX_BIN:?Set the Codex executable}"
test -d "$private_dir"
test -d "$PRAXIS_DEV_LIBS"
mkdir -m 700 "$private_dir/run"
cp -R "$D/plan" "$private_dir/run/"
python3 -B "$D/lab/study.py" --repo . --base "$private_dir/run" register
)
~~~

With explicit authorization the next block runs just the first pair and
exports a contiguous prefix. The start and stop indices are inclusive.
Drop `--partial` when exporting a complete run.

~~~sh
(
set -e
D=tests/dev_lab
export PYTHONPATH="$D/lab:tests/route_lab"
: "${private_dir:?Set up a private directory first}"
test -s "$private_dir/run/registration.json"
python3 -B "$D/lab/study.py" --repo . --base "$private_dir/run" run --live --start 1 --stop 1
python3 -B "$D/lab/evidence.py" --repo . --base "$private_dir/run" --export "$private_dir/export" --partial
)
~~~

Operational errors halt dispatch for inspection. The scheduler does not
automatically repeat a trial, substitute a model, sign in or make purchases.
Some transport or provider activity may be opaque to the scheduler.
