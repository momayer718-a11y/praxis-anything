# Explicit run receipt statistics

`praxis-next stats FILE` is the standalone alternative for inspecting run
activity. Unlike the old rolling history and dashboard, the executor does not
collect a command log or select a default history location. The caller chooses
which receipts to retain and aggregate. The operation is local and read-only.

```sh
# Use a new/private location: receipts can include sensitive stdout/stderr.
umask 077
praxis-next run --json 'printf hello' > receipts.jsonl
praxis-next stats receipts.jsonl
```

For a browser-readable overview, generate a static page and open it yourself:

```sh
(set -o noclobber; praxis-next stats receipts.jsonl --html > run-summary.html)
```

`--html` changes only the presentation, not the scan or exit codes. A page
written with exit 1 or 3 is visibly marked partial; it covers only the valid
prefix. The page includes aggregate numbers but no command, stdout/stderr text,
receipt path or raw input. It uses no scripts or external assets. This is not a
live dashboard: there is no listener, browser launch, background collection,
or auto-refresh. Never redirect the overview to the input file.

## Historical windows

Use `praxis-next stats receipts.jsonl --window 7d --as-of-unix-ms 1728000000000`
(optionally with `--html`). `24h` and `7d` are fixed durations; the caller
supplies the end instant as Unix milliseconds. Both endpoints are included.
Omit both flags to aggregate all rows, including ordinary unstamped receipts.

For a window, the caller must add a top-level `observed_at_unix_ms` unsigned
integer to each v2 receipt when retaining it. The executor neither adds this
field nor guesses it from file timestamps. Out-of-order rows are supported.
Valid rows outside the interval, including future rows, count toward scan limits
but not aggregate totals. A missing, duplicate or invalid timestamp stops the
scan with `invalid_timestamp` and exit 1; it is not silently skipped. The JSON
report adds a `window` object with exact decimal-string `start_unix_ms` and
`end_unix_ms` plus `outside_window_receipts`. The HTML view shows those same
bounds and the excluded count, never individual timestamps.

Input is one version-2 `run --json` receipt per physical UTF-8 line, with an
optional final newline. This is not a reader for old metrics logs, batch
wrappers or session receipts. The reader projects only the version, outcome,
exit code, elapsed time, and each stream's total byte count and truncation flag.
Other fields (including text) are not emitted. Input claims are not authenticated;
supplied receipts can be inaccurate or duplicated. The report does not estimate
token or time savings.

JSON report version 1 includes the valid prefix's receipt count, outcome buckets,
number of receipts with either stream truncated, and total elapsed milliseconds
and stdout/stderr bytes as exact decimal strings. Elapsed time is a sum, not wall
clock time. Stream counts use the receipt's observed bytes, not retained bytes
or lengths of UTF-8 text. A timeout/cancellation/I/O failure takes precedence
over a recorded process exit code.

Default limits are 16 MiB scanned and 1 MiB per line. `--max-scan-bytes`
accepts 1 through 256 MiB in bytes; `--max-line-bytes` accepts 1 through 16 MiB
in bytes, excluding LF. Input must be a regular file; there is no stdin,
network, or history search. Use a stable input file, not a concurrently modified
log. A budget hit returns only the completely read, valid prefix. At the exact
scan boundary, EOF is not probed and the report is conservatively partial.

| Exit | Meaning |
| --- | --- |
| 0 | EOF, including an empty input. |
| 1 | Malformed row, unsupported schema, line limit or read error; report identifies the 1-based error line. |
| 2 | Invalid usage or the input could not be opened as a regular file. |
| 3 | Scan budget reached; no error line. |
