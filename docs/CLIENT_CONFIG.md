# Generate a preview MCP configuration

`praxis-next client-config CLIENT --binary ABSOLUTE_PATH [--root ABSOLUTE_PATH]`
prints a standalone stdio MCP configuration to stdout. The entry is named
`praxis-next` so it is distinct from a legacy `praxis` entry.

| `CLIENT` | Output | Intended use |
|---|---|---|
| `claude-code` | A JSON object with `mcpServers` | Standalone input for Claude Code's `--mcp-config` (JSON or path to JSON). |
| `codex` | TOML with `[mcp_servers.praxis-next]` | A standalone disposable Codex home configuration, or a section to merge manually into an existing config. |
| `dsh` | Cordis `insert` patch, in JSON syntax accepted as YAML | Review as a standalone patch for a configuration-only DeepSeek Harness bundle. |

```sh
praxis-next client-config claude-code --binary "$PWD/target/debug/praxis-next" --root "$PWD"
praxis-next client-config codex --binary "$PWD/target/debug/praxis-next" --root "$PWD"
```

The generator does not read profiles or config, launch a client, probe paths,
copy environment variables into the snippet, or write files. It cannot detect
existing entries, validate executability, migrate configuration, install hooks,
or undo a manual edit. Review the snippet before use. Do not replace an existing
configuration with this output: it does not include your settings.

Both paths must be absolute, control-free UTF-8, and at most 4096 bytes each.
Claude Code additionally rejects `${` in launch paths because the client can
expand variable expressions. Spaces, quotes and backslashes are escaped for the
chosen format, not the shell. Omit `--root` to use the MCP server's startup
working directory. `--root` bounds cwd selection, **not filesystem access**.

Exit 0 prints a complete snippet and newline. Invalid input returns exit 2 with
no snippet. This emits client configuration, not an MCP tool definition or a
model/provider configuration.

## Discover conventional config files

```sh
praxis-next client-config-discover --project "$PWD" \
  --codex-home /absolute/path/to/disposable-codex-home \
  --binary "$PWD/target/release/praxis-next" --root "$PWD"
```

Discovery checks `.mcp.json` in the required project directory and, only when
`--codex-home` is supplied, `config.toml` in that directory. Both selected
folders must exist. The command does not consult `HOME`, `CODEX_HOME`, parent
projects or global profiles. It does not check whether clients are installed,
resolve their effective configuration, launch anything, or write files.

The JSON report contains only client labels, fixed filenames, and statuses:
`missing`, `available` (entry name unused), `already_configured` (exact launch),
`conflict`, or `unusable`. A symlink at the config filename, non-regular file,
invalid file, oversized file or read failure is `unusable`. The selected
directories themselves may resolve through symlinks; this is not a filesystem
sandbox. Exit 1 means at least one candidate is `conflict` or `unusable`;
exit 0 means neither was reported. Invalid arguments or discovery directories
exit 2. Use explicit checking/staging separately; discovery never installs.

## Preview a DeepSeek Harness registration

```sh
praxis-next client-config dsh --binary "$PWD/target/release/praxis-next" --root "$PWD"
```

This is a patch layer, not a complete bundle or profile. The row
`praxis-next-mcp` inserts the installed `@deepseek-ai/dsh-mcp-client` plugin
with namespace `praxis-next`, literal stdio arguments, template expansion off,
and an eight-second strict startup timeout. The five tools use the prefix
`mcp__praxis-next__`. Always pass `--root` when a particular workspace is
required; the patch does not change the client's startup cwd. It also does not
restrict which tools are offered to agents.

Use this as reviewed input for a configuration-only bundle (the bundle manifest
points `dsh.bundle.patch` at the patch file). Do not replace an existing
profile's patch or add the same row twice. `client-config-check` and
`client-config-stage` do not accept DSH: neither layered discovery, installation,
nor deregistration is implemented for it.

Verified on macOS arm64 with DeepSeek Harness 0.2.2-rc.5: its installed patch
reader and composer consumed the generated layer, and the resulting MCP row
ran a guarded JSONL query through the Agent loop on the DeepSeek Flash route.
This isolated check did not install a bundle or write a live profile.

## Check an existing client configuration (Unix)

```sh
praxis-next client-config-check --config "$PWD/.mcp.json" \
  --binary "$PWD/target/debug/praxis-next" --root "$PWD"
praxis-next client-config-check --client codex --config "$CODEX_HOME/config.toml" \
  --binary "$PWD/target/debug/praxis-next" --root "$PWD"
```

The default client is `claude-code`. The check only reads the explicit file; it
never resolves client config layers, discovers profiles, launches a client,
probes the binary or root, or modifies the file. It requires an absolute path
to an existing regular UTF-8 file of at most 1 MiB; final-component symlinks are
rejected, but the path can traverse symlinked parent directories.

