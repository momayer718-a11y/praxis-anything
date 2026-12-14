//! Public, credential-free black-box coverage for the independent preview.
#![cfg(unix)]
use serde_json::Value;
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
        let p = std::env::temp_dir().join(format!(
            "praxis-public-test-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&p).unwrap();
        Self(p)
    }
    fn cli(&self, args: &[&str]) -> Output {
        Command::new(env!("CARGO_BIN_EXE_praxis-next"))
            .current_dir(&self.0)
            .args(args)
            .output()
            .unwrap()
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        // Only this exclusively created, absolute fixture directory is removed.
        assert!(self.0.is_absolute());
        assert!(self
            .0
            .file_name()
            .unwrap()
            .to_string_lossy()
            .starts_with("praxis-public-test-"));
        let _ = fs::remove_dir_all(&self.0);
    }
}
#[test]
fn jsonl_match_is_typed_and_applies_before_projection_and_record_limit() {
    let f = Fixture::new();
    fs::write(
        f.0.join("events.jsonl"),
        concat!(
            "{\"a/b\":\"-2\"}\n",
            "{\"a/b\":-2,\"out\":\"汉字\"}\n",
            "{\"a/b\":null,\"out\":false}\n",
            "{\"out\":true}\n",
            "{\"a/b\":null,\"out\":3}\n",
        ),
    )
    .unwrap();
    let select = f.cli(&[
        "jsonl",
        "select",
        "events.jsonl",
        "--match-pointer",
        "/a~1b",
        "--match-json",
        "-2",
        "--pointer",
        "/out",
    ]);
    assert!(select.status.success(), "{:?}", select.stderr);
    let report = json(&select);
    assert_eq!(
        report["records"],
        serde_json::json!([{"line":2,"value":"汉字"}])
    );
    assert_eq!(report["records_scanned"], 5);
    assert_eq!(report["output_bytes"], select.stdout.len());

    let mut args = vec![
        "jsonl",
        "count",
        "events.jsonl",
        "--match-pointer",
        "/a~1b",
        "--match-json",
        "null",
    ];
    let count = f.cli(&args);
    assert!(count.status.success());
    assert_eq!(json(&count)["records_matched"], 2);
    assert_eq!(json(&count)["records"], serde_json::json!([]));
    args.extend(["--limit", "1"]);
    let limited = f.cli(&args);
    assert_eq!(limited.status.code(), Some(3));
    assert_eq!(json(&limited)["stop_reason"], "record_limit");
    assert_eq!(json(&limited)["records_scanned"], 3);

    fs::write(f.0.join("bad.jsonl"), b"1\n{bad}\n").unwrap();
    let malformed = f.cli(&[
        "jsonl",
        "count",
        "bad.jsonl",
        "--match-pointer",
        "",
        "--match-json",
        "1",
    ]);
    assert_eq!(malformed.status.code(), Some(1));
    assert_eq!(json(&malformed)["records_matched"], 1);
    assert_eq!(json(&malformed)["error"]["line"], 2);
}

#[test]
fn jsonl_match_rejects_incomplete_or_invalid_options() {
    let f = Fixture::new();
    fs::write(f.0.join("events.jsonl"), b"null\n").unwrap();
    let oversized = format!("\"{}\"", "a".repeat(16383));
    for (operation, options) in [
        ("count", &["--match-pointer", ""][..]),
        ("count", &["--match-json", "0"]),
        ("count", &["--match-pointer", "/~2", "--match-json", "0"]),
        ("count", &["--match-pointer", "", "--match-json", "0 1"]),
        (
            "count",
            &["--match-pointer", "", "--match-json", &oversized],
        ),
        ("count", &["--pointer", ""]),
        ("validate", &["--match-pointer", "", "--match-json", "null"]),
    ] {
        let out = f.cli(&[&["jsonl", operation, "events.jsonl"][..], options].concat());
        assert_eq!(
            out.status.code(),
            Some(2),
            "{operation} {:?}",
            &options[..1]
        );
        assert!(out.stdout.is_empty());
    }
}

