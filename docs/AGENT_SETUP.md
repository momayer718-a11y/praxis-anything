# MCP client setup

Praxis exposes the standard stdio MCP tools `run`, `run_batch` and `session`. Standalone protocol tests pass. Individual client applications have not all been tested end to end; **unverified is not the same as unsupported**.

Configure your client to launch the absolute path to `praxis`, with arguments `mcp --root /absolute/workspace` and environment `PRAXIS_NO_METRICS=1`. For clients using an `mcpServers` JSON configuration, the shape is typically:

```json
{
  "mcpServers": {
    "praxis": {
      "command": "/absolute/path/to/praxis",
      "args": ["mcp", "--root", "/absolute/workspace"],
      "env": {"PRAXIS_NO_METRICS": "1"}
    }
  }
}
```

Replace the placeholder paths. Configuration locations and schemas vary by client: consult its current documentation. This example does not change any installed client. On macOS, use manual configuration; `install`, `uninstall`, `hook` and `ui` configuration commands are disabled on Unix. The workspace root is not an OS sandbox.

The client registry contains Antigravity, Claude Code, Claude Desktop, Cursor, Devin, Windsurf, Codex CLI, ZCode, DSH, Grok, Hermes, OpenCode, Muse, Oh-My-Pi and Pi. These are client identities and configuration conventions, not a list of verified or rejected integrations. Support must be checked against each client's stdio MCP implementation and version.

When upgrading from the earlier preview, update the executable path, environment-variable prefix and MCP server key to `praxis` / `PRAXIS_`. Existing settings and logs are not automatically migrated, and previous names are not aliases.
