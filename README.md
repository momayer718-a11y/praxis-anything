# Praxis Anything

**A CLI-first foundation for agent execution and AI collaboration.**

Current public milestone: **experimental macOS CLI/MCP preview**. This repository will evolve as implementations become ready; it does not yet provide a complete AI-agent runtime, model orchestration, independent AI review, or business approval system. Private planning and business data are not part of this repository.

## Origin and compatibility

This first public snapshot derives from [QwinkleTee/fastsh](https://github.com/QwinkleTee/fastsh), upstream v1.4.2, commit `75c4b8844319815e76ffd07c54b04f034cb6fe1a`, with experimental macOS adaptations and streaming JSONL utilities. It is not an official upstream release. The upstream MIT copyright and license are retained in [LICENSE](LICENSE).

**Praxis Anything is the project name. The executable, Cargo package, environment-variable prefix and CLI version remain `fastsh` / `FASTSH_` / `1.4.2` for compatibility in this snapshot.** Identify this distribution by its repository commit, not the CLI version alone. This is a fresh public history, not a claim that the inherited code was newly authored.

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
FASTSH_NO_METRICS=1 ./target/release/fastsh doctor
FASTSH_NO_METRICS=1 ./target/release/fastsh run 'echo hello; /usr/bin/uname -s' --quiet
python3 scripts/test-macos.py --skip-bench --output /tmp/praxis-macos-results.json
python3 scripts/test-jsonl.py --repeats 3 --output /tmp/praxis-jsonl-results.json
```

## MCP

Use an absolute executable path with arguments `mcp --root /absolute/workspace` and environment `FASTSH_NO_METRICS=1` in a stdio-capable client. This repository does not install or alter any host configuration automatically. MCP interoperability is tested with standalone protocol clients; individual host integrations need their own validation.

## Inherited client registry

The source retains registry entries for Antigravity, Claude Code, Claude Desktop, Cursor, Devin, Windsurf, Codex CLI, ZCode, DSH, Grok, Hermes, OpenCode, Muse, Oh-My-Pi and Pi. Their presence does not establish macOS integration support. See [client setup boundaries](docs/AGENT_SETUP.md).

## Important boundaries

- This is not a complete bash/zsh implementation. Unsupported syntax or flags need an explicit native-shell/external-tool fallback. `FASTSH_NO_BUILTIN=awk,jq` bypasses selected built-ins.
- **`--root` is not an OS sandbox.** It guards built-in filesystem operations and cwd; external programs, sessions and networking retain your user permissions. Do not run untrusted commands expecting containment.
- Process groups bound ordinary cleanup, not deliberately detached descendants. Output may be capped or spilled. Sessions are pipes, not terminal emulation.
- The Unix cache is metadata-validated, not a filesystem snapshot. Disable with `FASTSH_NO_CACHE=1` when appropriate.
- Upstream local metrics code is retained. Set `FASTSH_NO_METRICS=1` to disable collection; do not publish runtime logs or spills.
- No blanket performance or AI-quality claims. This is experimental software, not a signed/notarized production distribution.

## Contributing and security

Keep changes focused, include regression tests, preserve provenance, and never submit secrets, personal paths, task data, generated logs or private planning. Do not post credentials or exploitable security details in public issues. Until a dedicated private reporting channel is established, use GitHub private vulnerability reporting if enabled, rather than publishing sensitive details.