#[test]
fn slice_line_selector_preserves_reports_and_refuses_ambiguous_input() {
    let f = Fixture::new();
    fs::write(f.0.join("a:1.txt"), "zero\r\n一\n二\nthree").unwrap();
    let base = ["slice", "a:1.txt"];
    for (selector, start, end) in [("2", "2", "2"), ("02:3", "2", "3"), ("6:8", "6", "8")] {
        let short = f.cli(&[&base[..], &["--lines", selector]].concat());
        let long = f.cli(&[&base[..], &["--start-line", start, "--end-line", end]].concat());
        assert!(short.status.success(), "{:?}", short.stderr);
        assert_eq!(short.status.code(), long.status.code());
        assert_eq!(short.stdout, long.stdout);
    }
    for flag in ["--start-line", "--end-line"] {
        let out = f.cli(&[&base[..], &["--lines", "2", flag, "2"]].concat());
        assert_eq!(out.status.code(), Some(2));
        assert!(out.stdout.is_empty());
    }
    for value in [
        "",
        "0",
        "2:0",
        "3:2",
        ":2",
        "2:",
        "1:2:3",
        " 2",
        "+2",
        "２",
        "99999999999999999999999",
    ] {
        let out = f.cli(&[&base[..], &["--lines", value]].concat());
        assert_eq!(out.status.code(), Some(2), "{value:?}");
        assert!(out.stdout.is_empty());
    }
    let short = f.cli(&[&base[..], &["--lines", "2:3", "--max-scan-bytes", "6"]].concat());
    let long = f.cli(
        &[
            &base[..],
            &[
                "--start-line",
                "2",
                "--end-line",
                "3",
                "--max-scan-bytes",
                "6",
            ],
        ]
        .concat(),
    );
    assert_eq!(short.status.code(), Some(3));
    assert_eq!(short.status.code(), long.status.code());
    assert_eq!(short.stdout, long.stdout);
}

