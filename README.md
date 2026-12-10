# Praxis Anything

**A CLI-first foundation for agent execution and AI collaboration.**

Current public milestone: **experimental macOS CLI/MCP preview**. This repository will evolve as implementations become ready; it does not yet provide a complete AI-agent runtime, model orchestration, independent AI review, or business approval system. Private planning and business data are not part of this repository.

## Command name

The executable and Cargo package are **`praxis`**, and environment variables use **`PRAXIS_`**. Use `praxis mcp` for stdio MCP and `praxis run` for CLI execution. Earlier preview command names, environment variables and MCP server keys are not retained as aliases: update your client configuration and scripts when upgrading. Existing local settings and logs are not migrated automatically.

Praxis Anything is MIT-licensed; see [license and source attribution](ATTRIBUTION.md).

## Current capabilities

- Native macOS command execution, pipelines and in-process text/search/filesystem utilities.
- Three stdio MCP tools: `run`, `run_batch`, `session`.
- Parallel batches and dependency-ordered jobs.
- Background sessions with stdin and output pipes (not a PTY).
- POSIX paths, Unix process-group timeout cleanup and metadata-validated file cache.
- Streaming `jsonl validate`, `count`, `unique` and `select` utilities with bounded resource settings.

Validated target: Apple Silicon macOS. Intel macOS, Linux and Windows regression builds are not claimed for this distribution. Windows source remains conditionally compiled to preserve the upstream structure; its installer, hooks and configuration dashboard are disabled on Unix.

## Build

Install Xcode Command Line Tools and Rust 1.100.1. Python 3 is needed for acceptance tests.

```sh
cargo test --locked
cargo clippy --locked --all-targets -- -D warnings
cargo build --release --locked
PRAXIS_NO_METRICS=1 ./target/release/praxis doctor
PRAXIS_NO_METRICS=1 ./target/release/praxis run 'echo hello; /usr/bin/uname -s' --quiet
python3 scripts/test-macos.py --skip-bench --output /tmp/praxis-macos-results.json
python3 scripts/test-jsonl.py --repeats 3 --output /tmp/praxis-jsonl-results.json
```

## MCP

Use an absolute executable path with arguments `mcp --root /absolute/workspace` and environment `PRAXIS_NO_METRICS=1` in a stdio-capable client. This repository does not install or alter any host configuration automatically. MCP interoperability is tested with standalone protocol clients; individual host integrations need their own validation.

## MCP client compatibility

Praxis supports standard stdio MCP connections. Protocol-level tests pass; end-to-end setup has not yet been tested separately in every client. **Not yet tested does not mean unsupported.** On macOS, configure the MCP server manually; automatic client configuration is currently unavailable.

The client registry includes Antigravity, Claude Code, Claude Desktop, Cursor, Devin, Windsurf, Codex CLI, ZCode, DSH, Grok, Hermes, OpenCode, Muse, Oh-My-Pi and Pi. This registry stores client identities and configuration conventions, not compatibility test results. See [MCP client setup](docs/AGENT_SETUP.md).

## Important boundaries

- This is not a complete bash/zsh implementation. Unsupported syntax or flags need an explicit native-shell/external-tool fallback. `PRAXIS_NO_BUILTIN=awk,jq` bypasses selected built-ins.
- **`--root` is not an OS sandbox.** It guards built-in filesystem operations and cwd; external programs, sessions and networking retain your user permissions. Do not run untrusted commands expecting containment.
- Process groups bound ordinary cleanup, not deliberately detached descendants. Output may be capped or spilled. Sessions are pipes, not terminal emulation.
- The Unix cache is metadata-validated, not a filesystem snapshot. Disable with `PRAXIS_NO_CACHE=1` when appropriate.
- Local metrics are available. Set `PRAXIS_NO_METRICS=1` to disable collection; do not publish runtime logs or spills.
- No blanket performance or AI-quality claims. This is experimental software, not a signed/notarized production distribution.

## Contributing and security

Keep changes focused, include regression tests, preserve provenance, and never submit secrets, personal paths, task data, generated logs or private planning. Do not post credentials or exploitable security details in public issues. Until a dedicated private reporting channel is established, use GitHub private vulnerability reporting if enabled, rather than publishing sensitive details.
