#![cfg(unix)]
use serde_json::{json, Value};
use std::{
    fs,
    os::unix::fs::{DirBuilderExt, PermissionsExt},
    path::{Path, PathBuf},
    process::{Command, Output},
};

const BIN: &str = "/opt/试验 praxis-next";
struct Temp(PathBuf);
impl Temp {
    fn new(label: &str) -> Self {
        let path = std::env::temp_dir()
            .canonicalize()
            .unwrap()
            .join(format!("praxis-stage-test-{}-{label}", std::process::id()));
        fs::DirBuilder::new().mode(0o700).create(&path).unwrap();
        Self(path)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        assert!(
            self.0.is_absolute()
                && self
                    .0
                    .file_name()
                    .unwrap()
                    .to_str()
                    .unwrap()
                    .starts_with("praxis-stage-test-")
        );
        fs::remove_dir_all(&self.0).unwrap();
    }
}

fn stage(config: &Path, output: &Path) -> Output {
    stage_with(config, output, &[])
}

fn stage_with(config: &Path, output: &Path, options: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_praxis-next"))
        .arg("client-config-stage")
        .args(options)
        .arg("--config")
        .arg(config)
        .arg("--output")
        .arg(output)
        .args(["--binary", BIN])
        .output()
        .unwrap()
}

#[test]
fn codex_appends_without_reformatting_and_copies_exact_match() {
    let temp = Temp::new("codex-append");
    let source = temp.0.join("source.toml");
    let output = temp.0.join("candidate.toml");
    let copy = temp.0.join("copy.toml");
    let options = ["--client", "codex"];
    let original =
        "# 旧 settings\r\n[mcp_servers.other]\r\ncommand = '/usr/bin/true' # PRIVATE_FIXTURE";
    fs::write(&source, original).unwrap();
    let out = stage_with(&source, &output, &options);
    assert!(out.status.success(), "{out:?}");
    let expected =
        format!("{original}\n[mcp_servers.praxis-next]\ncommand = \"{BIN}\"\nargs = [\"mcp\"]\n");
    assert_eq!(fs::read_to_string(&output).unwrap(), expected);
    assert_eq!(fs::read_to_string(&source).unwrap(), original);
    assert_eq!(
        fs::metadata(&output).unwrap().permissions().mode() & 0o777,
        0o600
    );
    assert_eq!(
        serde_json::from_slice::<Value>(&out.stdout).unwrap(),
        json!({"schema_version":1,"status":"added","bytes_written":expected.len(),"warning":null})
    );
    let out = stage_with(&output, &copy, &options);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(
        serde_json::from_slice::<Value>(&out.stdout).unwrap()["status"],
        "unchanged"
    );
    assert_eq!(fs::read_to_string(&copy).unwrap(), expected);
    assert_eq!(
        stage_with(&source, &output, &options).status.code(),
        Some(2)
    );
    assert_eq!(fs::read_to_string(&output).unwrap(), expected);
}

#[test]
fn codex_refuses_conflict_invalid_toml_sealed_tables_and_size_overflow() {
    let temp = Temp::new("codex-refuse");
    let source = temp.0.join("source.toml");
    let output = temp.0.join("candidate.toml");
    let max = format!("#{}", " ".repeat((1 << 20) - 1));
    for (input, reason) in [
        ("mcp_servers = {}", "cannot append"),
        (
            "[mcp_servers.praxis-next]\ncommand = 'PRIVATE_FIXTURE'",
            "conflicts",
        ),
        (
            "secret = 'PRIVATE_FIXTURE'\nsecret = 'duplicate'",
            "valid TOML",
        ),
        (&max, "staged config exceeds"),
    ] {
        fs::write(&source, input).unwrap();
        let out = stage_with(&source, &output, &["--client", "codex"]);
        assert_eq!(out.status.code(), Some(2), "{out:?}");
        assert!(out.stdout.is_empty());
        let diagnostic = String::from_utf8(out.stderr).unwrap();
        assert!(diagnostic.contains(reason), "{diagnostic}");
        assert!(!diagnostic.contains("PRIVATE_FIXTURE"));
        assert!(!output.exists());
        assert_eq!(fs::read_to_string(&source).unwrap(), input);
    }
}

