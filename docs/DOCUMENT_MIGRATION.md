# Document digest and compact migration

## Decision: distinct contracts, not aliases

The opt-in `praxis-next digest FILE` is a **bounded Markdown structural index**.
It is not the legacy content-aware document summary, log compactor, automatic
output formatter, or SHA-256 command. Legacy capabilities below remain pending
until explicitly replaced and tested; this document does not authorize removal
or a default executable switch. See the [project scope](<../README.md>)
for the wider gate. Legacy links below point to the external reference revision,
which is not a build dependency.

## New explicit file index

The [bounded document reader](<../src/document.rs>) emits a structured JSON report
with `schema_version`, `format`, `complete`, `stop_reason`, `bytes_scanned`,
`lines_scanned`, `error_line`, `output_bytes`, and `headings`. Each heading has
one-based physical `line`, `level`, and literal `title`. This is navigation, not
an explanation of document content or a relevance ranking.

The [line scanner](<../src/document_markdown.rs>) recognizes ATX headings with
one through six hashes and up to three leading spaces. It ignores headings
inside recognized backtick/tilde fenced code, respects closing delimiter length,
and excludes syntactic trailing hashes. It does not implement a full Markdown
AST, Setext headings, container blocks, front matter, inline markup rendering,
heading normalization, breadcrumbs, section previews, or semantic summaries.
There is no automatic format detection: JSON, code, logs and tables must not
silently be classified or summarized as another format.

Current reader defaults and validation bounds:

| Budget | Default | Valid range |
| --- | --- | --- |
| Physical input scan | 16 MiB | 1 byte–256 MiB |
| Physical line, excluding LF but including CR | 1 MiB | 1 byte–16 MiB |
| Complete compact JSON report, excluding trailing newline | 64 KiB | 512 bytes–16 MiB |

`complete` is true only for `eof`. `scan_limit` and `output_limit` explicitly
mark partial indexing; `line_limit`, `invalid_utf8` and `io` are error stops.
The CLI exits 0 at EOF, 1 on a scan error, 2 on usage/open failure, and 3 on
scan/output limits. A scan error retains the valid prefix and reports `error_line`.
At the exact scan cap the reader does not probe for EOF; a heading cut by the cap
is never emitted as a complete line. Output reserves 512 bytes for the report
envelope; a heading that would exceed the remaining budget is omitted whole.
Consumers must not interpret an empty heading list as proof of complete coverage.

Only regular files are supported, including symlinks resolving to regular files;
there is no stdin pipeline mode, confinement or transactional snapshot. Byte
budgets do not make stalled filesystem syscalls cancellable. On macOS, the
credential-free preview CLI regression covers complete indexing, budget
partials, invalid UTF-8 and missing input. A separate DeepSeek Flash fixture
called the actual CLI and selected the correct visible heading; neither check
establishes legacy compatibility.

## New reversible log compaction

`praxis-next compact FILE` uses the same regular-file and budget contract as
`digest` but folds **only adjacent, byte-identical UTF-8 lines**. The JSON
report replaces `format` and `headings` with `runs`, an ordered array of
`{line,count,text}` records. `line` is the first physical line of the run
(one-based), and `text` includes its original LF, CRLF or lack of a terminator.
To reconstruct the retained prefix, concatenate `text` repeated `count` times
for each run. No ANSI stripping, diagnostic classification, nonadjacent
folding or inferred equivalence is applied. Distinct lines always remain
distinct, so logs without adjacent repetition can grow in JSON form.

Example: bytes `ok\nok\nerror: failed\r\n` become two runs with line numbers
1 and 3, counts 2 and 1, and exact terminators. The same four exit classes
apply. On `output_limit` the first unretained line was validated and is counted
in `lines_scanned`, but it is not included in any run. At most 512 bytes are
reserved for the outer report, and the serialized run budget includes escaping,
separators and count growth. Errors retain the valid prefix;
`bytes_scanned` counts logically examined input, not buffered read-ahead.
Decoded text remains untrusted; do not print it unescaped to an interactive
terminal if it may contain controls. macOS CLI regression reconstructs the
fixture byte-for-byte, including mixed line endings and escaped controls. In
a separate fixture, DeepSeek Flash called the real CLI and reported the exact
error text, run start, and repeat count.

## Legacy user-visible paths that still need disposition

