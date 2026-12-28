# Bounded literal text search

`praxis-next text-search FILE --literal='build failed'` reads one explicitly chosen regular UTF-8 file and emits a compact JSON report. Use `--literal=TEXT` even for a pattern starting with a dash. Patterns are 1–4096 UTF-8 bytes, with no CR or LF. Matching is case-sensitive substring search within a physical line: no shell, regex, Unicode normalization, multiline matching, directory traversal, or network access.

Each entry in `matches` has a one-based physical `line` and exact `text`, including LF or CRLF if present. A line appears once regardless of occurrence count. A final unterminated line is eligible only when EOF was observed. Neither file path nor search pattern is echoed separately in a successful report; matching text is intentionally disclosed, so only search files you authorize the caller to read. Symlinks to regular files are accepted; this is not a sandbox or filesystem snapshot.

| Limit | Default | Accepted range |
| --- | ---: | --- |
| `--max-scan-bytes` | 16 MiB | 1 byte–256 MiB |
| `--max-line-bytes` (includes CR, excludes LF) | 1 MiB | 1 byte–16 MiB |
| `--max-output-bytes` (whole serialized report) | 64 KiB | 512 bytes–16 MiB |

The report has `schema_version: 1`, `complete`, `stop_reason`, `bytes_scanned`, `lines_scanned`, `error_line`, `output_bytes`, and `matches`. Counters describe scanner progress: a matching line omitted due to the output limit counts as scanned, while a partial or invalid line does not count as a scanned line. At the exact scan cap the reader does not probe for EOF. The output budget reserves room for metadata; entries that do not fit are omitted whole and scanning stops.

Exit 0 means EOF, including a complete search with zero matches. Exit 3 means partial coverage (`scan_limit` or `output_limit`); exit 1 means a data/read error (`invalid_utf8`, `line_limit`, or `io`), with a one-based `error_line`. Both preserve prior matches. Invalid usage or failure to open an eligible input exits 2 without a report. This CLI operation does not claim compatibility with legacy `grep`/`rg` flags, plain-text output, or their status codes.

For just the earliest matching line and the byte offset of the literal, see [first-match](FIRST_MATCH.md). It can stop as soon as that line has been read.
