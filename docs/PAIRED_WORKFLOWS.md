# Paired local measurements for JSON handoff

## Standalone comparison

The baseline is commit `462cc70`. The candidate was built from this
standalone tree, packaged and extracted locally on Apple Silicon macOS
using Rust 1.100.1 and jq 1.7.1-apple. The comparison uses warm MCP stdio
and measures elapsed time through response decoding. Times exclude
model inference. Each cell gives the median in milliseconds over 30
runs, with arm order shuffled for each paired input.

| Padding | Separate jq | Piped jq | Unchanged on candidate | JSON pointer | Pointer with stdout omission |
|---|---:|---:|---:|---:|---:|
| 1 KiB | 10.125 | 7.987 | 10.410 | 6.510 | 6.439 |
| 32 KiB | 9.997 | 8.144 | 9.798 | 6.201 | 6.376 |
| 256 KiB | 12.286 | 9.227 | 12.196 | 7.361 | 6.543 |

All 450 successful-path executions returned the required value and
started the consumer once. The last option was faster than piped jq on
86/90 paired inputs. At 256 KiB its median was 29.09% lower. Response
sizes at that tier were 263,320, 744, 263,320, 262,949 and 715 UTF-8 bytes
in table order. A pipeline that already limits intermediate output saves
far fewer bytes than a workflow returning every producer's text.
At 32 KiB omission increased the median versus the pointer alone.

On the two guarded paths, 300 negative cases per path skipped the consumer
and 60 valid edge cases per path started it. Over the 1 MiB capture limit,
the selected pointer could not recover the entire document in 10/10
attempts. Source-side selection handled those inputs on both builds.
The separate four-field test measured 7.967 ms for one jq invocation
and 4.391 ms for per-consumer reuse of the parsed source.

## Earlier preview comparison

Apple Silicon macOS, release builds, warm stdio MCP, jq 1.7.1-apple.
These historical measurements precede the standalone port. The reference was a local pre-projection build. Each cell uses three rounds of ten seeded pairs,
shuffled within input size. The same synthetic payload is supplied to all
five arms. Timing starts before tools/call and ends after client JSON decoding.
It excludes setup, independent verification, model inference and network.
Bytes are UTF-8 tool text, excluding the outer protocol envelope. Every arm
must return the exact Unicode value including its trailing newline and leave
one downstream marker. All 450 successful-path trials passed.

| Padding | Old separate jq | Old piped jq | New unchanged | Pointer | Pointer + omission |
|---|---:|---:|---:|---:|---:|
| 1 KiB | 9.382 | 7.729 | 9.159 | 5.851 | 5.753 |
| 32 KiB | 9.079 | 7.447 | 9.124 | 5.672 | 5.544 |
| 256 KiB | 11.099 | 8.440 | 11.075 | 6.616 | 5.694 |

Values above are median milliseconds. Piped jq and the last arm both use
two jobs. Relative to piped jq the last arm won 89/90 pairs. At 256 KiB,
p95 was 9.404 vs 6.717 ms. Median response sizes were 263320, 744,
263320, 262949 and 715 bytes respectively. The large output savings apply
to workflows returning whole intermediates. Piping jq already avoided most
of that traffic. Omission alone lost 3.2% in the third 1 KiB round.

In the separate field-count experiment, a 35,000-integer padding array
increased parse work. One jq invocation read the file directly. Four string
fields into one consumer took 7.166 ms with jq, 4.992 with repeated parsing,
and 3.911 with per-consumer reuse (30 samples per arm).
This experiment uses valid fields only.

The guarded three-job reference and the final arm each skipped the consumer
on 300/300 negative cases. Both delivered all 60 valid edge cases. No gain
in correctness was observed. At 1.4 MB, a full capture at 1 MiB skipped all
ten consumers. Source-side jq succeeded on both binaries in all ten cases.
Select that path up front for oversized data. The host still selects this behavior explicitly.

## Reproduction

For a fresh standalone comparison, build commit `462cc70` and the current candidate in separate checkouts with
`CARGO_PROFILE_RELEASE_STRIP=none cargo build --release --locked --offline --bin praxis-next`.
With OLD and NEW set to absolute paths, run from the candidate checkout:

```sh
python3 tests/paired_workflows.py "$OLD" "$NEW"
python3 tests/fanout_workflows.py "$OLD" "$NEW"
python3 tests/projection_edges.py "$OLD" "$NEW"
```

For the three-way field-count comparison insert the intermediate binary
between OLD and NEW. The two-way version compares the reference with final.
No model quality, token savings or general throughput claim follows.
