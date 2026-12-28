# Choosing evidence before the model reads a file

`praxis-next route` is an opt-in Unix CLI. A host supplies an already
authorized regular file. The executable never chooses a path from a prompt,
starts a shell, calls a model or reruns the producer. It follows symlinks to
regular files. A host must enforce scope and permissions before calling it.
This CLI command leaves the stdio tool list and client profiles unchanged.

## Two entry points

Use a typed request when the caller has an exact contract. Pass any
`--allow-*` permissions only with `--hint`. A typed query rejects them.
For example, an agent needs a count and a receipt from a saved report.
A single read can supply both, even when the file exceeds the batch binding
limit.

```sh
praxis-next route report.json --query '{"op":"json","fields":["/latest/receipt"],"count":{"array":"/rows","pointer":"/state","equals":"ready"}}'
praxis-next route events.jsonl --query '{"op":"jsonl_count","pointer":"/state","equals":"ready"}'
praxis-next route output.log --query '{"op":"first","literal":"ERROR "}'
praxis-next route memo.txt --query '{"op":"read"}'
```

With a natural-language task, let the host ask for candidate evidence.
Keep the original task in the conversation. The hint is a heuristic, and
the host or model still needs to judge whether the result covers the task.

```sh
praxis-next route report.json --hint '统计 `/rows/*/state == "ready"`，同时取 `/latest/receipt`'
praxis-next route events.jsonl --hint 'Count rows with `/state == "ready"`'
praxis-next route output.log --hint 'Find the first line containing `ERROR `'
praxis-next route memo.txt --hint 'Summarize the handoff' --allow-inline
```

The command reads only an explicitly supplied file. Never pass private
content through argv where process listings could expose it. Keep the model
away from arbitrary command execution. In a host integration use an argv
array with a fixed trusted executable and a fixed input selected by the host.
Treat file contents as untrusted data.

| Signal | Execution |
|---|---|
| JSON pointers enclosed in single backticks | Select up to 16 distinct fields with one parse. |
| Count cue and one equality predicate in backticks | Count a JSON array with `/*/` or stream JSONL/NDJSON. JSON fields can accompany the array count. |
| First occurrence cue and one quoted literal on a .log file | Stop at the first exact matching line. The reported offset is in bytes. |
| Short .txt or .md with explicit inline permission | Return the full text only if it fits the 512-byte serialized inline budget. |
| Plain scalar names with explicit permission | Select named JSON fields only when the whole request matches the supported grammar. |
| Unmarked, small JSON with complete-document permission | Return a validated object or array as text within the 512-byte serialized envelope. |
| Unmarked larger JSON with top-level permission | Return root scalars and container names in a 512-byte envelope. |
| Unmarked larger JSON with sample permission | Return shallow scalar paths, omitted paths and partial arrays in at most 1024 bytes. |
| No supported hint | Return `needs_query` with code 3 and ask the model to choose a typed operation. No implicit full-file fallback. |

Use spaces around `==` inside a predicate. Values use JSON types. Hints
recognize a limited set of English and Chinese cues. They cannot interpret
every negation, competing intent or instruction. Avoid hints for exact
business decisions, compound predicates and authorization checks. Restrict
field access separately if the caller is authorized for only some fields.

## Unmarked JSON and document size

For an already authorized JSON file, hosts may separately enable named-field
recognition and a small-document read. Neither permission is on by default.

~~~sh
praxis-next route run.json --hint '读取 stdout 对象里的 retained_bytes 和 total_bytes' --allow-names
praxis-next route run.json --hint '命令在标准输出写了什么？' --allow-names --allow-small-json
~~~

The first flag accepts a narrow Chinese or English request for up to six
distinct ASCII identifiers. A single named parent object is supported by the
Chinese grammar. Each name starts with a letter and contains at most 128
letters, digits or underscores. The source identifiers must match exactly.
The optional flat output-format suffix supplies no source names. All selected
values must be scalars. A failed recognized selection defers to the caller.
It cannot fall through to a full read.

The second flag authorizes **all** fields of an unmarked JSON object or array.
If no named selection is recognized, the bounded read validates the document
and returns the original text only when its complete envelope fits 512 bytes.
This permission may disclose fields unrelated to the question. Never enable
it when only selected fields may be read. A backtick hint does not take this
path. All additional JSON permissions are disabled by default.

A Python example in the source tree, `scripts/route_host.py`, keeps filename
selection with the host and constructs an argv array. It shows the same
file-specific tool menu and evidence representation for both execution modes.
The host must authorize the complete file before using this example.
`Host` options require Python booleans. The `allow_*` flags configure
`--hint` only. Turning them off still allows an explicit `--query` read
of the entire file. Keep the typed menu and invocation under host control.
When the document cannot be prefetched, the host can ask the model to choose
a typed operation. Keep evidence and commands separate. Use a strict JSON
decoder and verify the returned data types. The optional code-fence adapter
only removes a single enclosing JSON fence with no surrounding prose.

### Optional top-level overview

`--allow-overview` permits disclosure of **every top-level scalar value and
every container name** in a larger unmarked JSON object. Enable it only
after the host has granted this scope. It is independent of the permission
to read small documents. It cannot broaden a failed named-field selection.

~~~sh
praxis-next route run.json --hint '命令的退出码和结束状态是什么' --allow-names --allow-overview
~~~

After selection, an overview can be considered only for a file from 513
bytes through 4 MiB. It requires a JSON object with at most 16 root members,
at least one scalar, keys up to 128 UTF-8 bytes without control characters
and scalar encodings up to 128 bytes. If any bound fails or the complete
response exceeds 512 bytes, the host receives `needs_query` with no data.

The response has `scope: "top_level_scalars"`. It includes `fields` keyed by
escaped JSON Pointers and `containers` listing unexpanded objects and arrays.
`complete: true` applies only to this projection. Do not use it as proof of
anything inside a container. For example, a process status can be visible
while the text at `/stdout/text` requires another query. Check the requested
paths independently before accepting an answer.

### Optional shallow JSON sample

Use `--allow-sample` only with permission to disclose content from **any
part of the file**. This is separate from `--allow-overview`, which cannot
read out nested values. The flags are mutually exclusive. Neither flag
overrides a failed named-field selection or a backtick hint.

~~~sh
praxis-next route run.json --hint '标准输出是否发生了截断？' --allow-names --allow-sample
~~~

For a 513-byte through 4 MiB unmarked JSON object, this projection visits
at most 48 nodes including the root. It follows up to three path components
and only the first two entries of each array. Each visited object may have
at most 16 members. Keys on a visited path must fit 128 UTF-8 bytes without
control characters. Violating these constraints or exceeding the smaller
of the response budget and 1024 bytes defers the entire projection. There
must be at least one included scalar.

The receipt uses `scope: "sampled_scalars"`. Only the pointers in `fields`
have values. `skipped` lists scalars longer than 128 serialized bytes and
containers at the depth limit. `partial_arrays` lists arrays that have
more entries beyond the two examined. The host must never interpret silence
about a path as a missing key, an empty array, or a zero count.
`complete: true` confirms the bounded projection only. To answer a question
about another entry, use an exact typed query, for example
`{"op":"json","fields":["/records/2/line"]}`. If no evidence covers the
requested information, withhold the answer even if the model supplies one.
Small documents still require `--allow-small-json` for an unmarked read.

### Host example

The Python helper does not run a model or install any host configuration.
Here the caller owns both absolute paths, the permission decisions and the
conversation. This example grants access to a whole, non-sensitive file.
Both optional projections stay off.

~~~python
from scripts.route_host import Host

host = Host(
    allow_inline=True, allow_names=True, allow_small_json=True,
    explicit_stages=True, budget_aware=True,
)
messages = [
    {"role": "system", "content": host.menu(approved_file, question)},
    {"role": "user", "content": question},
]
evidence = host.invoke(binary, approved_file, "--hint", question)
display = host.present(evidence)
if display is not None:
    messages.append({"role": "user", "content": display})
if evidence.get("reason") == "needs_query":
    host.start(messages, False, approved_file)
~~~

The optional planning message uses the actual file size to warn against
a full read that cannot fit. It can suggest a typed operation appropriate to
the extension. The model still needs to specify the correct query. If the
requested operation cannot answer the question, defer it to the caller.
Keep errors and coverage checks on the host. In particular, the example
does not authorize executing arbitrary text or accepting an unsupported
claim in the final answer.

### After a deferred hint

An unchanged `focus` request on a stable file can repeat the same
unsuccessful native hint. Hosts offering this convenience operation can
replace its example with a planning message from `scripts/route_recovery.py`.
The helper accepts an exact native `needs_query` response for the initial
hint. A terminal error, a permission denial or an exhausted budget must
stay on its own error path. Call the helper only with the actual receipt
of that hint and a file already approved by the host.

~~~python
from scripts.route_recovery import notice

# The host has already approved a query menu for this JSON file.
cue = notice(evidence, suffix=approved_file.suffix,
             size=approved_file.stat().st_size, remaining=remaining_calls,
             allowed=approved_operations)
if cue:
    messages.append({"role": "user", "content": cue})
~~~

Pass a set or frozenset of authorized operations, for example
`{"json"}` for typed queries or `{"json", "read"}` when the whole JSON
file may also be shown. For TOML only `{"read"}` is supported. By default,
the message reports the miss and asks for a different query. This recovered
as many answers as the more specific advice on [24 new inputs](ROUTING_AFTER_MISS.md)
and used fewer fresh tokens on both models.

Set `specific=True` to suggest a full read when `read` is permitted and
the file fits the raw 4,096-byte limit. The complete response can still
exceed the output budget. Otherwise the helper suggests a JSON fields
query when authorized. It returns text or `None` and never starts a second
operation. Enforce the menu, requested fields, remaining calls and evidence
requirements independently of the model reply.

### Candidate scalars after a miss

For a stable JSON object, a host with permission to disclose **any part
of the file** can request an explicit, bounded search by key names. Use
an exact `--query` pointer when the path is known. Candidate search can
match several branches and does not interpret the question.

~~~sh
praxis-next route log.json --candidates '{"keys":["jobs","state"],"position":3}'
~~~

For `{"jobs":[{},{},{"state":"ready","id":4}]}` the only returned path is
`/jobs/2/state`. The optional position is one-based, from 1 through 10,000.
Returned JSON Pointers use zero-based indices. Every object edge must be
an exact member of the provided set of 1 to 32 distinct keys. Their order
is irrelevant. A key starts with a letter or underscore and contains only
letters, numbers, underscores or hyphens, up to 128 UTF-8 bytes. With a
position, only fields under that one array element are eligible. Without
a position, reaching a named array defers the projection.

The CLI reads one regular file, at most 4 MiB plus one overflow byte.
Duplicate object keys are invalid. After parsing, the search visits up
to 64 matched nodes including the root, down to six path components. A
second array, repeated leaf name, out-of-range position, floating point
leaf or exceeded bound prevents a partial result. The output may hold
up to six strings, booleans, integers or nulls, each encoded in at most
128 bytes. The total envelope fits the smaller of 1,024 bytes and the
response limit. This separate mode cannot be combined with `--hint`,
hint grants or `--query`.

The scope is `named_scalars`. A complete projection only proves the
listed values. Some input names may not match. Even common words in a
question can match unrelated fields. Do not use this operation to
decide permissions, resolve competing intents or prove absence.

The optional host adapter considers an extra call only on an exact
`needs_query` hint miss for an approved .json file larger than 4,096
bytes, with a positive remaining call budget. Bind both the task and the
file in the host. Do not forward model arguments as new selectors.

~~~python
from scripts.route_candidates import fetch
from scripts.route_host import Host

# Both grants below must come from the host's existing file policy.
result, request = fetch(
    binary, approved_file, original_task, first_receipt,
    remaining=remaining_calls, allow_document=whole_file_granted,
    allow_candidates=candidate_projection_granted,
)
if request is not None:
    remaining_calls -= 1
    if result.get("complete") is True:
        visible = Host.present(result)
~~~

The adapter removes a recognized flat JSON output template. It takes
backtick-marked names when present and otherwise tries whole ASCII
words. It can recognize one simple ordinal. A marked key missing from
the projection withholds the result. An optional `on_withheld` callback
receives the native route, receipt digest and reason for that decision.
Keep this diagnostic within the authorized host. A grammar rejection
returns `(None, None)` without spending the call. Charge every invocation,
including an incomplete response, and stop on an unexpected subprocess
error. Neither the adapter nor the CLI silently expands to a whole read.

#### Offering the same operation to a model

The model-facing operation is exactly `{"op":"locate"}`. It is a host
request. Keep the original question, file, permission checks and budget
under host control. Reject extra arguments instead of adding model-supplied
keys to the search. Continue to expose the separate `json` operation for
callers that already know a pointer. Do not forward `locate` as a native
`--query`.

`scripts/route_candidates.py` supplies three optional strings used in the
[paired experiment](ROUTING_CANDIDATES.md). Advertise `LOCATE_MENU` only
if the host implements the operation. When the first hint misses and a
planning decision remains, append `LOCATE_EXAMPLE` and optionally
`LOCATE_ARGUMENT_NOTICE` to the miss message. The notice explicitly
explains that this operation takes no extra arguments. It can help a
model use the existing tool and increases the planning prompt length.
Measure both effects with the target model.

### Optional follow-up for a position in an array

A separate Python helper in the source tree can focus on one requested
array item. It never chooses a filename. Only use the helper when the host
has authorized the **entire** JSON input, disclosure of an individual
item, and a second typed read. Use a stable file.

~~~python
from scripts.route_focus import prefetch
from scripts.route_host import Host

host = Host(allow_names=True, allow_small_json=True, allow_sample=True,
            explicit_stages=True, budget_aware=True)
receipt, trace = prefetch(host, binary, approved_file, question)
visible = host.present(receipt)
~~~

For a single positive ordinal in a supported Chinese or English form, the
helper can translate a one-based position into a zero-based JSON Pointer.
For example, the third item in an array at `/records` is `/records/2`.
On a sample it requires exactly one partially read array at the root
and a position beyond the first two items. On a complete small object it
requires exactly one root array long enough for the request. A selected
item receives a separate 512-byte envelope limit. The model sees only the
final receipt. The optional trace records the additional request and status.

The pointer helper defers “from the end” and “from the end-of-list”.
It accepts a simple forward request such as “Read the third entry from
the end-of-year field.” only when the eligible array's name matches
exactly. An unqualified “from the end-of-year”, a comparison or an extra
direction clause still defers. This exception applies to the array pointer
helper only.

Ambiguous matches, unsupported wording and other input types keep the
original evidence. If the extra query fails, the model receives no
speculative data and the host can request a different strategy. This narrow
grammar cannot disambiguate all prose. Verify that the requested field is
inside the selected item before accepting an answer.

### First or last entries of a Praxis receipt

The optional source-tree helper `scripts/route_endpoints.py` handles an
unfiltered first item, last item or both in one *known, ordered* primary
array. This experiment is limited to complete Praxis v2 line slices,
compact runs, symbols and Markdown headings. A request about the last
matching record, the final source line or the last element **of each group**
has a different scope. Keep these requests on a separate verified path.

The host must authorize reading the stable file, confirm its provenance
and resolve all parent directories. It must also authorize disclosing the
selected row, its index, the array path and length. Two rows require
a separate grant. The helper checks the final file component, receipt
structure, row types, scan budget and serialized output budget. Structural
checks cannot establish the origin or intent of arbitrary JSON.

~~~python
from scripts.route_endpoints import prefetch, present

# This example grants access to one item of a trusted, unfiltered receipt.
ev, trace = prefetch(host, binary, approved_file, question,
                     allow_document=True, allow_endpoint=True,
                     allow_pair=False)
if ev.get("complete") is True:
    visible = present(host, ev)
~~~

The helper performs one local file read up to 4 MiB with a one-byte overflow
probe. It returns at most 512 UTF-8 bytes of JSON before the presentation
prefix. It does not invoke the binary or a model. The same function signature
allows the host to select this prefetcher for the appropriate task.
Use its own `present` so the model sees `length` and `positions`. All grants
default to false. A miss returns `needs_query` with no data. Never treat a
miss or a permission failure as authorization for a broader read. The caller
must check that the array, positions and visible fields establish the
requested fact. Reject unsupported claims even if the generated value looks
plausible. This helper and the evaluation's on-demand `edge` operation are
outside the installed CLI and MCP surface.

### Choosing a lookup or a bounded view

For an already authorized, unfiltered v2 command receipt, the optional
source adapter in `scripts/route_window.py` chooses among a single item,
both endpoints, a one-based ordinal, a unique middle item, metadata,
a small inline response and a bounded view. Supply trusted absolute paths
and a stable regular JSON file. Confirm that the request concerns the
ordered entries of that receipt. Never infer this permission from a matching
schema, a question or the model's output.

~~~python
from scripts.route_host import Host
from scripts.route_window import prefetch, present

host = Host()
# Permit one row with its index, length and path, including a unique middle.
ev, trace = prefetch(host, binary, approved_file, question,
                     allow_document=True, allow_item=True, allow_middle=True)
if ev.get("complete") is True:
    visible = present(host, ev)
~~~

Every grant defaults to false. A missing grant or failed read yields
`needs_query` and never causes a wider retry. Additional grants have
independent meanings.

| Grant | Permitted disclosure |
|---|---|
| `allow_document` | Local scan of a trusted receipt up to 4 MiB. Required by all paths. |
| `allow_item` | One full row, array path, length and zero-based position. |
| `allow_middle` | Together with item access, the sole middle row of an odd-length array. |
| `allow_pair` | Together with item access, the first and last rows. |
| `allow_metadata` | A fixed set of top-level scalar receipt fields. |
| `allow_inline` | Full text when the size rule chooses a raw file of at most 512 bytes. |
| `allow_window` | For a larger file, metadata, path, length and up to three full rows within 1,024 serialized bytes. |

With the default `policy="task"`, a specific lookup takes priority. If the
host chooses `policy="size"` the adapter considers only inline and window
access, even for a known position. The host chooses one policy before any
read. Do not retry a denied task lookup with the other policy.

The last two grants authorize a fallback even for unfamiliar wording. The
window independently permits multiple rows. Only enable it if that entire
scope is disclosable. The adapter defers malformed output templates and
some explicit restrictions, including filters, original source boundaries
and instructions after a template. Its
language checks cannot establish a user's intended disclosure scope. For
row-only access, keep both broad grants disabled and supply the position
explicitly when known. The window tries the first, last and unique middle rows in
that order and omits any that do not fit. Calling `preview` explicitly can
request a window even on a small receipt. The size split applies to
`prefetch`. A successful window covers only
the fields it displays. Check the required facts before accepting an answer.
For a known path or a reliable existing query, use it directly.

#### Counting from one

On a trusted, ordered receipt, a host can pass `count_from_one=True`
to `route_window.prefetch` with `policy="task"`. The option is off
by default. For example, `从第 1 项起数，取第 4 项。` states an origin
and asks for one item. With document and item grants the selector
requests item four, at zero-based index three. The original question
is preserved. The size policy ignores this option.

The rule accepts a separate Chinese counting clause and one explicit
positive position. A missing target, multiple targets, a different
origin or conflicting named arrays cannot authorize a specific read.
If no position is selected, the ordinary fallback grants still apply.
Disable inline and window access for row-only tasks. Explicitly naming
an array that does not match the receipt prevents the item projection.
The [four-question check](ROUTING_REPOSITORY.md#follow-up-on-counting-from-one)
revisits the cases that motivated the change.

### Compare two authorized first reads

Build the release binary, then run this example from the repository root.
Both reads are authorized independently for the same generated test file.
The size policy returns the first and last headings. It leaves the fourth
heading unknown. The task policy returns `Topic 4` at `/headings/3`, together
with its position and an array length of 20. Use `route_window.present`
to retain this evidence. The generic `Host.present` rejects scoped receipts.

~~~sh
python3 -B - <<'PY'
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from scripts.route_host import Host
from scripts.route_window import prefetch, present

host = Host()
binary = Path("target/release/praxis-next").resolve()
with TemporaryDirectory() as tmp:
    source = Path(tmp).resolve() / "guide.md"
    source.write_text("".join(f"# Topic {i}\n" for i in range(1, 21)))
    path = source.with_suffix(".json")
    path.write_bytes(subprocess.check_output([binary, "digest", source]))
    for policy in ("size", "task"):
        ev, trace = prefetch(
            host, binary, path, "Get the fourth heading.", policy=policy,
            allow_document=True, allow_item=True, allow_window=True,
        )
        if ev.get("complete") is True:
            print(policy, present(host, ev))
        else:
            print(policy, trace["status"])
PY
~~~

These experiments do not install new client tools. The [controls](ROUTING_CONTROLS.md)
include an equal-access comparison, a size-only policy and examples where
incomplete coverage or a wrong selection can hurt.

## Optional source and report adapters

For a question about code, a host can select original lines from an already
authorized snapshot using [route_source.py](../scripts/route_source.py).
Use `--policy symbol` for a named function, `--policy adaptive` for narrower
sections or the default `task` policy for the broader read. The input is a
JSON object with a `goal` and a `files` mapping from labels to text. The script
reads stdin and returns evidence on stdout. Keep the full inputs available
for a follow-up read when a first view omits part of the answer.

Use `--policy auto` for mixed workloads. It prefers explicit functions for
one file and preserves all files in a multi-file request of at most 32 KiB.
Above that combined size it uses the broader selector. Only supply text
that may appear in full in the model context. The [source study](ROUTING_ASTRA.md)
documents the limits of this rule.

For a review of two complete authorized versions, [route_versions.py](../scripts/route_versions.py)
can remove duplicate lines shared across them while preserving the exact
content of both files. The adapter verifies reconstruction before returning
a complete unified diff and falls back to both full texts if needed.

For independent receipt questions approved for one conversation, the
[report adapter](../scripts/route_packet.py) can prepare a prompt, tool
description and separate request budgets. The host still binds each ID to
its input and checks permissions. For approved copying, [route_copy.py](../scripts/route_copy.py)
can limit options to visible source values. Its `guarded` function preserves
the general reader for multi-field requests over a partial window. A correct value alone may be
ambiguous if two fields contain the same number.

[Examples and GPT measurements](ROUTING_ASTRA.md#try-the-adapters) ·
[Strict local JSON](ROUTING_STRICT.md) · [Check the ledger](ROUTING_TRIALS.md)

## Host behavior

- Exit 0 carries `complete: true`. Completion is scoped to the requested
  calculation. A first match provides no validation of subsequent lines.
- Exit 1 carries a terminal error, such as `invalid_json` or `missing_field`.
  Keep control flags on the host. A host can pass only the error reason to
  the model. A terminal error never includes a partial count.
- Exit 2 indicates a bad request or an open/read failure. Inspect stderr.
- Exit 3 indicates a deferred hint or a limit. Change the operation or
  budget before retrying. Never supply an incomplete count as a final answer.

Whole JSON consumes at most 4 MiB plus a one-byte overflow probe. Larger
documents require an explicit source-side reduction. The maximum response
is 4096 bytes by default, adjustable from 512 bytes to 1 MiB with
`--max-output-bytes`. JSONL and log scans inherit the existing 16 MiB scan
and 1 MiB line budgets. JSONL stops conservatively at 100,000 matches.
Exact boundary exhaustion can be inconclusive. JSON equality uses serde_json
semantics, duplicate keys keep the last value, and missing match pointers
do not count. A missing requested field rejects the whole result. No snapshot
or hard disk-read deadline is promised.

For exact scalar outputs, the source tree includes `scripts/route_claims.py`.
Use trusted output bindings. A nonempty conflict list names mismatches without
disclosing reference values. An empty list covers only the checked bindings,
and None means evidence is unavailable. Never infer that an unchecked answer
is verified. A retry can reuse the same receipt without reading the file again.
The packaged CLI works without Python, MLX, or a model.
