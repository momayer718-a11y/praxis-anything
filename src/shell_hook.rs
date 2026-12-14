//! Stateless PreToolUse routing replies, with no configuration or command execution.
use clap::ValueEnum;
use serde_json::{json, Value};

#[derive(Clone, Copy, ValueEnum)]
pub enum Host {
    ClaudeCode,
    Antigravity,
    Zcode,
}

pub const MAX_PAYLOAD_BYTES: usize = 256 * 1024;

/// Only explicitly recognized native shell calls with a command can be redirected.
/// Deferring never grants permission; the host applies its own policy.
pub fn reply(host: Host, input: &[u8], route_shell: bool) -> Value {
    let command = if route_shell {
        serde_json::from_slice::<Value>(input)
            .ok()
            .is_some_and(|event| match host {
                Host::ClaudeCode | Host::Zcode => {
                    let name = event.get("tool_name").or_else(|| event.get("toolName"));
                    let args = event.get("tool_input").or_else(|| event.get("toolInput"));
                    name.and_then(Value::as_str) == Some("Bash")
                        && has_command(args.and_then(|a| a.get("command")))
                }
                Host::Antigravity => event.get("toolCall").is_some_and(|call| {
                    call.get("name").and_then(Value::as_str) == Some("run_command")
                        && has_command(
                            call.get("args")
                                .and_then(|a| a.get("CommandLine").or_else(|| a.get("command"))),
                        )
                }),
            })
    } else {
        false
    };
    const REASON: &str = "Native shell routing is enabled. Use the configured Praxis MCP run, batch, or session tool. If Praxis is not available, ask the operator to review this hook configuration.";
    match (host, command) {
        (Host::Antigravity, true) => json!({"decision":"deny", "reason":REASON}),
        (Host::Antigravity, false) => json!({"decision":"ask"}),
        (_, true) => json!({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REASON
        }}),
        (_, false) => json!({}),
    }
}

fn has_command(value: Option<&Value>) -> bool {
    value
        .and_then(Value::as_str)
        .is_some_and(|s| !s.trim().is_empty())
}
