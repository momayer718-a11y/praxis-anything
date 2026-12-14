# Session stdout readiness (preview)

The `session` MCP tool accepts `readiness_pattern` on `action: "start"`. It is a literal string of 1–4096 UTF-8 bytes, not a regular expression. Register it at start so early output is observed. Matching operates on raw stdout only, across output chunks; stderr does not match.

```json
{"action":"start","cmd":"printf READY; sleep 10","readiness_pattern":"READY"}
```

Then pass the returned id:

```json
{"action":"wait_ready","id":1,"wait_ms":1000}
```

The response contains `status` and session `info`. Status is `ready`, `exited`, `timed_out`, `cancelled`, or `error`. Unknown ids, missing readiness configuration and invalid wait limits are argument errors. A match reports its first zero-based stdout byte offset in `info.readiness.matched_offset`; `bytes_seen` counts observed stdout bytes. This does not prove application health or port availability.

Waiting defaults to an immediate observation (0 ms), with a maximum of 30 seconds per request. A timeout or cancellation of the wait does **not** kill the session. Its independent total lifetime timeout still applies. Use `kill` explicitly when needed. The MCP adapter also applies its normal request cancellation behavior, so a cancelled caller may receive a protocol cancellation rather than a status object.

Readiness observes output independently of consuming `read` calls and bounded output retention. Waiting does not consume output; reading or dropping old output does not erase an observed match. A sticky match remains ready after process exit. Without a match, exit ends the wait. No matching search through earlier output is performed when adding a pattern later: patterns cannot be added after start.

The implementation bounds pattern memory and uses linear-time streaming matching. It does not implement regex or port readiness, PTYs, service health checks, filesystem confinement, or compatibility with legacy readiness syntax.
