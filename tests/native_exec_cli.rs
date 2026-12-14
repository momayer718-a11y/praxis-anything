//! The native entry replaces Praxis rather than supervising a child shell.
#![cfg(unix)]

use std::io::{BufRead, BufReader, Write};
use std::os::unix::process::ExitStatusExt;
use std::process::{Command, Stdio};

fn praxis() -> Command {
    Command::new(env!("CARGO_BIN_EXE_praxis-next"))
}

#[test]
fn exec_replaces_the_process_and_streams_before_stdin_eof() {
    let mut child = praxis()
        .args([
            "exec",
            "printf '%s\\n' \"$$\"; IFS= read -r line; printf '%s\\n' \"$line\"; exit 7",
        ])
        .env_remove("BASH_ENV")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let expected = format!("{}\n", child.id());
    let (send, receive) = std::sync::mpsc::channel();
    let mut stdout = BufReader::new(child.stdout.take().unwrap());
    let reader = std::thread::spawn(move || {
        let mut line = String::new();
        stdout.read_line(&mut line).unwrap();
        let _ = send.send(line);
        stdout
    });
    let readiness = receive.recv_timeout(std::time::Duration::from_secs(5));
    if readiness.as_ref().ok() != Some(&expected) {
        let _ = child.kill();
        child.wait().unwrap();
        panic!("expected Bash to publish the original PID: {readiness:?}");
    }
    let mut stdin = child.stdin.take().unwrap();
    stdin.write_all(b"from stdin\n").unwrap();
    drop(stdin);
    let mut stdout = reader.join().unwrap();
    let mut response = String::new();
    stdout.read_line(&mut response).unwrap();
    assert_eq!(response, "from stdin\n");
    assert_eq!(child.wait().unwrap().code(), Some(7));
}

#[test]
fn exec_matches_bash_cwd_environment_output_and_signal_status() {
    let command =
        r#"printf '%s\n%s\n' "$PWD" "$PRAXIS_TEST_MARKER"; printf '\377\000' >&2; kill -TERM "$$""#;
    let cwd = std::env::temp_dir().canonicalize().unwrap();
    let run = |mut command_line: Command| {
        command_line
            .arg(command)
            .current_dir(&cwd)
            .env_remove("BASH_ENV")
            .env("PRAXIS_TEST_MARKER", "inherited")
            .output()
            .unwrap()
    };
    let mut bash = Command::new("/bin/bash");
    bash.args(["--noprofile", "--norc", "-c"]);
    let mut native = praxis();
    native.arg("exec");
    let expected = run(bash);
    let actual = run(native);
    assert_eq!(actual.status.signal(), Some(libc::SIGTERM));
    assert_eq!(actual.status, expected.status);
    assert_eq!(actual.stdout, expected.stdout);
    assert_eq!(actual.stderr, b"\xff\x00");
    assert_eq!(actual.stderr, expected.stderr);
}

#[test]
fn exec_does_not_accept_supervisor_flags() {
    let out = praxis().args(["exec", "--json", "true"]).output().unwrap();
    assert_eq!(out.status.code(), Some(2));
    assert!(out.stdout.is_empty());
}
