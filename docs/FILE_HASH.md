# Bounded file hash (preview)

`praxis-next hash FILE [--max-bytes N]` returns a JSON SHA-256 receipt for an entire regular file. It accepts binary content. The default scan budget is 16 MiB, the maximum 256 MiB; a zero budget permits only an empty file.

Success contains `schema_version: 2`, `bytes_hashed` and lowercase hexadecimal `sha256`. Over-budget input or a detectable concurrent change returns an error, never a success receipt for a prefix. Streaming uses a fixed-size buffer rather than retaining the whole file.

Symlinks are allowed. The opened descriptor must identify a regular file; directories, FIFOs and other special files are rejected. This is not filesystem confinement. Initial/final descriptor metadata and length checks detect some concurrent changes, but hashing is not an atomic filesystem snapshot or proof against a writer restoring metadata. Filesystem reads are synchronous and may block even with a bounded byte budget; cancellation does not interrupt a blocked kernel read.

The [artifact library](<../src/artifact.rs>) independently records SHA-256 on publication and verifies the exact bytes it returns on retrieval. The CLI hash is **not** a replacement for the legacy document-summary `digest` command. No default legacy command was changed.

## macOS agent integration check

The extracted Apple Silicon preview was tested through the installed DeepSeek
Harness 0.2.2-rc.5 Agent loop, pi-ai provider adapter, native tool executor, and
MCP stdio bridge, in a separate in-memory context. The configured DeepSeek Flash
route made two model requests in one completed Agent turn. The only advertised
tool was `mcp__praxis__run`, and the native executor guard permitted exactly one
`hash` command on a randomized 757-byte fixture. The committed tool call and
result had matching IDs, and the tool receipt and final Agent answer both
matched an independent Node SHA-256 computation.

Before making any model request, the fixture also verified that the native
executor rejected a command with appended shell syntax. A separate offline
control checked the same guard and direct native dispatch without a model
request. This tests CLI hashing over `run`, not a dedicated `hash` MCP tool,
and does not change or verify the active GUI session or installed user presets.
The reports retain the configured model ID, not a separately verified upstream
response model ID.
