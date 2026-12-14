//! Exact byte output on the CLI; JSON remains a text-facing receipt.
#![cfg(unix)]

use serde_json::Value;
use std::process::{Command, Output};

fn cli(args: &[&str], command: &str) -> Output {
    Command::new(env!("CARGO_BIN_EXE_praxis-next"))
        .arg("run")
        .args(args)
        .arg(command)
        .output()
        .unwrap()
}

#[test]
fn nonzero_run_keeps_native_binary_stdout_and_stderr() {
    let cmd = r"printf '\377\000A\r\n'; printf '\200\376\000' >&2; exit 7";
    let native = Command::new("/bin/sh").args(["-c", cmd]).output().unwrap();
    assert_eq!(native.stdout, b"\xff\0A\r\n");
    assert_eq!(native.stderr, b"\x80\xfe\0");
    let run = cli(&[], cmd);
    assert_eq!(run.status.code(), Some(7));
    assert_eq!(run.stdout, native.stdout);
    assert_eq!(run.stderr, native.stderr);
}

#[test]
fn caps_are_exact_byte_prefixes_even_inside_utf8_sequences() {
    let cmd = r"printf '\342\202\254\377'; printf '\307\000\n' >&2";
    let raw = cli(&["--max-output-bytes", "2"], cmd);
    assert!(raw.status.success());
    assert_eq!(raw.stdout, b"\xe2\x82");
    assert_eq!(
        raw.stderr,
        b"\xc7\0praxis: output truncated; use --json for counts\n"
    );
    let out = cli(&["--json", "--max-output-bytes", "2"], cmd);
    assert!(out.status.success());
    assert!(out.stderr.is_empty());
    let receipt: Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(receipt["schema_version"], 2);
    for (stream, text, total) in [("stdout", "\u{fffd}", 4), ("stderr", "\u{fffd}\0", 3)] {
        assert_eq!(receipt[stream]["text"], text);
        assert_eq!(receipt[stream]["total_bytes"], total);
        assert_eq!(receipt[stream]["retained_bytes"], 2);
        assert_eq!(receipt[stream]["truncated"], true);
        assert_eq!(receipt[stream]["lossy_utf8"], true);
    }
}

#[test]
fn zero_cap_and_timeout_do_not_change_retention_rules() {
    let out = cli(&["--max-output-bytes", "0"], r"printf '\377' >&2");
    assert!(out.status.success());
    assert!(out.stdout.is_empty());
    assert_eq!(
        out.stderr,
        b"praxis: output truncated; use --json for counts\n"
    );
    let out = cli(
        &["--timeout-ms", "1000"],
        r"printf '\377\000'; exec /bin/sleep 5",
    );
    assert_eq!(out.status.code(), Some(124));
    assert_eq!(out.stdout, b"\xff\0");
}
