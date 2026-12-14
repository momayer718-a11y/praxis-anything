//! Black-box contract coverage for `praxis-next compact`.
#![cfg(unix)]

use serde_json::{json, Value};
use std::{
    fs,
    path::PathBuf,
    process::{Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};

static NEXT: AtomicU64 = AtomicU64::new(0);

struct Fixture(PathBuf);

impl Fixture {
    fn new() -> Self {
        let root = std::env::temp_dir().join(format!(
            "praxis-compact-test-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&root).unwrap();
        Self(root)
    }

    fn input(&self, bytes: impl AsRef<[u8]>) {
        fs::write(self.0.join("input file"), bytes).unwrap();
    }

    fn cli(&self, args: &[&str]) -> Output {
        Command::new(env!("CARGO_BIN_EXE_praxis-next"))
            .current_dir(&self.0)
            .arg("compact")
            .args(args)
            .output()
            .unwrap()
    }

    fn compact(&self, scan: usize, line: usize, output: usize) -> Output {
        self.cli(&[
            "input file",
            "--max-scan-bytes",
            &scan.to_string(),
            "--max-line-bytes",
            &line.to_string(),
            "--max-output-bytes",
            &output.to_string(),
        ])
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        // Only remove the exclusively created fixture directory.
        assert!(self.0.is_absolute());
        assert!(self
            .0
            .file_name()
            .unwrap()
            .to_string_lossy()
            .starts_with("praxis-compact-test-"));
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn report(out: &Output, exit: i32, reason: &str, output_cap: usize) -> Value {
    assert_eq!(
        out.status.code(),
        Some(exit),
        "stdout: {}\nstderr: {}",
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&out.stderr)
    );
    assert!(out.stdout.len() <= output_cap);
    let value: Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(value["schema_version"], 2);
    assert_eq!(value["complete"], reason == "eof");
    assert_eq!(value["stop_reason"], reason);
    assert_eq!(value["output_bytes"], out.stdout.len());
    assert!(value["bytes_scanned"].is_u64());
    assert!(value["lines_scanned"].is_u64());
    assert!(value.get("error_line").is_some());
    if exit != 1 {
        assert!(value["error_line"].is_null());
    }
    assert!(value["runs"].is_array());
    value
}

fn reconstruct(value: &Value) -> Vec<u8> {
    let mut bytes = Vec::new();
    let mut next_line = 1_u64;
    let mut previous = None;
    for run in value["runs"].as_array().unwrap() {
        assert_eq!(run["line"], next_line);
        let count = run["count"].as_u64().unwrap();
        let text = run["text"].as_str().unwrap();
        assert!(count >= 1);
        assert_ne!(previous, Some(text), "identical adjacent runs must fold");
        for _ in 0..count {
            bytes.extend_from_slice(text.as_bytes());
        }
        next_line += count;
        previous = Some(text);
    }
    bytes
}

#[test]
fn only_exact_adjacent_physical_lines_fold_and_eof_reconstructs_byte_for_byte() {
    let f = Fixture::new();
    let input = concat!(
        "same\n",
        "same\n",
        "same\r\n",
        "same\r\n",
        "same\n",
        "same \n",
        "\n",
        "\n",
        "\r\n",
        "\x1b[31merror: 中\x1b[0m\n",
        "\x1b[31merror: 中\x1b[0m\n",
        "error: 中\n",
        "warning: \tkeep\0this\rtoo\n",
        "same\n",
        "same"
    );
    f.input(input);
    let value = report(&f.compact(4096, 256, 4096), 0, "eof", 4096);
    assert_eq!(value["bytes_scanned"], input.len());
    assert_eq!(value["lines_scanned"], 15);
    assert_eq!(
        value["runs"],
        json!([
            {"line":1,"count":2,"text":"same\n"},
            {"line":3,"count":2,"text":"same\r\n"},
            {"line":5,"count":1,"text":"same\n"},
            {"line":6,"count":1,"text":"same \n"},
            {"line":7,"count":2,"text":"\n"},
            {"line":9,"count":1,"text":"\r\n"},
            {"line":10,"count":2,"text":"\x1b[31merror: 中\x1b[0m\n"},
            {"line":12,"count":1,"text":"error: 中\n"},
            {"line":13,"count":1,"text":"warning: \tkeep\0this\rtoo\n"},
            {"line":14,"count":1,"text":"same\n"},
            {"line":15,"count":1,"text":"same"}
        ])
    );
    assert_eq!(reconstruct(&value), input.as_bytes());
}

#[test]
fn empty_input_is_complete_even_with_only_the_output_reserve() {
    let f = Fixture::new();
    f.input(b"");
    let value = report(&f.compact(1, 1, 512), 0, "eof", 512);
    assert_eq!(value["bytes_scanned"], 0);
    assert_eq!(value["lines_scanned"], 0);
    assert_eq!(value["runs"], json!([]));
}

#[test]
fn scan_cap_preserves_complete_lines_without_assuming_eof_or_validating_a_cut_line() {
    let f = Fixture::new();
    let prefix = "ok\r\nok\r\n";
    let input = format!("{prefix}中\nend");
    f.input(input.as_bytes());
    for (cap, lines, expected) in [
        (1, 0, ""),
        (prefix.len(), 2, prefix),
        (prefix.len() + 1, 2, prefix), // In the middle of the UTF-8 scalar.
        (input.len(), 3, "ok\r\nok\r\n中\n"), // Last line lacks LF.
    ] {
        let value = report(&f.compact(cap, 64, 1024), 3, "scan_limit", 1024);
        assert_eq!(value["bytes_scanned"], cap);
        assert_eq!(value["lines_scanned"], lines);
        assert_eq!(reconstruct(&value), expected.as_bytes());
    }
    f.input(prefix);
    let exact = report(&f.compact(prefix.len(), 64, 1024), 3, "scan_limit", 1024);
    assert_eq!(exact["bytes_scanned"], prefix.len());
    assert_eq!(exact["lines_scanned"], 2);
    assert_eq!(reconstruct(&exact), prefix.as_bytes());
    let past = report(&f.compact(prefix.len() + 1, 64, 1024), 0, "eof", 1024);
    assert_eq!(past["bytes_scanned"], prefix.len());
    assert_eq!(past["lines_scanned"], 2);
    assert_eq!(reconstruct(&past), prefix.as_bytes());
}

#[test]
fn invalid_utf8_reports_the_error_line_and_keeps_the_exact_valid_prefix() {
    let f = Fixture::new();
    for input in [
        b"ok\nok\n\xff\nlater\n".as_slice(),
        b"ok\nok\n\xe4\xb8".as_slice(),
    ] {
        f.input(input);
        let value = report(&f.compact(1024, 64, 1024), 1, "invalid_utf8", 1024);
        assert_eq!(value["error_line"], 3);
        assert_eq!(value["lines_scanned"], 2);
        assert_eq!(value["runs"], json!([{"line":1,"count":2,"text":"ok\n"}]));
        assert_eq!(reconstruct(&value), b"ok\nok\n");
    }
}

#[test]
fn line_limit_counts_bytes_including_cr_but_excluding_lf() {
    let f = Fixture::new();
    let prefix = "éa\r\n"; // Four bytes before LF.
    f.input(format!("{prefix}éaa\r\nlater\n"));
    let value = report(&f.compact(1024, 4, 1024), 1, "line_limit", 1024);
    assert_eq!(value["error_line"], 2);
    assert_eq!(value["lines_scanned"], 1);
    assert_eq!(reconstruct(&value), prefix.as_bytes());
}

#[test]
fn output_limit_reserves_the_report_and_charges_json_escaping() {
    let f = Fixture::new();
    f.input(format!("ok\nok\n{}\nlater\n", "\x01".repeat(200)));

    let no_runs = report(&f.compact(4096, 512, 512), 3, "output_limit", 512);
    assert_eq!(no_runs["lines_scanned"], 1);
    assert_eq!(no_runs["runs"], json!([]));

    // The next line would fit as raw bytes, but each control byte needs a
    // six-byte JSON escape. It must not appear partially or skip to "later".
    let limited = report(&f.compact(4096, 512, 1024), 3, "output_limit", 1024);
    assert_eq!(limited["lines_scanned"], 3);
    assert_eq!(limited["runs"], json!([{"line":1,"count":2,"text":"ok\n"}]));
    assert_eq!(reconstruct(&limited), b"ok\nok\n");
}

#[test]
fn usage_and_open_errors_emit_no_json() {
    let f = Fixture::new();
    f.input(b"ok\n");
    for args in [
        &["missing"][..],
        &["."], // A directory is not a regular file.
        &[],
        &["input file", "--max-scan-bytes", "not-a-number"],
        &["input file", "--max-output-bytes", "511"],
    ] {
        let out = f.cli(args);
        assert_eq!(
            out.status.code(),
            Some(2),
            "args: {args:?}; stderr: {}",
            String::from_utf8_lossy(&out.stderr)
        );
        assert!(out.stdout.is_empty(), "args: {args:?}");
    }
}
