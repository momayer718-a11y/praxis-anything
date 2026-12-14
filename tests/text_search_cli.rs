#![cfg(unix)]

use serde_json::{json, Value};
use std::{
    fs,
    process::{Command, Output},
    sync::atomic::{AtomicUsize, Ordering},
};

fn fixture(input: &[u8], run: impl FnOnce(&dyn Fn(&[&str]) -> Output)) {
    static NEXT: AtomicUsize = AtomicUsize::new(0);
    let dir = std::env::temp_dir().canonicalize().unwrap().join(format!(
        "praxis-text-search-{}-{}",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ));
    fs::create_dir(&dir).unwrap();
    let file = dir.join("literal input");
    fs::write(&file, input).unwrap();
    run(&|args| {
        Command::new(env!("CARGO_BIN_EXE_praxis-next"))
            .arg("text-search")
            .arg(&file)
            .args(args)
            .output()
            .unwrap()
    });
    assert_eq!(fs::read(&file).unwrap(), input);
    assert_eq!(file.canonicalize().unwrap(), file);
    fs::remove_file(file).unwrap();
    assert_eq!(dir.canonicalize().unwrap(), dir);
    fs::remove_dir(dir).unwrap();
}

fn report(out: Output, exit: i32, reason: &str, cap: usize) -> Value {
    assert_eq!(out.status.code(), Some(exit), "{out:?}");
    assert!(out.stderr.is_empty() && out.stdout.len() <= cap);
    let parsed: Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(parsed["output_bytes"], out.stdout.len());
    assert_eq!(parsed["stop_reason"], reason);
    assert_eq!(parsed["complete"], reason == "eof");
    parsed
}

#[test]
fn literal_case_sensitive_and_terminators_are_preserved() {
    let text = "-猫.* -猫.*\r\n-猫abc\nskip\n-猫.*";
    fixture(text.as_bytes(), |run| {
        let r = report(run(&["--literal=-猫.*"]), 0, "eof", 65536);
        assert_eq!(r["schema_version"], 1);
        assert_eq!(r["lines_scanned"], 4);
        assert_eq!(r["bytes_scanned"], text.len());
        assert_eq!(
            r["matches"],
            json!([
                {"line":1,"text":"-猫.* -猫.*\r\n"}, {"line":4,"text":"-猫.*"}
            ])
        );
        let r = report(run(&["--literal=SKIP"]), 0, "eof", 65536);
        assert_eq!(r["matches"], json!([]));
    });
}

#[test]
fn scan_and_output_cutoffs_do_not_emit_partial_lines() {
    fixture(b"x\nx next\n", |run| {
        let r = report(
            run(&["--literal=x", "--max-scan-bytes=4"]),
            3,
            "scan_limit",
            65536,
        );
        assert_eq!(r["matches"], json!([{"line":1,"text":"x\n"}]));
        assert_eq!(r["lines_scanned"], 1);
        assert_eq!(r["bytes_scanned"], 4);
        let r = report(
            run(&["--literal=x", "--max-output-bytes=540"]),
            3,
            "output_limit",
            540,
        );
        assert_eq!(r["matches"], json!([{"line":1,"text":"x\n"}]));
        assert_eq!(r["lines_scanned"], 2);
    });
    fixture(&[b'x', b'\n', 0, 0, 0, b'x', b'\n'], |run| {
        let r = report(
            run(&["--literal=x", "--max-output-bytes=550"]),
            3,
            "output_limit",
            550,
        );
        assert_eq!(r["matches"], json!([{"line":1,"text":"x\n"}]));
    });
}

#[test]
fn bad_input_retains_prefix_and_bad_arguments_fail_without_report() {
    fixture(b"x\n\xff\n", |run| {
        let r = report(run(&["--literal=x"]), 1, "invalid_utf8", 65536);
        assert_eq!(r["error_line"], 2);
        assert_eq!(r["matches"], json!([{"line":1,"text":"x\n"}]));
        for literal in [
            "--literal=",
            "--literal=x\ny",
            &format!("--literal={}", "x".repeat(4097)),
        ] {
            let out = run(&[literal]);
            assert_eq!(out.status.code(), Some(2));
            assert!(out.stdout.is_empty());
        }
    });
    fixture(b"x\nx abc\n", |run| {
        let r = report(
            run(&["--literal=x", "--max-line-bytes=3"]),
            1,
            "line_limit",
            65536,
        );
        assert_eq!(r["error_line"], 2);
        assert_eq!(r["matches"], json!([{"line":1,"text":"x\n"}]));
    });
}
