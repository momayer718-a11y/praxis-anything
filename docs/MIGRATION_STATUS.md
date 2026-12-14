# Migrating from the historical Fastsh-derived preview

This guide compares the independent Praxis Anything with the older Fastsh-derived
preview that previously used the same name. The clean Praxis-fastsh fork tracks
Fastsh upstream and does not contain the preview's customizations.

`praxis-next` is a separate executable and package, not an in-place upgrade.
Start from the standalone checkout and use the [macOS package and selector](<MACOS_PACKAGE.md>)
to verify and stage a candidate. Keep the existing executable and client configuration
until the workflows you use have passed on the candidate. The selector switches a
private executable symlink; it does not switch an already-running MCP server or
edit a client configuration.

## CLI entry points

| Legacy entry point | Standalone path | What needs attention |
| --- | --- | --- |
| `run` | `run [--json] COMMAND` | Uses native Bash rather than the legacy embedded command catalog. Plain output is byte-exact only within each retained stream limit. JSON output is a new v2 receipt, not the legacy rendering; no implicit text encoding conversion or automatic compaction. |
| `batch` | `batch COMMAND...` or `batch --stdin` | Pin concurrency if it matters. Review [dependency and input semantics](<BATCH_INPUTS.md>) before migrating DAGs; this is not legacy output substitution. |
| `doctor` | `doctor` | Read-only platform and executable availability, not the legacy latency profiler or a check that client hooks are active. |
| `install`, `uninstall` | `client-config`, `client-config-discover`, `client-config-check`, `client-config-stage [--remove]` | [Explicit candidate workflow](<CLIENT_CONFIG.md>); no global discovery, automatic rules install, hook activation or editing live profiles. Discovery currently checks only explicitly selected Claude Code and Codex locations. |
| `hook` | `hook HOST [--route-shell]` | [Fixture-verified adapters](<SHELL_HOOK.md>) defer by default. Opt-in denial does not execute or dispatch the original command; verify host handling before use. |
| `mcp` | `mcp [--root ROOT]` | Use an absolute executable path and renegotiate schemas. The cwd constraint is not a filesystem sandbox. See tool changes below. |
| `stats` | `stats FILE [--window 24h\|7d --as-of-unix-ms END]` | [Explicit v2 run receipts](<RUN_STATS.md>), not the legacy metrics store or token-savings estimates. A window requires caller-stamped receipts; omit both flags for all rows. |
| `ui` | `stats FILE --html` | Static overview with no server, browser launch, usage collection, or automatic refresh. Not a replacement for inspecting a running history feed. |

For local commands that need native stdio or streaming, use `praxis-next exec
'COMMAND'`. It replaces Praxis with system Bash, without supervision. This is
an explicit alternative, not a change to `run`, `batch`, or MCP. Do not switch a
script to `exec` if it relies on cwd validation, capture, budgets, or receipts.

## MCP tool contracts

- `run` and `run_batch` provide structured results with bounded capture. Review
  the schema returned by `tools/list`; legacy output folding, automatic digesting,
  and path-based spill retrieval are not compatible.
- `session` supports managed processes and [literal output readiness](<SESSION_READINESS.md>),
  not legacy regex or TCP-port readiness checks. Clients must use the new action
  schemas rather than pass a legacy `wait_for` string.
- `artifact_read` and `artifact_release` operate on [connection-scoped spill handles](<OUTPUT_SPILL.md>).
  Treat handles as opaque; they are not filesystem paths and do not survive closing the server.
- Bound the tool surface granted to an agent outside Praxis. `mcp --root` validates
  cwd selection; it does not prevent Bash or a child process from accessing other
  files or making network requests.

## Do not assume these workflows migrated

- Built-in legacy `fetch` and `websearch` have no standalone equivalents. Calling an
  external shell command does not implement the legacy result, filtering, or digest contract.
- The [document index and reversible compactor](<DOCUMENT_MIGRATION.md>), [literal search](<TEXT_SEARCH.md>),
  and explicit JSONL, outline, hashing and slicing commands do not replace the legacy
  native shell builtins, semantic digest or automatic output formatter.
- Hook fixtures and isolated DeepSeek Flash integration do not prove live setup on
  every legacy host. Live registration and profile migration need separate approval
  and verification.
- The current package is local, ad-hoc signed, and verified on Apple silicon. It is
  not a notarized release and does not ship complete third-party notices. No hosted
  CI or non-arm64 compatibility is claimed.

Before switching a client, check its rendered config, use a separate test session,
verify one representative success and failure end to end, and record the exact
binary digest alongside the results. Retain the old client config so that reverting
the executable and reverting registration are both possible. Do not treat performance
numbers as replacements for behavioral checks: compare timings only for workloads
whose output and exit status match.
