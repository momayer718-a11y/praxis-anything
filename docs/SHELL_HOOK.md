# Opt-in native shell routing

`praxis-next hook HOST [--route-shell]` reads one JSON PreToolUse payload
from stdin through EOF (up to 256 KiB) and emits a single JSON reply. It
neither runs the payload's command nor reads or modifies host configuration.
For example, test the reply independently of any installed host:

```sh
printf '%s\n' '{"tool_name":"Bash","tool_input":{"command":"pwd"}}' |
  praxis-next hook claude-code --route-shell
```

| Host | Explicit native tool and command | Defer | Deny |
| --- | --- | --- | --- |
| `claude-code`, `zcode` | `tool_name: Bash`, `tool_input.command` (also camel-case envelope fields) | `{}` | `hookSpecificOutput` with `PreToolUse` and `permissionDecision: deny` |
| `antigravity` | `toolCall.name: run_command`, `toolCall.args.CommandLine` or `.command` | `{"decision":"ask"}` | `{"decision":"deny", "reason": "…"}` |

Without `--route-shell`, or for malformed JSON, unknown tools or missing/empty
commands, the reply defers to the host; it never grants shell permission. With
routing enabled, a recognized command is denied even if it requests background
execution or contains `# allow-shell`. There is no in-command override and no
legacy environment toggle. Oversized input and read errors exit 2 without a
reply; cancellation exits 130. The host controls what happens on nonzero exit.

This is a routing convenience, not a sandbox, shell parser or authorization
boundary. The operator must verify that the host actually interprets the reply
and offers the Praxis MCP tools in all intended contexts before enabling routing.
The adapters are tested against local JSON fixtures, not live host installations.
There is no auto-install, automatic fallback or DSH hook adapter.
