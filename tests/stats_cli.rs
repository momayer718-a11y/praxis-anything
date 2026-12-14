//! Exercise CLI analytics against real receipts and untrusted input.
#![cfg(unix)]

use serde_json::{json, Value};
use std::io::Write;
use std::process::{Command, Output};

fn cli(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_praxis-next"))
        .args(args)
        .output()
        .unwrap()
}

struct Input(std::path::PathBuf);
impl Input {
    fn new() -> Self {
        let mut template = std::env::temp_dir()
            .join("praxis-stats-test.XXXXXXXX")
            .into_os_string()
            .into_encoded_bytes();
        template.push(0);
        // mkstemp creates a private file atomically.
        let fd = unsafe { libc::mkstemp(template.as_mut_ptr().cast()) };
        assert!(fd >= 0);
        unsafe { libc::close(fd) };
        template.pop();
        use std::os::unix::ffi::OsStringExt;
        Self(std::ffi::OsString::from_vec(template).into())
    }
    fn stats(&self, args: &[&str], status: i32) -> Value {
        let out = cli(&[&["stats", self.0.to_str().unwrap()], args].concat());
        assert_eq!(out.status.code(), Some(status), "{out:?}");
        assert!(out.stderr.is_empty());
        serde_json::from_slice(&out.stdout).unwrap()
    }
}
impl Drop for Input {
    fn drop(&mut self) {
        assert!(
            self.0.is_absolute()
                && self
                    .0
                    .file_name()
                    .unwrap()
                    .to_string_lossy()
                    .starts_with("praxis-stats-test.")
        );
        let _ = std::fs::remove_file(&self.0);
    }
}

#[test]
fn real_run_receipts_match_numeric_oracle_without_replaying_output() {
    let input = Input::new();
    let mut file = std::fs::File::create(&input.0).unwrap();
    let mut elapsed = 0u64;
    for (command, exit) in [
        ("printf private-output; printf err >&2", 0),
        ("exit 7", 7),
        ("kill -TERM $$", 143),
        ("exec /bin/sleep 5", 124),
    ] {
        let extra = if exit == 124 { "100" } else { "3000" };
        let out = cli(&[
            "run",
            "--json",
            "--max-output-bytes",
            "7",
            "--timeout-ms",
            extra,
            command,
        ]);
        assert_eq!(out.status.code(), Some(exit), "{out:?}");
        let receipt: Value = serde_json::from_slice(&out.stdout).unwrap();
        elapsed += receipt["elapsed_ms"].as_u64().unwrap();
        file.write_all(&out.stdout).unwrap();
    }
    drop(file);
    let before = std::fs::read(&input.0).unwrap();
    let stats = input.stats(&[], 0);
    assert_eq!(
        stats,
        json!({
            "schema_version": 1, "complete": true, "stop_reason": "eof", "bytes_scanned": before.len(),
            "error_line": null, "receipts": 4, "elapsed_ms": elapsed.to_string(), "stdout_bytes": "14",
            "stderr_bytes": "3", "truncated_receipts": 1,
            "outcomes": {"success":1,"nonzero":1,"signaled":1,"timed_out":1,"cancelled":0,"spawn_failed":0,"io_failed":0}
        })
    );
    assert_eq!(std::fs::read(&input.0).unwrap(), before);
}

