//! Host payloads are data, never executed or replayed.
use serde_json::{json, Value};
use std::io::Write;
use std::process::{Command, Output, Stdio};

fn invoke(host: &str, route: bool, payload: &[u8]) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_praxis-next"))
        .args(["hook", host])
        .args(route.then_some("--route-shell"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(payload).unwrap();
    child.wait_with_output().unwrap()
}

fn result(host: &str, route: bool, payload: &[u8]) -> Value {
    let out = invoke(host, route, payload);
    assert_eq!(out.status.code(), Some(0));
    assert!(out.stderr.is_empty());
    let line = std::str::from_utf8(&out.stdout).unwrap();
    assert_eq!(line.lines().count(), 1);
    assert!(!line.contains("private-fixture"));
    serde_json::from_str(line).unwrap()
}

#[test]
fn host_adapters_deny_only_explicitly_enabled_shell_routing() {
    for (host, input) in [
        (
            "claude-code",
            json!({"tool_name":"Bash","tool_input":{"command":"printf private-fixture # allow-shell", "run_in_background":true}}),
        ),
        (
            "zcode",
            json!({"toolName":"Bash","toolInput":{"command":"printf private-fixture"}}),
        ),
        (
            "antigravity",
            json!({"toolCall":{"name":"run_command","args":{"CommandLine":"printf private-fixture","IsDaemon":true}}}),
        ),
    ] {
        let body = serde_json::to_vec(&input).unwrap();
        let out = result(host, true, &body);
        if host == "antigravity" {
            assert_eq!(out["decision"], "deny");
            assert_eq!(result(host, false, &body), json!({"decision":"ask"}));
        } else {
            assert_eq!(out["hookSpecificOutput"]["hookEventName"], "PreToolUse");
            assert_eq!(out["hookSpecificOutput"]["permissionDecision"], "deny");
            assert_eq!(result(host, false, &body), json!({}));
        }
    }
}

#[test]
fn unrecognized_payloads_defer_and_oversize_errors_without_replaying_input() {
    for body in [
        &b""[..],
        &b"\xff"[..],
        &b"{invalid private-fixture"[..],
        &br#"{"tool_name":"Read","tool_input":{"command":"private-fixture"}}"#[..],
        &br#"{"tool_input":{"command":"private-fixture"}}"#[..],
        &br#"{"tool_name":"Bash","tool_input":{"command":"  "}}"#[..],
    ] {
        assert_eq!(result("claude-code", true, body), json!({}));
        assert_eq!(result("antigravity", true, body), json!({"decision":"ask"}));
    }
    let mut bounded = vec![b' '; praxis::shell_hook::MAX_PAYLOAD_BYTES];
    assert_eq!(result("claude-code", true, &bounded), json!({}));
    bounded.push(b'x');
    let out = invoke("claude-code", true, &bounded);
    assert_eq!(out.status.code(), Some(2));
    assert!(out.stdout.is_empty());
    assert!(String::from_utf8_lossy(&out.stderr).contains("256 KiB"));
}
