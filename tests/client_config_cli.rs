#![cfg(unix)]
use std::process::{Command, Output};

const BIN: &str = "/opt/测试 praxis-next";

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
                    .starts_with("praxis-config-test-")
        );
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn fixture() -> Fixture {
    use std::{ffi::CString, os::unix::ffi::OsStrExt};
    let mut template = CString::new(
        std::env::temp_dir()
            .join("praxis-config-test-XXXXXX")
            .as_os_str()
            .as_bytes(),
    )
    .unwrap()
    .into_bytes_with_nul();
    // mkdtemp creates a private fixture directory atomically.
    assert!(!unsafe { libc::mkdtemp(template.as_mut_ptr().cast()) }.is_null());
    let root =
        std::path::PathBuf::from(std::ffi::OsStr::from_bytes(&template[..template.len() - 1]));
    Fixture(root)
}

#[test]
fn discovery_is_explicit_ordered_and_redacted() {
    use serde_json::{json, Value};
    use std::{fs, os::unix::fs::symlink};
    let fixture = fixture();
    let project = fixture.0.join("project PRIVATE_FIXTURE");
    let codex = fixture.0.join("codex");
    fs::create_dir(&project).unwrap();
    fs::create_dir(&codex).unwrap();
    let claude_config = project.join(".mcp.json");
    let codex_config = codex.join("config.toml");
    let check = |with_codex| {
        let mut args = vec![
            "client-config-discover",
            "--project",
            project.to_str().unwrap(),
            "--binary",
            BIN,
        ];
        if with_codex {
            args.extend(["--codex-home", codex.to_str().unwrap()]);
        }
        let output = cli(&args);
        assert!(output.stderr.is_empty());
        assert!(!String::from_utf8_lossy(&output.stdout).contains("PRIVATE_FIXTURE"));
        (
            output.status.code().unwrap(),
            serde_json::from_slice::<Value>(&output.stdout).unwrap(),
        )
    };
    // Do not search parents or sibling directories unless explicitly requested.
    fs::write(fixture.0.join(".mcp.json"), "PRIVATE_FIXTURE").unwrap();
    fs::write(&codex_config, "PRIVATE_FIXTURE").unwrap();
    assert_eq!(
        check(false),
        (
            0,
            json!({"schema_version":1,"candidates":[
                {"client":"claude-code","filename":".mcp.json","status":"missing"}
            ]})
        )
    );
    let (code, report) = check(true);
    assert_eq!(code, 1);
    assert_eq!(
        report["candidates"][1],
        json!({"client":"codex","filename":"config.toml","status":"unusable"})
    );
    let exact = format!("[mcp_servers.praxis-next]\ncommand = \"{BIN}\"\nargs = [\"mcp\"]\n");
    fs::write(&codex_config, &exact).unwrap();
    symlink(fixture.0.join(".mcp.json"), &claude_config).unwrap();
    let (code, report) = check(true);
    assert_eq!(code, 1);
    assert_eq!(report["candidates"][0]["status"], "unusable");
    assert_eq!(report["candidates"][1]["status"], "already_configured");
    assert_eq!(fs::read_to_string(&codex_config).unwrap(), exact);
    assert!(fs::symlink_metadata(&claude_config).unwrap().is_symlink());
}

