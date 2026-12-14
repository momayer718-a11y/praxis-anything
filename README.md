# Praxis Agent

A standalone, Mac-first command executor for agents. The current binary is
`praxis-next`, so it can coexist with an installed `praxis`. This project has
its own Cargo manifest, lockfile and Git repository. It builds without a copy
of Praxis Anything. The upstream project is a behavior reference and external
benchmark baseline, not the default implementation or a build input.

## First release

[Praxis Agent v0.1.0](https://github.com/momayer718-a11y/praxis-agent/releases/tag/v0.1.0)
marks the first independent release. This is an early preview for macOS arm64,
not a drop-in upgrade for the legacy CLI. Build from the tagged source with
`cargo build --release --locked`; the executable is `target/release/praxis-next`.
This project is licensed under [Apache-2.0](<LICENSE>).

## Build and test

The first standalone validation uses macOS 14 arm64 and Rust 1.100.1. Other
platforms and the minimum Rust version are not yet verified. Python 3 is used
for black-box tests only. Run the full local release check with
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

This is not an OS sandbox. Run only commands you authorize as your local user;
checking the working directory does not restrict filesystem access, and a
process that deliberately leaves its process group is outside group cleanup.

The [macOS packaging and selection workflow](<docs/MACOS_PACKAGE.md>) builds a
standalone archive and supports explicit local selection and rollback, without
editing client profiles or publishing. See the [migration status](<docs/MIGRATION_STATUS.md>)
for legacy CLI and MCP differences, remaining gaps, and checks before switching clients.
Measurements and model tests apply only to the build they identify.