#[test]
fn inserts_without_reformatting_and_is_idempotent() {
    let temp = Temp::new("insert");
    let config = temp.0.join("source");
    let added = temp.0.join("候选 config");
    let same = temp.0.join("same");
    let member = format!(r#""praxis-next":{{"args":["mcp"],"command":"{BIN}"}}"#);
    // Include an escaped structural key, CRLF, multibyte data, misleading braces
    // inside a string, and exact number spelling that a Value round trip can lose.
    let before = " \r\n{\"mcp\\u0053ervers\": {\"旧\": {\"env\":{\"TOKEN\":\"PRIVATE_FIXTURE }\"},\"n\":1.000e+12} \r\n";
    let after = "},\"custom\":true}\r\n";
    let original = format!("{before}{after}");
    let expected = format!("{before},{member}{after}");
    fs::write(&config, &original).unwrap();
    let out = stage(&config, &added);
    assert!(out.status.success(), "{out:?}");
    assert!(out.stderr.is_empty());
    assert_eq!(
        serde_json::from_slice::<Value>(&out.stdout).unwrap(),
        json!({"schema_version":1,"status":"added","bytes_written":expected.len(),"warning":null})
    );
    assert_eq!(fs::read_to_string(&config).unwrap(), original);
    assert_eq!(fs::read_to_string(&added).unwrap(), expected);
    assert_eq!(
        fs::metadata(&added).unwrap().permissions().mode() & 0o777,
        0o600
    );
    let out = stage(&added, &same);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(
        serde_json::from_slice::<Value>(&out.stdout).unwrap()["status"],
        "unchanged"
    );
    assert_eq!(fs::read(&added).unwrap(), fs::read(&same).unwrap());
    assert_eq!(fs::read_to_string(&config).unwrap(), original);
}

#[test]
fn handles_missing_and_empty_server_map() {
    let temp = Temp::new("empty");
    for (i, input) in ["{}", "{\"untouched\":[1,2]} \n", "{\"mcpServers\":{ \n }}"]
        .into_iter()
        .enumerate()
    {
        let config = temp.0.join("source");
        let candidate = temp.0.join(format!("candidate-{i}"));
        fs::write(&config, input).unwrap();
        let out = stage(&config, &candidate);
        assert!(out.status.success(), "{out:?}");
        let result: Value = serde_json::from_slice(&fs::read(candidate).unwrap()).unwrap();
        assert_eq!(
            result["mcpServers"]["praxis-next"],
            json!({"command":BIN,"args":["mcp"]})
        );
        if i == 1 {
            assert_eq!(result["untouched"], json!([1, 2]));
        }
        assert_eq!(fs::read_to_string(&config).unwrap(), input);
    }
}

#[test]
fn rejects_conflicts_duplicates_budget_and_occupied_output() {
    let temp = Temp::new("reject");
    let config = temp.0.join("source");
    let output = temp.0.join("output");
    let reject = |output: &Path| {
        let out = stage(&config, output);
        assert_eq!(out.status.code(), Some(2), "{out:?}");
        assert!(out.stdout.is_empty());
        assert!(!String::from_utf8_lossy(&out.stderr).contains("PRIVATE_FIXTURE"));
    };
    for input in [
        r#"{"mcpServers":{"praxis-next":{"command":"PRIVATE_FIXTURE"}}}"#,
        r#"{"custom":0,"cu\u0073tom":1}"#,
        r#"{"mcpServers":{"other":0,"other":1}}"#,
        r#"{"mcpServers":false}"#,
        "{ malformed }",
    ] {
        fs::write(&config, input).unwrap();
        reject(&output);
        assert!(!output.exists());
        assert_eq!(fs::read_to_string(&config).unwrap(), input);
    }
    fs::write(&config, format!("{{}}{}", " ".repeat((1 << 20) - 2))).unwrap();
    reject(&output);
    assert!(!output.exists());
    fs::write(&config, "{}").unwrap();
    reject(&config);
    fs::write(&output, "keep").unwrap();
    reject(&output);
    let symlink = temp.0.join("alias");
    std::os::unix::fs::symlink(&output, &symlink).unwrap();
    reject(&symlink);
    let dangling = temp.0.join("dangling");
    let missing = temp.0.join("missing");
    std::os::unix::fs::symlink(&missing, &dangling).unwrap();
    reject(&dangling);
    assert!(!missing.exists());
    assert_eq!(fs::read_to_string(&output).unwrap(), "keep");
    assert_eq!(fs::read_to_string(&config).unwrap(), "{}");
    assert_eq!(fs::read_dir(&temp.0).unwrap().count(), 4);
}

#[test]
fn removes_first_middle_last_and_only_json_member() {
    let temp = Temp::new("remove-json");
    let target =
        format!(r#""praxis\u002dnext":{{"command":"{BIN}","args":["mcp"],"type":"stdio"}}"#);
    let legacy = r#""praxis" : {"env":{"marker": "🔒"}}"#;
    let other = r#""other" : 1.230e+05"#;
    for (i, (entries, expected)) in [
        (
            format!("{target},{legacy},{other}"),
            format!("{legacy},{other}"),
        ),
        (
            format!("{legacy} , {target},{other}"),
            format!("{legacy} ,{other}"),
        ),
        (
            format!("{legacy},{other} , {target}"),
            format!("{legacy},{other} "),
        ),
        (target, String::new()),
    ]
    .into_iter()
    .enumerate()
    {
        let source = temp.0.join(format!("source-{i}"));
        let output = temp.0.join(format!("candidate-{i}"));
        let wrap =
            |entries: &str| format!("{{\"global\":true, \"mcpServers\":{{\r\n {entries}\r\n}}}}\n");
        let original = wrap(&entries);
        fs::write(&source, &original).unwrap();
        let out = stage_with(&source, &output, &["--remove"]);
        assert!(out.status.success(), "{out:?}");
        assert_eq!(
            serde_json::from_slice::<Value>(&out.stdout).unwrap()["status"],
            "removed"
        );
        assert_eq!(fs::read_to_string(&output).unwrap(), wrap(&expected));
        assert_eq!(fs::read_to_string(&source).unwrap(), original);
        assert_eq!(
            fs::metadata(&output).unwrap().permissions().mode() & 0o777,
            0o600
        );
        let out = stage_with(&source, &output, &["--remove"]);
        assert_eq!(out.status.code(), Some(2));
        assert_eq!(fs::read_to_string(&output).unwrap(), wrap(&expected));
    }
}

#[test]
fn codex_removal_round_trips_and_refuses_modified_tables() {
    let temp = Temp::new("remove-codex");
    let source = temp.0.join("source.toml");
    let added = temp.0.join("added.toml");
    let removed = temp.0.join("removed.toml");
    let unchanged = temp.0.join("unchanged.toml");
    let orig = "# private fixture\r\n[mcp_servers.praxis]\r\ncommand = '/legacy'";
    fs::write(&source, orig).unwrap();
    assert!(stage_with(&source, &added, &["--client", "codex"])
        .status
        .success());
    let options = ["--client", "codex", "--remove"];
    let out = stage_with(&added, &removed, &options);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(
        serde_json::from_slice::<Value>(&out.stdout).unwrap()["status"],
        "removed"
    );
    assert_eq!(fs::read_to_string(&removed).unwrap(), orig);
    let out = stage_with(&source, &unchanged, &options);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(
        serde_json::from_slice::<Value>(&out.stdout).unwrap()["status"],
        "unchanged"
    );
    let rejected = temp.0.join("rejected.toml");
    let mut edited = fs::read_to_string(&added).unwrap();
    edited.push_str("# private trailing comment\n");
    fs::write(&added, &edited).unwrap();
    let out = stage_with(&added, &rejected, &options);
    assert_eq!(out.status.code(), Some(2));
    assert!(!rejected.exists());
    assert!(!String::from_utf8_lossy(&out.stderr).contains("private trailing comment"));
}

#[test]
fn removal_refuses_conflicts_and_duplicate_decoded_keys() {
    let temp = Temp::new("remove-ambiguous");
    let source = temp.0.join("source.json");
    let output = temp.0.join("output.json");
    for text in [
        format!(
            r#"{{"mcpServers":{{"praxis-next":{{"command":"{BIN}","args":["mcp"],"env":{{"TOKEN":"secret-fixture"}}}}}}}}"#
        ),
        r#"{"mcpServers":{"praxis-next":{},"praxis\u002dnext":{}}}"#.into(),
        r#"{"other":1,"other":2,"mcpServers":{}}"#.into(),
    ] {
        fs::write(&source, &text).unwrap();
        let out = stage_with(&source, &output, &["--remove"]);
        assert_eq!(out.status.code(), Some(2));
        assert!(out.stdout.is_empty());
        assert!(!String::from_utf8_lossy(&out.stderr).contains("secret-fixture"));
        assert!(!output.exists());
        assert_eq!(fs::read_to_string(&source).unwrap(), text);
    }
}