| Legacy path | Actual behavior | Migration disposition |
| --- | --- | --- |
| [smart_digest](<https://github.com/momayer718-a11y/praxis-anything/blob/aea0ec6d0d9f6d92fe7d8d79a69d9bdb841f5e51/src/digest.rs#L2705>) | Content-aware text rendering for JSON, tables, build logs, Markdown, code, diff and flat text; budget-dependent cards/maps, diagnostic selection and jump hints. | Pending independent structured-summary contract and format-specific fixtures. New heading index is not a replacement. |
| [single-run and batch formatting](<https://github.com/momayer718-a11y/praxis-anything/blob/aea0ec6d0d9f6d92fe7d8d79a69d9bdb841f5e51/src/output.rs>) | Human-oriented output caps, headers, per-job allocation, source references and spill jump hints; `compact` alters formatting. | Pending formatter compatibility decision. Do not silently enable document indexing for run/batch output. |
| [CLI fetch transformation](<https://github.com/momayer718-a11y/praxis-anything/blob/aea0ec6d0d9f6d92fe7d8d79a69d9bdb841f5e51/src/main.rs#L704-L725>) | Successful unfiltered non-raw source output exceeding the configured cap can be automatically digested. Raw/filtered/query paths bypass this transformation; piping/redirect behavior is explicitly part of the legacy path. | Pending fetch/source-reference integration. Explicit file indexing is not network fetch or automatic output transformation. |
| [compact builtin](<https://github.com/momayer718-a11y/praxis-anything/blob/aea0ec6d0d9f6d92fe7d8d79a69d9bdb841f5e51/src/builtins_text.rs#L2880-L2917>) | `compact [OPTIONS] [FILE...]` reads text inputs, strips ANSI and folds repetitive logs, then writes text with a trailing newline when needed. | Exact-line JSON compaction exists in the preview, but legacy pipeline, ANSI stripping, heuristic folds and plain-text formatting are not compatible. |
| [fold_compact](<https://github.com/momayer718-a11y/praxis-anything/blob/aea0ec6d0d9f6d92fe7d8d79a69d9bdb841f5e51/src/output.rs#L615>) | Heuristic repeated-line/build/test-progress reduction; e.g. more than four adjacent build chatter lines become a counted folded marker. | Pending tests for diagnostic preservation, repetition thresholds, escape handling and output fidelity. |
| [overflow handling](<https://github.com/momayer718-a11y/praxis-anything/blob/aea0ec6d0d9f6d92fe7d8d79a69d9bdb841f5e51/src/output.rs#L11-L16>) | Legacy temporary text spill and retention policies feed retrieval hints alongside summaries. | Pending legacy provenance/path and lifetime compatibility. Connection-scoped artifact handles do not inherit legacy filesystem paths or retention promises. |

The legacy digest is primarily an internal rendering subsystem, not evidence of
a legacy standalone command with the same argument and JSON schema as the new
`digest FILE`. Its `DocKind` and chunk structure include line and byte ranges,
breadcrumbs, previews, boilerplate flags and code flags. Jump hints differ for
web and spill sources and can advertise lines, sections, queries or external
inspection. A heading-only report cannot preserve that contract by renaming fields.

## Limits that must not be conflated

Legacy default rendering budgets are 16,384 bytes for a run and 8,800 bytes for
a batch, with `PRAXIS_MAX_OUTPUT_BYTES` override in the [formatter](<https://github.com/momayer718-a11y/praxis-anything/blob/aea0ec6d0d9f6d92fe7d8d79a69d9bdb841f5e51/src/output.rs#L11-L26>).
These are response rendering budgets, not bounded input scan promises.
[smart_digest](<https://github.com/momayer718-a11y/praxis-anything/blob/aea0ec6d0d9f6d92fe7d8d79a69d9bdb841f5e51/src/digest.rs#L2705-L2715>) returns the input unchanged when
its budget is zero or the input already fits: **zero there means no truncation**,
not the new reader's valid lower bound. It adapts presentation to budget, including
micro-cards below 300 bytes and another compact tier below 1,200 bytes. The legacy
overflow policy has six-hour retention and a 256-file cap; neither is an ephemeral
MCP artifact lifecycle guarantee.

## No silent mappings; concrete remaining work

1. Do not map legacy `compact` flags or pipelines to `digest FILE`. Preserve the
   distinction between lossy text folding and a machine-readable structural index.
2. Do not map `hash` to document digest. [File hash](<FILE_HASH.md>) is content
   identity for exact bytes; headings and summaries are not integrity proofs.
3. Do not infer network retrieval, automatic source summaries, JSON/table/code/diff
   understanding, previews or relevance selection from Markdown support.
4. Define explicit schemas and golden fixtures for each retained legacy format,
   including malformed inputs, UTF-8 boundaries, tiny budgets, ANSI, diagnostic
   retention, fences, and non-default line offsets. Keep unsupported modes explicit.
5. Define source provenance and stable navigation separately: section ranges,
   source identities, retrieval references, ownership and lifetime must agree with
   the actual artifact or network source, not copied legacy jump text.
6. Decide whether an opt-in formatter is needed. Never auto-format run/session
   output or change default execution semantics as a side effect of this index.

The retained [legacy digest](<https://github.com/momayer718-a11y/praxis-anything/blob/aea0ec6d0d9f6d92fe7d8d79a69d9bdb841f5e51/src/digest.rs>), [output formatter](<https://github.com/momayer718-a11y/praxis-anything/blob/aea0ec6d0d9f6d92fe7d8d79a69d9bdb841f5e51/src/output.rs>),
[compact implementation](<https://github.com/momayer718-a11y/praxis-anything/blob/aea0ec6d0d9f6d92fe7d8d79a69d9bdb841f5e51/src/builtins_text.rs>) and [legacy entry point](<https://github.com/momayer718-a11y/praxis-anything/blob/aea0ec6d0d9f6d92fe7d8d79a69d9bdb841f5e51/src/main.rs>)
remain production implementation, not replaced code. Completing this narrow
index does not complete the document-summary/compact migration.
