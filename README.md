# Praxis Anything

**English** · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md)

An independent, Mac-first command executor for AI agents, written in Rust.

Supports direct and bounded execution, dependency-aware batches, managed sessions, stdio MCP, file operations and run receipts. The current source preview focuses on Apple Silicon; it is not a drop-in replacement for the legacy CLI.

Independent of the separate Praxis-fastsh fork. Build and validation instructions are in the English guide.

A standalone, Mac-first command executor for agents, previously published as
Praxis Agent. The [Praxis-fastsh repository](https://github.com/momayer718-a11y/praxis-fastsh)
is a separate fork of Fastsh. This project is not a fork and does not depend
on either repository to build or run. Historical Fastsh-derived previews
are behavior references only.

## Source preview

This is an early preview for macOS arm64, not a drop-in upgrade for the legacy CLI.
Build from source with `cargo build --release --locked`; the executable is
`target/release/praxis-next`, so it can coexist with an installed `praxis`.
This project is licensed under [Apache-2.0](<LICENSE>).

## Build and test

The first standalone validation uses macOS 14 arm64 and Rust 1.100.1. Other
platforms and the minimum Rust version are not yet verified. Use Python 3.11+ and jq
for the local checks. The standalone executable requires neither Python
nor a model. Run the full local release check with
`bash scripts/check-macos.sh`, or run the development checks individually:

```sh
cargo test --locked
cargo clippy --locked --all-targets -- -D warnings
cargo build --locked
python3 -B tests/mcp_stdio.py --binary target/debug/praxis-next
python3 -B tests/mcp_lifecycle_stress.py --binary target/debug/praxis-next
```

## Current scope

Inspect `praxis-next --help` for commands. The standalone implementation
includes bounded one-shot execution, dependency-aware batches, stdio MCP,
managed sessions and readiness, connection-scoped overflow artifacts, and
explicit file operations for common agent workflows.

For ordinary local shell commands, use **`praxis-next exec 'COMMAND'`**. It
replaces itself with the system `/bin/bash --noprofile --norc -c COMMAND`
before starting Tokio. Bash inherits the current directory, environment, and
stdin/stdout/stderr; output goes directly to the caller. This deliberately
honors Bash's normal non-interactive environment behavior (including `BASH_ENV`
where Bash honors it). There is no Praxis cwd check, timeout, output limit,
process-group cleanup, or receipt in this mode. It is not exposed as an MCP tool.
The CLI still has to load and parse arguments before Bash takes over. If shell
startup latency is the only concern, call Bash directly.

```sh
printf 'b\na\nb\n' | praxis-next exec 'sort | uniq'
praxis-next run --json 'printf "hello\n"'
```

For agents and scripts that need those controls, **`praxis-next run`** emits
the exact retained bytes of stdout and stderr after the command finishes.
It is not an unbounded streaming pipe: the default cap is
16 KiB per stream, `--max-output-bytes` selects up to 4 MiB, and a truncation
warning goes to stderr. A cutoff may split a UTF-8 character or binary record.
Use `run --json` for the versioned text receipt, including raw byte counts,
truncation flags and whether the text needed UTF-8 replacement. MCP text and
artifact behavior is unchanged.

- [Batch inputs](<docs/BATCH_INPUTS.md>), [session readiness](<docs/SESSION_READINESS.md>)
  and [output spill](<docs/OUTPUT_SPILL.md>) define agent-facing behavior.
- [Client config](<docs/CLIENT_CONFIG.md>) covers explicit discovery, preview
  and staging without modifying live profiles. [Shell routing hooks](<docs/SHELL_HOOK.md>) are
  opt-in stdin/stdout adapters, not installed automatically.
- [Document operations](<docs/DOCUMENT_MIGRATION.md>) and [file hashing](<docs/FILE_HASH.md>)
  explain explicit operations and what they do not replace.
- [Literal text search](<docs/TEXT_SEARCH.md>) returns matching physical lines from one explicit UTF-8 file with bounded input and output.
- [Run statistics](<docs/RUN_STATS.md>) aggregate caller-selected receipts as JSON or a static HTML overview, without collecting history.

## Choosing what an agent reads

An agent can request a small read-only receipt for a known fact. For a
natural-language request, the host may first try an authorized hint and
let the model plan a query if it does not match. A hint never picks a file
or runs a producer.

~~~sh
praxis-next first-match build.log 'error['
praxis-next route summary.json --query '{"op":"json","fields":["/status"]}'
praxis-next route build.log --hint 'Locate the first line containing `error[`'
~~~

- [First match](docs/FIRST_MATCH.md) returns one line and an absolute byte offset.
- [Evidence routing](docs/ROUTING.md) covers typed projections, JSON and JSONL
  counts, hints, optional host adapters and disclosure limits.
