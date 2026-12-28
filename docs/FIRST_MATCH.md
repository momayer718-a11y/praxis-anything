# First literal match in a saved log

Run `praxis-next first-match build.log 'error['` against a regular UTF-8 file. Save the original log during execution and check the build exit separately. This query never reruns a command. It is case sensitive and accepts a nonempty literal without CR or LF. It does not classify errors or infer their cause.

Read stop_reason before interpreting match. Exit 0 with match returns the first matching physical line, including its original terminator. line is one-based and byte_offset is the zero-based position of the literal in the file. Exit 0 with eof means no match. complete describes the query, so a successful hit does not validate later bytes. bytes_scanned counts consumed bytes through the line, excluding buffered read-ahead.

Exit 1 flags invalid UTF-8, oversized lines or I/O failures. Exit 2 covers usage and open errors. Exit 3 with scan_limit or output_limit is inconclusive. A line crossing the scan limit is never returned. Even exact exhaustion at the file end can prevent proving EOF. Output overflow never substitutes a later match. Defaults are 16 MiB scanned, 1 MiB per line excluding LF and 64 KiB of serialized JSON. Override with --max-scan-bytes, --max-line-bytes and --max-output-bytes.

Run `python3 tests/first_match.py target/debug/praxis-next` after building. The self-contained test runs ten failing producers and checks the saved logs and invocation counts. For a bounded list of matches, see [text search](TEXT_SEARCH.md).