#[test]
fn bounded_scan_and_invalid_rows_preserve_only_the_valid_prefix() {
    let input = Input::new();
    let row = json!({"schema_version": 2, "outcome":"cancelled", "exit_code":0,
        "elapsed_ms":u64::MAX, "stdout":{"total_bytes":u64::MAX,"truncated":true},
        "stderr":{"total_bytes":1,"truncated":true}});
    let line = format!("{row}\n");
    std::fs::write(&input.0, line.repeat(2)).unwrap();
    let exact = input.stats(&["--max-scan-bytes", &line.len().to_string()], 3);
    assert_eq!(exact["receipts"], 1);
    assert_eq!(exact["stop_reason"], "scan_limit");
    assert_eq!(exact["error_line"], Value::Null);
    let stats = input.stats(&[], 0);
    assert_eq!(stats["elapsed_ms"], "36893488147419103230");
    assert_eq!(stats["stdout_bytes"], "36893488147419103230");
    assert_eq!(stats["truncated_receipts"], 2);
    let overlong = input.stats(&["--max-line-bytes", "4"], 1);
    assert_eq!(overlong["stop_reason"], "line_limit");
    assert_eq!(overlong["receipts"], 0);
    let mut newer = row.clone();
    newer["schema_version"] = json!(3);
    for (bad, reason) in [
        (newer.to_string().into_bytes(), "unsupported_schema"),
        (br#"{"secret":"do not echo"}"#.to_vec(), "invalid_receipt"),
        (vec![0xff], "invalid_utf8"),
    ] {
        std::fs::write(
            &input.0,
            [line.as_bytes(), &bad, b"\n", line.as_bytes()].concat(),
        )
        .unwrap();
        let stats = input.stats(&[], 1);
        assert_eq!(stats["stop_reason"], reason);
        assert_eq!(stats["error_line"], 2);
        assert_eq!(stats["receipts"], 1);
        assert!(!stats.to_string().contains("do not echo"));
    }
}

#[test]
fn html_overview_only_displays_derived_metrics_and_marks_partial_input() {
    let input = Input::new();
    let row = json!({"schema_version": 2, "outcome":"exited", "exit_code":0,
        "elapsed_ms":u64::MAX,
        "stdout":{"total_bytes":12,"truncated":false,"text":"<script>private-fixture</script>"},
        "stderr":{"total_bytes":0,"truncated":false}});
    let line = format!("{row}\n");
    let complete = line.repeat(2);
    std::fs::write(&input.0, &complete).unwrap();
    let html = |args: &[&str], status| {
        let out = cli(&[&["stats", "--html", input.0.to_str().unwrap()], args].concat());
        assert_eq!(out.status.code(), Some(status), "{out:?}");
        assert!(out.stderr.is_empty());
        let text = String::from_utf8(out.stdout).unwrap();
        assert!(text.starts_with("<!doctype html>"));
        assert!(text.ends_with("</html>\n"));
        assert!(text.contains("default-src 'none'"));
        assert!(!text.contains("<script"));
        assert!(!text.contains("private-fixture"));
        assert!(!text.contains(input.0.to_str().unwrap()));
        text
    };
    let page = html(&[], 0);
    assert!(page.contains("Complete: end of input."));
    assert!(page.contains("Run receipts</th><td>2</td>"));
    assert!(page.contains("Elapsed milliseconds</th><td>36893488147419103230</td>"));
    assert!(page.contains("Observed stdout bytes</th><td>24</td>"));
    let page = html(&["--max-scan-bytes", &line.len().to_string()], 3);
    assert!(page.contains("Partial: scan budget reached."));
    assert!(page.contains("Succeeded</th><td>1</td>"));
    assert!(!page.contains("Error at line"));
    assert_eq!(std::fs::read_to_string(&input.0).unwrap(), complete);
    let invalid = format!("{line}<script>private-fixture</script>\n{line}");
    std::fs::write(&input.0, &invalid).unwrap();
    let page = html(&[], 1);
    assert!(page.contains("Partial: invalid run receipt."));
    assert!(page.contains("Error at line 2."));
    assert!(page.contains("Run receipts</th><td>1</td>"));
    assert_eq!(std::fs::read_to_string(&input.0).unwrap(), invalid);
}

#[test]
fn historical_windows_include_boundaries_and_validate_the_physical_prefix() {
    let input = Input::new();
    let end = 700_000_000;
    let start = end - 86_400_000;
    let row = |timestamp, bytes| {
        json!({"schema_version":2,"outcome":"exited","exit_code":0,"elapsed_ms":1,
            "stdout":{"total_bytes":bytes,"truncated":false,"text":"<script>PRIVATE</script>"},
            "stderr":{"total_bytes":0,"truncated":false},"observed_at_unix_ms":timestamp})
    };
    let rows = [(end + 1, 100), (start, 10), (start - 1, 1000), (end, 20)];
    let data = rows
        .iter()
        .map(|&(ts, bytes)| format!("{}\n", row(ts, bytes)))
        .collect::<String>();
    std::fs::write(&input.0, &data).unwrap();
    let day = ["--window", "24h", "--as-of-unix-ms", "700000000"];
    let report = input.stats(&day, 0);
    let oracle: u64 = rows
        .iter()
        .filter(|(ts, _)| (start..=end).contains(ts))
        .map(|(_, bytes)| bytes)
        .sum();
    assert_eq!(report["stdout_bytes"], oracle.to_string());
    assert_eq!(report["receipts"], 2);
    assert_eq!(
        report["window"],
        json!({"start_unix_ms":"613600000","end_unix_ms":"700000000","outside_window_receipts":2})
    );
    let week = input.stats(&["--window", "7d", "--as-of-unix-ms", "700000000"], 0);
    assert_eq!(week["receipts"], 3);
    assert_eq!(week["window"]["start_unix_ms"], "95200000");
    assert_eq!(input.stats(&[], 0)["receipts"], 4);
    let out = cli(&[&["stats", input.0.to_str().unwrap(), "--html"], &day[..]].concat());
    assert!(out.status.success());
    let html = String::from_utf8(out.stdout).unwrap();
    assert!(html.contains("613600000–700000000. Valid receipts outside window: 2."));
    assert!(!html.contains("PRIVATE") && !html.contains("700000001"));
    assert_eq!(std::fs::read_to_string(&input.0).unwrap(), data);

    let mut unstamped = row(end, 42);
    unstamped
        .as_object_mut()
        .unwrap()
        .remove("observed_at_unix_ms");
    let duplicate = format!(
        "{{\"observed_at_unix_ms\":700000000,{}",
        &row(end, 42).to_string()[1..]
    );
    let mut wrong_type = row(end, 42);
    wrong_type["observed_at_unix_ms"] = json!(end.to_string());
    for invalid in [
        unstamped.to_string().into_bytes(),
        duplicate.into_bytes(),
        wrong_type.to_string().into_bytes(),
        vec![0xff],
    ] {
        let reason = if invalid == [0xff] {
            "invalid_utf8"
        } else {
            "invalid_timestamp"
        };
        std::fs::write(&input.0, [data.as_bytes(), &invalid, b"\n"].concat()).unwrap();
        let report = input.stats(&day, 1);
        assert_eq!(report["stop_reason"], reason);
        assert_eq!(report["error_line"], 5);
        assert_eq!(report["receipts"], 2);
    }
}

#[test]
fn directory_and_invalid_budgets_are_open_or_usage_errors() {
    for args in [
        &["stats", "."][..],
        &["stats", "not-opened", "--max-scan-bytes", "0"],
        &["stats", "not-opened", "--window", "24h"],
        &["stats", "not-opened", "--as-of-unix-ms", "700000000"],
        &[
            "stats",
            "not-opened",
            "--window",
            "7d",
            "--as-of-unix-ms",
            "1",
        ],
    ] {
        let out = cli(args);
        assert_eq!(out.status.code(), Some(2));
        assert!(out.stdout.is_empty());
    }
}
