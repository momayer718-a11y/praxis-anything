# Typed batch output bindings (preview)

The preview accepts an `inputs` map on a batch job. Each key is an environment variable name beginning with `PRAXIS_INPUT_`; each value names a producing job and a `stdout` or `stderr` stream. Bindings add success dependencies, including forward references. Validation checks references and cycles before any job starts.

## CLI input forms

```sh
praxis-next batch --cwd src 'pwd' 'printf hello'
printf '%s\n' '["pwd", {"cmd":"printf hello","timeout_ms":1000}]' | praxis-next batch --stdin
```

Each positional argument is one shell command. With no positional commands,
`batch` reads a JSON array from stdin (also selectable with `--stdin`). The
array can mix command strings, flat run objects (`cmd` and optional `cwd`,
`timeout_ms`, `max_output_bytes`), and structured jobs. A shorthand job gets ID
`job-N`, where N is its one-based array or argument position. A structured job
may depend on that ID; duplicate IDs reject the entire batch. `--cwd` and
`--timeout-ms` supply defaults, not overrides, and relative paths are resolved
under `--root` (the current directory if omitted).

All forms share the same preflight validation, result array in input order,
and exit codes: 0 if every job succeeded, 1 if any job failed or was skipped,
and 2 for invalid input or usage. Stdin is bounded to 1 MiB; every batch is
limited to 256 jobs.

## Structured jobs and bindings

CLI batch input example:

```json
[
  {
    "id": "consumer",
    "run": {"cmd": "printf '%s' \"$PRAXIS_INPUT_TEXT\""},
    "inputs": {"PRAXIS_INPUT_TEXT": {"job": "producer", "stream": "stdout"}}
  },
  {"id": "producer", "run": {"cmd": "printf 'hello\\n'"}}
]
```

Pass the array to `praxis-next batch` on stdin. In MCP `run_batch.jobs`, use the existing flat job shape (`cmd` rather than `run.cmd`) with the same `inputs` map.

## Data, not command substitution

Values are supplied through the child environment, never interpolated into command source. Quote shell expansions as shown above. Shell metacharacters within a value are not recursively executed, but consumers can still intentionally misuse values with `eval`, unsafe unquoted expansion or other interpreters. This is not a sandbox.

Bindings support `mode: "text"` (the default) and `mode: "file"`. Both require successful, complete, losslessly decoded UTF-8 captures and preserve trailing newlines. Text passes the content directly and rejects NUL. File mode also accepts NUL and passes an absolute path instead of the content, for example:

```json
{"PRAXIS_INPUT_REPORT":{"job":"producer","stream":"stdout","mode":"file"}}
```

Read it with `/bin/cat "$PRAXIS_INPUT_REPORT"` or pass the quoted path to another tool. The file is staged privately for the consumer and normally removed when that job ends. It is not a durable handle; copy it explicitly if it must outlive the job. Cleanup is best effort and not guaranteed after a hard process kill or if the consumer replaces or moves staging files. This is not containment against another process running as the same user.

Invalid dynamic inputs or failed file staging skip the consumer rather than execute with partial data. Normal dependency failure, fail-fast and cancellation rules still apply.

The binding namespace does not clear unrelated inherited environment variables. Only explicitly bound keys are supplied by the dependency mechanism; an unbound environment variable is not proof of a dependency result.

## Limits and remaining scope

Names use uppercase ASCII letters and underscores, at most 128 bytes, with a nonempty suffix. There are at most 64 bindings per job. Preflight conservatively charges each binding its producer's configured per-stream output cap: at most 1 MiB per consumer and 8 MiB across the batch, counting repeated bindings. Actual values remain bounded too. OS argument/environment limits may be smaller and can cause a spawn failure.

This is a new explicit contract, not legacy `$OUT_<id>` source substitution or `$FILE_<id>` compatibility. It does not recover truncated output, stage invalid UTF-8, expose a durable artifact store, or make dynamic runtime failures detectable during preflight.

## Required JSON strings and small MCP replies

For a complete bounded JSON source, add `json_string` to an input binding.
This example supplies one argument object to the MCP tool `run_batch`.

```json
{
  "jobs": [
    {"id": "read", "cmd": "cat report.json"},
    {"id": "use", "cmd": "printf '%s' \"$PRAXIS_INPUT_ID\"", "inputs": {
      "PRAXIS_INPUT_ID": {"job":"read","stream":"stdout","json_string":"/meta/id"}
    }}
  ],
  "max_output_bytes": 262144,
  "omit_stdout": ["read"]
}
```

Structured jobs passed to `praxis-next batch --stdin` accept the same binding
inside `inputs`. Only MCP `run_batch` accepts `omit_stdout`.
The pointer uses RFC 6901 escaping, up to 4096 bytes. An empty pointer selects
the root. Invalid pointers and unknown omission IDs fail before execution.
A missing value, non-string, malformed document or incomplete capture skips
the consumer. Empty strings are valid. Embedded NUL requires file mode.
The parser uses `serde_json::Value` semantics, including the last value for duplicate
object keys and its standard nesting limit. Multiple bindings reuse one parse
per source and stream within a consumer. Existing capture and preflight caps
still apply per binding. For a known large document, project at source with
a checked command such as jq before binding the result. No automatic retry.

On full batch success, named complete, lossless stdout streams retain capture
counts but replace `text` with `"omitted": true`. Counts describe capture before
omission. Stderr is unchanged. Failed or skipped batches keep normal output.
Omission happens after execution and provides neither confidentiality nor
a retrieval handle. Leave it off when the original text is needed.
Rust callers constructing `InputBinding` literals can set `json_string: None`
to bind the entire stream. The default CLI and stdio JSON formats are unchanged.

Run the projection checks from the repository root with a built binary and
`jq` available on `PATH`. To compare against an earlier binary, add its path
before the current binary.

```sh
python3 tests/projection_edges.py target/release/praxis-next
```

See [paired measurements](PAIRED_WORKFLOWS.md).