#[test]
fn digest_reports_bounded_markdown_structure_and_prefix_errors() {
    let f = Fixture::new();
    let fixture = "# Start\r\n~~~md\n## Hidden\n~~~~\n## 下一步 ###";
    fs::write(f.0.join("notes.txt"), fixture).unwrap();
    let out = f.cli(&["digest", "notes.txt"]);
    assert!(out.status.success(), "{:?}", out.stderr);
    let value = json(&out);
    assert_eq!(value["format"], "markdown");
    assert_eq!(
        value["headings"],
        serde_json::json!([
            {"line":1,"level":1,"title":"Start"}, {"line":5,"level":2,"title":"下一步"}
        ])
    );
    assert_eq!(value["output_bytes"], out.stdout.len());
    let limited = f.cli(&["digest", "notes.txt", "--max-scan-bytes", "9"]);
    assert_eq!(limited.status.code(), Some(3));
    assert_eq!(json(&limited)["stop_reason"], "scan_limit");
    assert_eq!(json(&limited)["headings"].as_array().unwrap().len(), 1);
    let tiny = f.cli(&["digest", "notes.txt", "--max-output-bytes", "512"]);
    assert_eq!(tiny.status.code(), Some(3));
    assert!(tiny.stdout.len() <= 512);
    assert_eq!(json(&tiny)["stop_reason"], "output_limit");
    fs::write(f.0.join("bad.md"), b"# Good\n\xff\n").unwrap();
    let bad = f.cli(&["digest", "bad.md"]);
    assert_eq!(bad.status.code(), Some(1));
    assert_eq!(json(&bad)["error_line"], 2);
    assert_eq!(json(&bad)["headings"][0]["title"], "Good");
    let missing = f.cli(&["digest", "missing"]);
    assert_eq!(missing.status.code(), Some(2));
    assert!(missing.stdout.is_empty());
}
#[test]
fn hash_matches_native_and_refuses_partial() {
    let f = Fixture::new();
    fs::write(f.0.join("data"), b"abc\0\xff\n").unwrap();
    let out = f.cli(&["hash", "data", "--max-bytes", "6"]);
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    let native = Command::new("/usr/bin/shasum")
        .args(["-a", "256", "data"])
        .current_dir(&f.0)
        .output()
        .unwrap();
    assert!(native.status.success());
    assert_eq!(
        json(&out)["sha256"],
        String::from_utf8(native.stdout)
            .unwrap()
            .split_whitespace()
            .next()
            .unwrap()
    );
    assert_eq!(json(&out)["bytes_hashed"], 6);
    let short = f.cli(&["hash", "data", "--max-bytes", "5"]);
    assert!(!short.status.success());
    assert!(short.stdout.is_empty());
}
fn run_batch(f: &Fixture, jobs: Value) -> Output {
    use std::io::Write;
    use std::process::Stdio;
    let mut child = Command::new(env!("CARGO_BIN_EXE_praxis-next"))
        .current_dir(&f.0)
        .arg("batch")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(serde_json::to_string(&jobs).unwrap().as_bytes())
        .unwrap();
    child.wait_with_output().unwrap()
}
#[test]
fn batch_input_is_data_and_preserves_newlines() {
    let f = Fixture::new();
    let o = run_batch(
        &f,
        serde_json::json!([
            {"id":"consumer","run":{"cmd":"printf '%s' \"$PRAXIS_INPUT_DATA\""},"inputs":{"PRAXIS_INPUT_DATA":{"job":"producer","stream":"stdout"}}},
            {"id":"producer","run":{"cmd":"printf '%s\\n\\n' '$(touch forbidden);*'"}}
        ]),
    );
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    let v = json(&o);
    assert_eq!(v[0]["result"]["stdout"]["text"], "$(touch forbidden);*\n\n");
    assert!(!f.0.join("forbidden").exists());
}
#[test]
fn batch_file_input_preserves_nul_and_is_removed_after_use() {
    let f = Fixture::new();
    let o = run_batch(
        &f,
        serde_json::json!([
            {"id":"consumer","run":{"cmd":"printf '%s' \"$PRAXIS_INPUT_DATA\" > binding-path; /bin/cat \"$PRAXIS_INPUT_DATA\""},"inputs":{"PRAXIS_INPUT_DATA":{"job":"producer","stream":"stderr","mode":"file"}}},
            {"id":"producer","run":{"cmd":"printf 'hello\\000world\\n\\n' >&2"}}
        ]),
    );
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    let v = json(&o);
    assert_eq!(v[0]["result"]["exit_code"], 0);
    assert_eq!(v[0]["result"]["stdout"]["text"], "hello\0world\n\n");
    let path = PathBuf::from(fs::read_to_string(f.0.join("binding-path")).unwrap());
    assert!(path.is_absolute());
    assert!(!path.exists());
    assert!(!path.parent().unwrap().exists());
}
#[test]
fn batch_input_cycle_has_no_side_effects() {
    let f = Fixture::new();
    let o = run_batch(
        &f,
        serde_json::json!([
            {"id":"a","run":{"cmd":"touch forbidden"},"inputs":{"PRAXIS_INPUT_DATA":{"job":"b","stream":"stdout"}}},
            {"id":"b","run":{"cmd":"true"},"after":["a"]}
        ]),
    );
    assert!(!o.status.success());
    assert!(!f.0.join("forbidden").exists());
}
fn json(o: &Output) -> Value {
    serde_json::from_slice(&o.stdout).unwrap()
}
#[test]
fn structured_run_preserves_streams_and_status() {
    let f = Fixture::new();
    let o = f.cli(&["run", "printf hello; printf error >&2; exit 7", "--json"]);
    assert_eq!(o.status.code(), Some(7));
    let v = json(&o);
    assert_eq!(v["stdout"]["text"], "hello");
    assert_eq!(v["stderr"]["text"], "error");
    assert_eq!(v["exit_code"], 7);
}
#[test]
fn zero_timeout_does_not_execute() {
    let f = Fixture::new();
    let o = f.cli(&["run", "touch forbidden", "--timeout-ms", "0", "--json"]);
    assert!(!o.status.success());
    assert!(!f.0.join("forbidden").exists());
    assert_eq!(json(&o)["outcome"], "timed_out");
}
#[test]
fn capture_budget_is_explicit() {
    let f = Fixture::new();
    let o = f.cli(&["run", "printf abcdef", "--max-output-bytes", "2", "--json"]);
    assert!(o.status.success());
    let v = json(&o);
    assert_eq!(v["stdout"]["text"], "ab");
    assert_eq!(v["stdout"]["total_bytes"], 6);
    assert_eq!(v["stdout"]["truncated"], true);
}
#[test]
fn write_is_no_clobber_until_explicitly_requested() {
    let f = Fixture::new();
    assert!(f
        .cli(&["write", "a.txt", "--content", "first"])
        .status
        .success());
    assert!(!f
        .cli(&["write", "a.txt", "--content", "second"])
        .status
        .success());
    assert_eq!(fs::read_to_string(f.0.join("a.txt")).unwrap(), "first");
    assert!(f
        .cli(&["write", "a.txt", "--content", "second", "--overwrite"])
        .status
        .success());
    assert_eq!(fs::read_to_string(f.0.join("a.txt")).unwrap(), "second");
}
#[test]
fn write_stdin_preserves_raw_bytes_and_requires_exactly_one_input_source() {
    use std::io::Write;
    use std::process::Stdio;
    let f = Fixture::new();
    let bytes = b"\0\xff\r\n$(touch forbidden)";
    let mut child = Command::new(env!("CARGO_BIN_EXE_praxis-next"))
        .current_dir(&f.0)
        .args(["write", "out", "--stdin"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(bytes).unwrap();
    let out = child.wait_with_output().unwrap();
    assert!(out.status.success());
    assert_eq!(fs::read(f.0.join("out")).unwrap(), bytes);
    assert!(!f.0.join("forbidden").exists());
    assert_eq!(f.cli(&["write", "out", "--stdin"]).status.code(), Some(2));
    assert_eq!(fs::read(f.0.join("out")).unwrap(), bytes);
    assert!(f.cli(&["write", "empty", "--stdin"]).status.success());
    assert!(fs::read(f.0.join("empty")).unwrap().is_empty());
    for args in [
        &["write", "bad"][..],
        &["write", "bad", "--stdin", "--content", "x"][..],
    ] {
        assert_eq!(f.cli(args).status.code(), Some(2));
        assert!(!f.0.join("bad").exists());
    }
}

#[test]
fn write_stdin_limit_is_exact_and_oversize_does_not_overwrite() {
    use std::process::Stdio;
    let f = Fixture::new();
    let limit = praxis::atomic::MAX_BYTES as u64;
    let invoke = |size| {
        let input = fs::File::create(f.0.join("input")).unwrap();
        input.set_len(size).unwrap();
        drop(input);
        Command::new(env!("CARGO_BIN_EXE_praxis-next"))
            .current_dir(&f.0)
            .args(["write", "out", "--stdin", "--overwrite"])
            .stdin(Stdio::from(fs::File::open(f.0.join("input")).unwrap()))
            .output()
            .unwrap()
    };
    assert!(invoke(limit).status.success());
    assert_eq!(fs::metadata(f.0.join("out")).unwrap().len(), limit);
    fs::write(f.0.join("out"), b"keep").unwrap();
    let rejected = invoke(limit + 1);
    assert_eq!(rejected.status.code(), Some(2));
    assert!(rejected.stdout.is_empty());
    assert!(String::from_utf8_lossy(&rejected.stderr).contains("exceeds 16 MiB"));
    assert_eq!(fs::read(f.0.join("out")).unwrap(), b"keep");
}

#[test]
fn write_stdin_termination_before_eof_does_not_publish() {
    use std::io::Write;
    use std::process::Stdio;
    use std::time::{Duration, Instant};
    let f = Fixture::new();
    fs::write(f.0.join("out"), b"keep").unwrap();
    let mut child = Command::new(env!("CARGO_BIN_EXE_praxis-next"))
        .current_dir(&f.0)
        .args(["write", "out", "--stdin", "--overwrite"])
        .stdin(Stdio::piped())
        .spawn()
        .unwrap();
    let mut stdin = child.stdin.take().unwrap();
    // Larger than the stdio pipe buffer on the tested platforms: returning
    // means the child has begun reading and installed its signal handlers.
    stdin.write_all(&vec![b'x'; 2 * 1024 * 1024]).unwrap();
    assert_eq!(
        unsafe { libc::kill(child.id() as libc::pid_t, libc::SIGTERM) },
        0
    );
    let deadline = Instant::now() + Duration::from_secs(5);
    let status = loop {
        if let Some(status) = child.try_wait().unwrap() {
            break status;
        }
        if Instant::now() >= deadline {
            child.kill().unwrap();
            child.wait().unwrap();
            panic!("write did not terminate while stdin was open");
        }
        std::thread::sleep(Duration::from_millis(10));
    };
    drop(stdin);
    assert_eq!(status.code(), Some(143));
    assert_eq!(fs::read(f.0.join("out")).unwrap(), b"keep");
}

#[test]
fn slice_reports_inclusive_unicode_lines() {
    let f = Fixture::new();
    fs::write(f.0.join("a.txt"), "one\n中文\nthree\n").unwrap();
    let o = f.cli(&["slice", "a.txt", "--start-line", "2", "--end-line", "2"]);
    assert!(o.status.success());
    let v = json(&o);
    assert_eq!(v["lines"][0]["text"], "中文");
    assert_eq!(v["lines"].as_array().unwrap().len(), 1);
}
#[test]
fn outline_is_explicitly_heuristic() {
    let f = Fixture::new();
    fs::write(f.0.join("a.py"), "# def fake():\ndef real():\n    pass\n").unwrap();
    let o = f.cli(&["outline", "a.py", "--language", "python"]);
    assert!(o.status.success());
    let v = json(&o);
    assert_eq!(v["heuristic"], true);
    assert_eq!(v["symbols"].as_array().unwrap().len(), 1);
    assert_eq!(v["symbols"][0]["name"], "real");
}