#[test]
fn project_preflight_classifies_without_editing_or_echoing() {
    use std::fs;
    let fixture = fixture();
    let config = fixture.0.join(".mcp.json");
    let check = |path: &std::path::Path| {
        cli(&[
            "client-config-check",
            "--config",
            path.to_str().unwrap(),
            "--binary",
            BIN,
        ])
    };
    let exact = format!(r#"{{"command":"{BIN}","args":["mcp"]}}"#);
    for (input, status, code) in [
        (
            r#"{"mcpServers":{"praxis":{"token":"PRIVATE_FIXTURE"}}}"#.into(),
            "available",
            0,
        ),
        (
            format!(r#"{{"mcpServers":{{"praxis-next":{exact}}}}}"#),
            "already_configured",
            0,
        ),
        (
            format!(
                r#"{{"mcpServers":{{"praxis-next":{{"type":"stdio","command":"{BIN}","args":["mcp"]}}}}}}"#
            ),
            "already_configured",
            0,
        ),
        (
            format!(
                r#"{{"mcpServers":{{"praxis-next":{{"command":"{BIN}","args":["mcp"],"env":{{"TOKEN":"PRIVATE_FIXTURE"}}}}}}}}"#
            ),
            "conflict",
            1,
        ),
        (
            format!(r#"{{"mcpServers":{{"praxis-next":["{BIN}",["mcp"]]}}}}"#),
            "conflict",
            1,
        ),
        (
            format!(
                r#"{{"mcpServers":{{"praxis-next":{{"command":"wrong","command":"{BIN}","args":["mcp"]}}}}}}"#
            ),
            "conflict",
            1,
        ),
        (
            r#"{"mcpServers":{"praxis-next":null}}"#.into(),
            "conflict",
            1,
        ),
        (
            r#"{"mcpServers":{"praxis-next":{"type":"http","url":"https://invalid.example"}}}"#
                .into(),
            "conflict",
            1,
        ),
    ] {
        fs::write(&config, &input).unwrap();
        let out = check(&config);
        assert_eq!(out.status.code(), Some(code), "{:?}", out);
        assert!(out.stderr.is_empty());
        assert_eq!(
            serde_json::from_slice::<serde_json::Value>(&out.stdout).unwrap(),
            serde_json::json!({"schema_version":1,"client":"claude-code","server_name":"praxis-next","status":status})
        );
        assert_eq!(fs::read_to_string(&config).unwrap(), input);
    }
    let root = fixture.0.to_str().unwrap();
    let rendered = cli(&[
        "client-config",
        "claude-code",
        "--binary",
        BIN,
        "--root",
        root,
    ]);
    assert!(rendered.status.success());
    fs::write(&config, &rendered.stdout).unwrap();
    let with_root = cli(&[
        "client-config-check",
        "--config",
        config.to_str().unwrap(),
        "--binary",
        BIN,
        "--root",
        root,
    ]);
    assert!(with_root.status.success());
    assert_eq!(
        serde_json::from_slice::<serde_json::Value>(&with_root.stdout).unwrap()["status"],
        "already_configured"
    );
    assert_eq!(check(&config).status.code(), Some(1));
    assert_eq!(fs::read(&config).unwrap(), rendered.stdout);
    let assert_invalid = |path: &std::path::Path| {
        let out = check(path);
        assert_eq!(out.status.code(), Some(2), "{:?}", out);
        assert!(out.stdout.is_empty());
        assert!(!String::from_utf8_lossy(&out.stderr).contains("PRIVATE_FIXTURE"));
    };
    for input in [
        "[]",
        r#"{"mcpServers":[]}"#,
        r#"{"mcpServers":null}"#,
        r#"{"mcpServers":{},"mcpServers":{}}"#,
        r#"{"mcpServers":{"praxis-next":null,"praxis-next":null}}"#,
        r#"{"secret":"PRIVATE_FIXTURE",malformed}"#,
    ] {
        fs::write(&config, input).unwrap();
        assert_invalid(&config);
        assert_eq!(fs::read_to_string(&config).unwrap(), input);
    }
    fs::write(&config, vec![b' '; (1 << 20) + 1]).unwrap();
    assert_invalid(&config);
    fs::write(&config, b"{\"ignored\":\"\xff\"}").unwrap();
    assert_invalid(&config);
    let alias = fixture.0.join("symlink");
    std::os::unix::fs::symlink(&config, &alias).unwrap();
    fs::write(&config, "{}").unwrap();
    assert_invalid(&alias);
    assert_invalid(&fixture.0);
    assert_invalid(&fixture.0.join("missing"));
    assert_invalid(std::path::Path::new("relative.mcp.json"));
}

#[test]
fn codex_preflight_understands_toml_and_reports_only_target_status() {
    use std::fs;
    let fixture = fixture();
    let config = fixture.0.join("config.toml");
    let binary = "/opt/测试 praxis \"next\"\\bin";
    let root = fixture.0.to_str().unwrap();
    let generated = cli(&["client-config", "codex", "--binary", binary, "--root", root]);
    assert!(generated.status.success());
    let snippet = String::from_utf8(generated.stdout).unwrap();
    let check = |input: &str, expected: Option<(&str, i32)>| {
        fs::write(&config, input).unwrap();
        let out = cli(&[
            "client-config-check",
            "--client",
            "codex",
            "--config",
            config.to_str().unwrap(),
            "--binary",
            binary,
            "--root",
            root,
        ]);
        assert_eq!(fs::read_to_string(&config).unwrap(), input);
        assert!(!String::from_utf8_lossy(&out.stderr).contains("PRIVATE_FIXTURE"));
        if let Some((status, code)) = expected {
            assert_eq!(out.status.code(), Some(code), "{out:?}");
            assert!(out.stderr.is_empty());
            assert_eq!(
                serde_json::from_slice::<serde_json::Value>(&out.stdout).unwrap(),
                serde_json::json!({"schema_version":1,"client":"codex","server_name":"praxis-next","status":status})
            );
        } else {
            assert_eq!(out.status.code(), Some(2), "{out:?}");
            assert!(out.stdout.is_empty());
        }
    };
    check("", Some(("available", 0)));
    check(
        "[mcp_servers.other.env]\nTOKEN = 'PRIVATE_FIXTURE'\n",
        Some(("available", 0)),
    );
    check(&snippet, Some(("already_configured", 0)));
    check(
        &snippet.replace(".praxis-next]", ".\"praxis\\u002Dnext\"]"),
        Some(("already_configured", 0)),
    );
    check(&format!("{snippet}enabled = true\n"), Some(("conflict", 1)));
    check(
        &format!("{snippet}[mcp_servers.praxis-next.env]\nTOKEN = 'PRIVATE_FIXTURE'\n"),
        Some(("conflict", 1)),
    );
    check(&snippet.replace("--root", "--other"), Some(("conflict", 1)));
    check(
        "mcp_servers = { praxis-next = false }",
        Some(("conflict", 1)),
    );
    check(
        "[mcp_servers.praxis-next]\nurl = 'https://example.invalid'",
        Some(("conflict", 1)),
    );
    check("mcp_servers = 'PRIVATE_FIXTURE'", None);
    check("secret = 'PRIVATE_FIXTURE'\n[mcp_servers.praxis-next", None);
    check(
        "[mcp_servers]\npraxis-next = 1\n\"praxis\\u002Dnext\" = 2",
        None,
    );
    check(&format!("{snippet}args = ['PRIVATE_FIXTURE']\n"), None);
}

fn cli(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_praxis-next"))
        .args(args)
        .output()
        .expect("run preview CLI")
}

#[test]
fn emits_standalone_json_without_probing_paths() {
    let binary = "/no-such-praxis-directory/试验 build";
    let root = "/no-such-praxis-directory/agent workspace";
    let out = cli(&[
        "client-config",
        "claude-code",
        "--binary",
        binary,
        "--root",
        root,
    ]);
    assert!(out.status.success());
    assert!(out.stderr.is_empty());
    assert!(out.stdout.ends_with(b"\n"));
    assert_eq!(
        serde_json::from_slice::<serde_json::Value>(&out.stdout).unwrap(),
        serde_json::json!({"mcpServers":{"praxis-next":{"command":binary,"args":["mcp","--root",root]}}})
    );
}

#[test]
fn emits_standalone_toml_with_default_root() {
    let out = cli(&["client-config", "codex", "--binary", "/opt/praxis-next"]);
    assert!(out.status.success());
    assert!(out.stderr.is_empty());
    assert_eq!(
        out.stdout,
        b"[mcp_servers.praxis-next]\ncommand = \"/opt/praxis-next\"\nargs = [\"mcp\"]\n"
    );
}

#[test]
fn invalid_input_has_no_config_on_stdout() {
    for args in [
        ["client-config", "codex", "--binary", "relative"],
        [
            "client-config",
            "claude-code",
            "--binary",
            "/${HOME}/praxis-next",
        ],
        [
            "client-config",
            "other-client",
            "--binary",
            "/opt/praxis-next",
        ],
    ] {
        let out = cli(&args);
        assert_eq!(out.status.code(), Some(2));
        assert!(out.stdout.is_empty());
        assert!(!out.stderr.is_empty());
    }
}