- [Try two first reads](docs/ROUTING.md#compare-two-authorized-first-reads)
  on a generated Markdown outline with no model or client configuration.
- [Batch bindings](docs/BATCH_INPUTS.md) pass selected JSON strings between
  jobs. A successful MCP batch can omit selected stdout text on request.
- [Local model measurements](docs/ROUTING_EVALUATION.md) describe the
  controls, costs, coverage failures and standalone reproduction steps.
- [Controlled comparisons](docs/ROUTING_CONTROLS.md) let the planner request
  the same automatic query and charge every native call to a two-read budget.
- [Stronger planning prompts](docs/ROUTING_GUIDANCE.md) show where the gain
  shrinks and how requiring bare JSON can raise the cost per success.
- [Recovering after a missed lookup](docs/ROUTING_AFTER_MISS.md) covers
  540 further attempts, the extra cost per attempt and the large-file failures.
- [Large JSON controls](docs/ROUTING_CANDIDATES.md) compare giving the
  model a bounded key search with having the host invoke it directly.
  Making the argument rules explicit closed the completion gap on 4B.
- [Repository receipts](docs/ROUTING_REPOSITORY.md) test the same size
  and task policies on existing source files. Per-question measurements
  include failures and a separate check of an optional counting rule.
- [Strict JSON on small models](docs/ROUTING_STRICT.md) tests an object
  grammar, a prompt prefix and copying from verified source fields.
- [GPT-6 Astra trials](docs/ROUTING_ASTRA.md) cover source inspection,
  adjacent-commit reviews and questions that can share a context.
- [GPT development trials](docs/DEVELOPMENT_TRIALS.md) compare first reads
  on 11 Python and Rust bugs across nine models, then test the frozen rule
  on three further defects and two follow-ups with explicit edge cases.
  The [reproduction guide](tests/dev_lab/README.md) covers the selector,
  individual patches, checks and costs through repair.
- [Check the new trial ledger](docs/ROUTING_TRIALS.md) to reproduce
  the paired costs and see individual regressions across 4,961 sessions.
- [Per-order results](docs/standalone-routing.json) include the two local
  models, file digests and task counts. [Check the totals offline](docs/ROUTING_CONTROLS.md#check-the-published-numbers).

Run `python3 -B tests/route_lab/check_results.py --overview` with Python
3.11+ to check the 9,772 attempts in the six earlier reports and
compare the same tasks under different policies. No model or build is
needed. The check verifies the arithmetic only.

In a [36-question receipt test](docs/ROUTING_CONTROLS.md#does-the-task-add-value-over-file-size-alone),
using the task as well as file size raised passes from 20 to 26 on a local
4B model and from 8 to 15 on a 1.5B model. Both processed about 5.5% fewer
tokens after prefix reuse. These results cover individual file questions.

On [24 different repository receipts](docs/ROUTING_REPOSITORY.md),
the corresponding changes were 20 to 21 and 13 to 15 passes, with
about 12.5% fewer tokens and 11% less total time. Requiring bare JSON
changed the 1.5B result from two passes to one.

With a [JSON grammar](docs/ROUTING_STRICT.md), strict 1.5B task passes on
the same 24 questions rose from 1 to 14. A three-token input prefix raised
them to 16, with all 24 replies in the required format. Eight still failed
on content or evidence. On newer receipts that prefix lost some earlier
successes.

For [approved copying](docs/ROUTING_STRICT.md#keep-a-second-read-for-ambiguous-requests)
on 18 additional receipts, a guarded reader changed strict passes from
27/54 to 33/54 on 1.5B and kept 48/54 on 4B across three orders. It lost
no previously passing attempts on either model. Against the general task
reader it saved 20.22% and 18.77% of total tokens respectively.

For GPT-6 Astra, grouping three
[authorized receipt questions](docs/ROUTING_ASTRA.md#sharing-one-context-for-related-questions)
kept 84/84 passes over two orders, used 41.55% fewer tokens and took
61.80% less total time than serial, freshly launched single-question sessions.
The first answer took longer on average. These figures apply to questions
ready together and approved for the same context.

For individual source questions, the [named function selector](docs/ROUTING_ASTRA.md#start-with-the-named-function)
kept 24/24 passes on eight new questions over three orders with 62.55%
fewer total tokens and 35.62% less time than letting the same model choose
its reads. The broader 24-question comparison saved 8.48% of tokens and
20.87% of time. These selectors are optional host-side experiments.

The [last three GPT sets](docs/ROUTING_ASTRA.md#what-the-three-newest-sets-cost-together)
cover 36 questions and 90 paired attempts. Both sides passed 90/90. Against
model-directed source reads and individual size-based receipt reads, the
automatic source and review strategies with task-based receipt reads saved
28.41% of tokens and 14.85% of serial time. Grouping three ready receipts
increased the savings to 32.03% and 33.48%. With complete files and
individual task-based receipt reads as the baseline, the corresponding
grouped savings were 22.02% and 21.82%. These totals add the observed
costs of separate experiments. Check both comparisons offline with
`python3 -B tests/route_lab/trial_workload.py`.

This is not an OS sandbox. Run only commands you authorize as your local user;
checking the working directory does not restrict filesystem access, and a
process that deliberately leaves its process group is outside group cleanup.

The [macOS packaging and selection workflow](<docs/MACOS_PACKAGE.md>) builds a
standalone archive and supports explicit local selection and rollback, without
editing client profiles or publishing. See the [migration status](<docs/MIGRATION_STATUS.md>)
for legacy CLI and MCP differences, remaining gaps, and checks before switching clients.
Measurements and model tests apply only to the build they identify.
