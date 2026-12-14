# Output overflow and artifact lifetime (preview)

The Unix preview supports explicit opt-in overflow capture for one-shot MCP runs and library callers. The standalone `run` CLI, MCP/CLI batch, and sessions do not opt in. The legacy entry point is unchanged.

## Capture and publication

[`process::run_with_spill`](<../src/process.rs>) accepts a raw byte cap of 1 byte to 16 MiB **per stream**, in addition to the existing inline text cap. Invalid limits are rejected before spawning. Non-spilling runs do not allocate a raw overflow buffer. The preview currently stages the raw capture in memory rather than streaming it to disk during execution. It abandons the raw buffer for a stream once its cap is exceeded, but continues draining the pipe and accounting for inline output normally.

A raw candidate is usable only when the inline stream was truncated, the stream reached EOF, every observed byte fits and the process finished with an exit or signal without a capture error. A nonzero exit does not on its own invalidate diagnostics. A timeout or cancellation never produces a complete candidate for truncated output. Raw bytes include invalid UTF-8 and NUL exactly; inline lossiness does not affect a complete raw candidate.

[`spill::run`](<../src/spill.rs>) publishes usable candidates to a caller-owned [artifact store](<../src/artifact.rs>). It returns the existing inline run result and a separate receipt per stream:

| State | Meaning |
|---|---|
| `not_needed` | Inline output was not truncated. See the main result for process errors or UTF-8 lossiness. |
| `capture_unavailable` | Inline output was truncated, but no complete raw stream is available. No partial artifact is published. |
| `storage_unavailable` | Capture was complete, but publication failed its quota/IO check or the request was cancelled before publication. |
| `stored` | An artifact ID, exact byte length and lowercase SHA-256 describe the complete raw stream. |

Storage outcomes do not rewrite the process exit status. Stdout publishes before stderr and each publication is independent; one can succeed if the other fails. Reading an artifact checks its stored digest against the returned bytes. Blocking filesystem IO in publication is outside the command timeout and cannot be rolled back once started.

## Local scope

[`EphemeralStore`](<../src/artifact.rs>) creates a fresh private directory under a caller-selected temporary parent. It offers borrowed store access and, on drop, attempts to remove only owned entries with matching identity and size, then removes the directory only if it is empty and its identity still matches. Unknown files and observed replacements are left alone. It does not recursively delete, guarantee cleanup under concurrent mutation, or change the behavior of the explicitly retained `Store`.

## MCP stdio contract

1. Call `run` with `max_spill_bytes` (1–262,144 per stream). For example:
   ```json
   {"cmd":"printf 'abcdef'","max_output_bytes":2,"max_spill_bytes":32}
   ```
   The opt-in response contains `run` (the existing result), `stdout_spill` and `stderr_spill` (receipts above). Omit `max_spill_bytes` to keep the existing result shape and skip raw capture. Set the spill bound above the inline cap if overflow is expected to fit.
2. Call `artifact_read` with `id` from a `stored` receipt. Optional `max_bytes` defaults to 262,144 and lets the caller set a tighter raw byte budget. The response has `id`, `bytes`, `sha256` and standard padded `base64`. There is no partial read; a budget below the size produces a tool error. Base64 output is at most 349,528 characters per retrieval, excluding the response envelope.
3. Call `artifact_release` with `id` to free its quota and invalidate the handle. It returns `{"released":true}` on success. An unknown, foreign or released handle produces a tool error.

The handle has a randomly generated connection namespace and an in-store ID. It is neither a path nor an authorization secret. The server lazily allocates one ephemeral store per stdio connection, with quotas of 8 MiB and 128 entries. Retrieval and release share bounded blocking admission with existing one-shot and batch execution. On normal EOF or signal, the server stops admission, cancels and joins workers, then drops the store. Filesystem stalls, hard process kills, or path replacement may prevent cleanup. The workspace root and temporary directory are not security sandboxes.

No chunked reads, restart recovery, retention beyond the connection, legacy `$FILE_<id>` templates or command-level materialization are provided.
