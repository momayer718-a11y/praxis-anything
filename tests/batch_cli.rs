//! Black-box checks for the CLI batch adapter, independent of the MCP surface.
#![cfg(unix)]

use serde_json::{json, Value};
use std::io::Write;
use std::process::{Command, Output, Stdio};

fn cli(args: &[&str], input: Option<Value>) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_praxis-next"))
        .current_dir(env!("CARGO_MANIFEST_DIR"))
        .arg("batch")
        .args(args)
        .stdin(if input.is_some() {
            Stdio::piped()
        } else {
            Stdio::null()
        })
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    if let Some(input) = input {
        child
            .stdin
            .take()
            .unwrap()
            .write_all(input.to_string().as_bytes())
            .unwrap();
    }
    child.wait_with_output().unwrap()
}

fn results(out: Output, code: i32) -> Vec<Value> {
    assert_eq!(out.status.code(), Some(code), "{out:?}");
    assert!(out.stderr.is_empty());
    serde_json::from_slice(&out.stdout).unwrap()
}

#[test]
fn positional_commands_preserve_argument_and_result_order() {
    let r = results(
        cli(
            &[
                "--cwd",
                "src",
                "--max-concurrency",
                "2",
                "printf '%s' 'quoted; value'",
                "printf '%s' \"${PWD##*/}\"; exit 7",
            ],
            None,
        ),
        1,
    );
    assert_eq!(r.len(), 2);
    assert_eq!(r[0]["id"], "job-1");
    assert_eq!(r[0]["result"]["stdout"]["text"], "quoted; value");
    assert_eq!(r[1]["id"], "job-2");
    assert_eq!(r[1]["result"]["stdout"]["text"], "src");
    assert_eq!(r[1]["result"]["exit_code"], 7);
}

#[test]
fn mixed_input_uses_defaults_overrides_and_forward_dependencies() {
    let r = results(
        cli(
            &["--stdin", "--cwd", "src", "--timeout-ms", "100"],
            Some(json!([
                {"id":"consumer", "run":{"cmd":"printf '%s' \"$PRAXIS_INPUT_NAME\"", "timeout_ms":3000}, "inputs":{"PRAXIS_INPUT_NAME":{"job":"job-3", "stream":"stdout"}}},
                "exec /bin/sleep 5",
                {"cmd":"printf '%s' \"${PWD##*/}\"", "cwd":"docs", "timeout_ms":3000}
            ])),
        ),
        1,
    );
    assert_eq!(r[0]["result"]["stdout"]["text"], "docs");
    assert_eq!(r[1]["result"]["outcome"], "timed_out");
    assert_eq!(r[2]["id"], "job-3");
    assert_eq!(r[2]["result"]["stdout"]["text"], "docs");
}

#[test]
fn malformed_late_entries_and_id_collisions_reject_before_execution() {
    // Use a unique, exclusively created fixture, and check that a first job
    // could not alter it when validation of a later entry fails.
    use std::os::unix::ffi::{OsStrExt, OsStringExt};
    let mut name = std::env::temp_dir()
        .join("praxis-batch-test.XXXXXXXX")
        .as_os_str()
        .as_bytes()
        .to_vec();
    name.push(0);
    let fd = unsafe { libc::mkstemp(name.as_mut_ptr().cast()) };
    assert!(fd >= 0);
    unsafe { libc::close(fd) };
    name.pop();
    let path = std::path::PathBuf::from(std::ffi::OsString::from_vec(name));
    struct Fixture(std::path::PathBuf);
    impl Drop for Fixture {
        fn drop(&mut self) {
            assert!(
                self.0.is_absolute()
                    && self
                        .0
                        .file_name()
                        .unwrap()
                        .to_string_lossy()
                        .starts_with("praxis-batch-test.")
            );
            let _ = std::fs::remove_file(&self.0);
        }
    }
    let fixture = Fixture(path);
    let marker = format!(
        "printf should-not-run > '{}'",
        fixture.0.to_str().unwrap().replace('\'', "'\\''")
    );
    for invalid in [
        json!({"id":"job-1","run":{"cmd":"true"}}),
        json!({"cmd":"true", "timeot_ms":10}),
        json!({"cmd":"true", "cwd":"../"}),
    ] {
        let out = cli(&[], Some(json!([marker, invalid])));
        assert_eq!(out.status.code(), Some(2), "{out:?}");
        assert!(out.stdout.is_empty());
        assert_eq!(std::fs::metadata(&fixture.0).unwrap().len(), 0);
    }
    let out = cli(&["--stdin", "true"], None);
    assert_eq!(out.status.code(), Some(2));
    assert!(out.stdout.is_empty());
}