For Claude Code, the JSON root and `mcpServers`, if present, must be objects.
Duplicate `mcpServers` or `praxis-next` keys in those objects are rejected.
For Codex, the whole TOML document must parse without duplicate keys or table
redefinitions, and `mcp_servers`, if present, must be a table. Names and values
are compared after decoding TOML strings. Neither check validates unrelated
entries against the client schema or includes their values in the report.

| `status` | Exit | Meaning |
|---|---:|---|
| `available` | 0 | No `praxis-next` entry in the inspected server map. |
| `already_configured` | 0 | Exact literal `command` and `args`; no extra fields, except optional `type: "stdio"` for Claude Code. |
| `conflict` | 1 | The entry exists but is different, unsupported, or ambiguous. This includes entries with an `env` field. |

Successful inspection emits a version-1 JSON report with `client`, `server_name`
and `status`. Invalid arguments, unreadable or invalid config return exit 2
with no report. Neither the report nor config-read errors echo existing values.
This is a point-in-time check of one file, not a guarantee against concurrent
edits or name collisions at other scopes. In-place installation, upgrades and
rollback are not implemented.

On macOS arm64, Claude Code loaded a checked fixture via `--mcp-config` and
Codex app-server 0.146.0 loaded a checked TOML fixture from a disposable
`CODEX_HOME`. Both discovered all five tools and left the fixture bytes
unchanged. These are discovery checks, not model-driven tool execution.

## Stage a Claude Code project configuration

```sh
praxis-next client-config-stage --config "$PWD/.mcp.json" \
  --output "$PRIVATE_EXISTING_DIR/praxis-candidate.json" \
  --binary "$PWD/target/debug/praxis-next" --root "$PWD"
```

Staging preserves every byte of the existing valid JSON document and only
inserts the new entry (or the whole `mcpServers` member if absent). An identical
entry produces an exact copy; a conflict, duplicate decoded key in either
of the two edited objects, or source/candidate above 1 MiB is rejected.
Unrelated nested configuration is not interpreted or checked against a client
schema. Paths obey the preflight rules; the output must not exist, and its parent
must already exist. The candidate is published atomically without overwriting
any entry (including symlinks), with file mode `0600`. Keep it in a private
local directory: existing secrets are preserved in the candidate, not redacted.

Exit 0 emits a version-1 JSON receipt (`status: "added"` or `"unchanged"`,
`bytes_written`, and `warning`); exit 2 emits no receipt for rejected inputs or
publication failures. A publication warning means the candidate was already
created, but temporary-file cleanup or parent-directory sync did not complete.
If the output stream closes, check the output path before retrying. This is not
an in-place edit, backup, rollback or compare-and-swap against the live source.
Concurrent source edits may invalidate a candidate; staging is for trusted local
directories and is not an adversarial filesystem synchronization primitive.

An isolated macOS arm64 Claude Code run loaded the staged candidate explicitly
with `--mcp-config` and discovered all five tools without changing either file.

## Stage a Codex configuration

```sh
praxis-next client-config-stage --client codex --config "$CODEX_HOME/config.toml" \
  --output "$PRIVATE_EXISTING_DIR/praxis-candidate.toml" \
  --binary "$PWD/target/debug/praxis-next" --root "$PWD"
```

Codex staging copies every source byte and appends a newline and a server table.
If the entry already matches, it instead makes an exact copy. It reparses the
candidate before publishing and refuses layouts where the new table cannot be
appended, such as a sealed `mcp_servers = {}` inline table. An `available`
preflight result is therefore not a guarantee that staging can append safely.
The same create-only, 1 MiB, private mode, and JSON receipt rules apply.

An isolated Codex app-server 0.146.0 run loaded the staged candidate as its
`config.toml`, discovered all five tools, and left source and candidate unchanged.
The test used a disposable `CODEX_HOME` with networking disabled, not a model.

## Stage deregistration without editing the source

```sh
praxis-next client-config-stage --remove --client claude-code \
  --config "$PWD/.mcp.json" --output "$PRIVATE_EXISTING_DIR/removed.json" \
  --binary "$BINARY"
```

Supply the same literal `--binary` and, if present, `--root` as the existing
entry. Only an exact `praxis-next` match can be removed. If it is absent, the
candidate is an exact copy (`status: "unchanged"`). A conflict or ambiguous
config produces exit 2 without a candidate. Successful removal reports
`status: "removed"`. The same create-only, private mode and size rules apply.

Claude Code removal deletes only the matching JSON member and its separator,
keeping unrelated values and leaving an empty `mcpServers` object if necessary.
With `--client codex`, removal accepts the exact generated standalone table or
an unmodified final table appended by staging. It verifies the remaining TOML
and refuses hand-edited layouts instead of guessing where the table ends.

Unlike legacy `uninstall`, this does not discover clients, touch `praxis`
entries or installed hooks, delete binaries, or update live config. It creates a
separate candidate for review; it does not reverse unrelated settings.
