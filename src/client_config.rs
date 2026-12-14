//! Stdio launch snippets, non-destructive preflight, and create-only staging.
use clap::ValueEnum;
use std::path::Path;

/// Bounded inspection of explicitly selected Claude Code or Codex configuration.
#[cfg(unix)]
pub mod preflight {
    use super::{launch, literal_path, FileClient as Client, SERVER_NAME};
    use serde::{de, Deserialize, Deserializer, Serialize};
    use serde_json::value::RawValue;
    use std::{
        borrow::Cow,
        collections::HashSet,
        fmt,
        fs::OpenOptions,
        io::Read,
        marker::PhantomData,
        os::unix::fs::{MetadataExt, OpenOptionsExt},
        path::Path,
    };

    pub const MAX_CONFIG_BYTES: u64 = 1 << 20;

    #[derive(Debug, PartialEq, Eq, Serialize)]
    #[serde(rename_all = "snake_case")]
    pub enum Status {
        Available,
        AlreadyConfigured,
        Conflict,
    }

    #[derive(Debug, Serialize)]
    pub struct Report {
        pub schema_version: u32,
        pub client: &'static str,
        pub server_name: &'static str,
        pub status: Status,
    }

    #[derive(Deserialize)]
    struct Config {
        #[serde(rename = "mcpServers", default)]
        servers: Object<Servers>,
    }

    #[derive(Default, Deserialize)]
    struct Servers {
        #[serde(rename = "praxis-next", default)]
        preview: Entry,
    }

    // Derived structs also accept positional arrays. Require a map on the wire.
    #[derive(Default)]
    struct Object<T>(T);

    impl<'de, T: Deserialize<'de>> Deserialize<'de> for Object<T> {
        fn deserialize<D: Deserializer<'de>>(input: D) -> Result<Self, D::Error> {
            struct OnlyMap<T>(PhantomData<T>);
            impl<'de, T: Deserialize<'de>> de::Visitor<'de> for OnlyMap<T> {
                type Value = Object<T>;
                fn expecting(&self, fmt: &mut fmt::Formatter<'_>) -> fmt::Result {
                    fmt.write_str("a JSON object")
                }
                fn visit_map<A: de::MapAccess<'de>>(self, map: A) -> Result<Self::Value, A::Error> {
                    T::deserialize(de::value::MapAccessDeserializer::new(map)).map(Object)
                }
            }
            input.deserialize_map(OnlyMap(PhantomData))
        }
    }

    #[derive(Default, Deserialize)]
    #[serde(untagged)]
    enum Entry {
        Stdio(Object<Stdio>),
        Other(de::IgnoredAny),
        #[default]
        #[serde(skip)]
        Missing,
    }

    #[derive(Deserialize)]
    #[serde(deny_unknown_fields)]
    struct Stdio {
        command: String,
        args: Vec<String>,
        #[serde(rename = "type", default = "stdio_type")]
        transport: String,
    }

    fn stdio_type() -> String {
        "stdio".into()
    }

    fn read_config(config: &Path) -> Result<String, String> {
        literal_path(config, "config")?;
        let mut file = OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
            .open(config)
            .map_err(|_| "cannot open config; expected an existing regular file, not a symlink")?;
        let metadata = file.metadata().map_err(|_| "cannot inspect config")?;
        if !metadata.is_file() {
            return Err("config must be a regular file".into());
        }
        if metadata.len() > MAX_CONFIG_BYTES {
            return Err("config exceeds 1048576 bytes".into());
        }
        let mut bytes = Vec::new();
        (&mut file)
            .take(MAX_CONFIG_BYTES + 1)
            .read_to_end(&mut bytes)
            .map_err(|_| "cannot read config")?;
        if bytes.len() as u64 > MAX_CONFIG_BYTES {
            return Err("config exceeds 1048576 bytes".into());
        }
        let after = file.metadata().map_err(|_| "cannot inspect config")?;
        let stamp = |m: &std::fs::Metadata| {
            (
                m.len(),
                m.mtime(),
                m.mtime_nsec(),
                m.ctime(),
                m.ctime_nsec(),
            )
        };
        if stamp(&metadata) != stamp(&after) || after.len() != bytes.len() as u64 {
            return Err("config changed during read".into());
        }
        String::from_utf8(bytes).map_err(|_| "config must be valid UTF-8".into())
    }

    fn classify(text: &str, command: &str, args: &[&str]) -> Result<Status, String> {
        let Object(parsed): Object<Config> = serde_json::from_str(text)
            .map_err(|_| "config must be a JSON object with an unambiguous mcpServers object")?;
        let Object(servers) = parsed.servers;
        let status = match servers.preview {
            Entry::Missing => Status::Available,
            Entry::Stdio(Object(entry))
                if entry.transport == "stdio" && entry.command == command && entry.args == args =>
            {
                Status::AlreadyConfigured
            }
            _ => Status::Conflict,
        };
        Ok(status)
    }

    fn classify_codex(text: &str, command: &str, args: &[&str]) -> Result<Status, String> {
        let parsed: toml::Table =
            toml::from_str(text).map_err(|_| "config must be valid TOML with unambiguous keys")?;
        let Some(servers) = parsed.get("mcp_servers") else {
            return Ok(Status::Available);
        };
        let servers = servers
            .as_table()
            .ok_or("mcp_servers must be a TOML table")?;
        let Some(entry) = servers.get(SERVER_NAME) else {
            return Ok(Status::Available);
        };
        let exact = entry.as_table().is_some_and(|entry| {
            entry.len() == 2
                && entry.get("command").and_then(toml::Value::as_str) == Some(command)
                && entry
                    .get("args")
                    .and_then(toml::Value::as_array)
                    .is_some_and(|actual| {
                        actual.len() == args.len()
                            && actual
                                .iter()
                                .zip(args)
                                .all(|(value, arg)| value.as_str() == Some(*arg))
                    })
        });
        Ok(if exact {
            Status::AlreadyConfigured
        } else {
            Status::Conflict
        })
    }

    /// Inspect a Claude Code project file without editing or launching it.
    pub fn inspect(config: &Path, binary: &Path, root: Option<&Path>) -> Result<Report, String> {
        inspect_client(Client::ClaudeCode, config, binary, root)
    }

    /// Inspect without editing, launching or echoing existing configuration values.
    pub fn inspect_client(
        client: Client,
        config: &Path,
        binary: &Path,
        root: Option<&Path>,
    ) -> Result<Report, String> {
        let (command, args) = launch(client.into(), binary, root)?;
        let (client, status) = match client {
            Client::ClaudeCode => (
                "claude-code",
                classify(&read_config(config)?, command, &args)?,
            ),
            Client::Codex => (
                "codex",
                classify_codex(&read_config(config)?, command, &args)?,
            ),
        };
        Ok(Report {
            schema_version: 1,
            client,
            server_name: SERVER_NAME,
            status,
        })
    }

    #[derive(Serialize)]
    #[serde(rename_all = "snake_case")]
    pub enum CandidateStatus {
        Missing,
        Unusable,
        Available,
        AlreadyConfigured,
        Conflict,
    }

    #[derive(Serialize)]
    pub struct Candidate {
        client: &'static str,
        filename: &'static str,
        status: CandidateStatus,
    }

    impl Candidate {
        pub fn needs_attention(&self) -> bool {
            matches!(
                self.status,
                CandidateStatus::Conflict | CandidateStatus::Unusable
            )
        }
    }

    /// Search only the conventional direct child of caller-selected directories.
    /// Return fixed labels/statuses, not the directory or existing config values.
    pub fn discover(
        project: &Path,
        codex_home: Option<&Path>,
        binary: &Path,
        root: Option<&Path>,
    ) -> Result<Vec<Candidate>, String> {
        let mut out = Vec::new();
        for (client, label, directory, filename) in [
            (
                Client::ClaudeCode,
                "claude-code",
                Some(project),
                ".mcp.json",
            ),
            (Client::Codex, "codex", codex_home, "config.toml"),
        ] {
            let Some(directory) = directory else { continue };
            literal_path(directory, label)?;
            let (command, args) = launch(client.into(), binary, root)?;
            if !directory.is_dir() {
                return Err(format!(
                    "{label} discovery directory must exist and be a directory"
                ));
            }
            let config = directory.join(filename);
            let status = match config.symlink_metadata() {
                Err(err) if err.kind() == std::io::ErrorKind::NotFound => CandidateStatus::Missing,
                Ok(meta) if meta.is_file() => {
                    let result = read_config(&config).and_then(|text| match client {
                        Client::ClaudeCode => classify(&text, command, &args),
                        Client::Codex => classify_codex(&text, command, &args),
                    });
                    match result {
                        Ok(Status::Available) => CandidateStatus::Available,
                        Ok(Status::AlreadyConfigured) => CandidateStatus::AlreadyConfigured,
                        Ok(Status::Conflict) => CandidateStatus::Conflict,
                        Err(_) => CandidateStatus::Unusable,
                    }
                }
                _ => CandidateStatus::Unusable,
            };
            out.push(Candidate {
                client: label,
                filename,
                status,
            });
        }
        Ok(out)
    }

    // Borrow the exact source span of each value. Never round-trip existing
    // numbers, escapes, field ordering, or whitespace through a serializer.
    struct Members<'a>(Vec<(String, &'a RawValue)>);

    impl<'de> Deserialize<'de> for Members<'de> {
        fn deserialize<D: Deserializer<'de>>(input: D) -> Result<Self, D::Error> {
            struct UniqueMap;
            impl<'de> de::Visitor<'de> for UniqueMap {
                type Value = Members<'de>;
                fn expecting(&self, fmt: &mut fmt::Formatter<'_>) -> fmt::Result {
                    fmt.write_str("a JSON object with unique keys")
                }
                fn visit_map<A: de::MapAccess<'de>>(
                    self,
                    mut map: A,
                ) -> Result<Self::Value, A::Error> {
                    let mut keys = HashSet::new();
                    let mut members = Vec::new();
                    while let Some((key, value)) = map.next_entry::<String, &'de RawValue>()? {
                        if !keys.insert(key.clone()) {
                            return Err(de::Error::custom("duplicate key"));
                        }
                        members.push((key, value));
                    }
                    Ok(Members(members))
                }
            }
            input.deserialize_map(UniqueMap)
        }
    }

    fn members(text: &str) -> Result<Members<'_>, String> {
        serde_json::from_str(text)
            .map_err(|_| "staging requires unique keys in the config and mcpServers objects".into())
    }

    fn merged<'a>(text: &'a str, command: &str, args: &[&str]) -> Result<Cow<'a, str>, String> {
        let top = members(text)?;
        let servers = top
            .0
            .iter()
            .find(|(key, _)| key == "mcpServers")
            .map(|(_, value)| value.get());
        let existing = servers.map(members).transpose()?;
        match classify(text, command, args)? {
            Status::AlreadyConfigured => return Ok(Cow::Borrowed(text)),
            Status::Conflict => return Err("config has a conflicting praxis-next entry".into()),
            Status::Available => (),
        }
        let entry =
            serde_json::json!({ (SERVER_NAME): { "command": command, "args": args } }).to_string();
        let (offset, field, comma) = if let Some((object, existing)) = servers.zip(existing) {
            // RawValue is a slice of `text`, with the closing brace at its end.
            let start = (object.as_ptr() as usize)
                .checked_sub(text.as_ptr() as usize)
                .ok_or("cannot locate mcpServers in source config")?;
            let end = start + object.len() - 1;
            if text.get(start..=end) != Some(object) || text.as_bytes().get(end) != Some(&b'}') {
                return Err("cannot locate mcpServers in source config".into());
            }
            (
                end,
                entry[1..entry.len() - 1].to_owned(),
                !existing.0.is_empty(),
            )
        } else {
            let end = text.trim_end_matches([' ', '\t', '\r', '\n']).len() - 1;
            (end, format!("\"mcpServers\":{entry}"), !top.0.is_empty())
        };
        let mut output = String::with_capacity(text.len() + field.len() + usize::from(comma));
        output.push_str(&text[..offset]);
        if comma {
            output.push(',');
        }
        output.push_str(&field);
        output.push_str(&text[offset..]);
        if output.len() as u64 > MAX_CONFIG_BYTES {
            return Err("staged config exceeds 1048576 bytes".into());
        }
        Ok(Cow::Owned(output))
    }

    fn merged_codex<'a>(
        text: &'a str,
        command: &str,
        args: &[&str],
    ) -> Result<Cow<'a, str>, String> {
        match classify_codex(text, command, args)? {
            Status::AlreadyConfigured => return Ok(Cow::Borrowed(text)),
            Status::Conflict => {
                return Err("existing praxis-next entry conflicts with requested launch".into())
            }
            Status::Available => {}
        }
        // A fresh header cannot consume or reinterpret existing assignments. An
        // inline table may be sealed against extension; validate before publishing.
        let entry = super::render_codex(command, args)?;
        let mut output = String::with_capacity(text.len() + 1 + entry.len());
        output.push_str(text);
        output.push('\n');
        output.push_str(&entry);
        if output.len() as u64 > MAX_CONFIG_BYTES {
            return Err("staged config exceeds 1048576 bytes".into());
        }
        if classify_codex(&output, command, args) != Ok(Status::AlreadyConfigured) {
            return Err("cannot append a server table to this TOML layout".into());
        }
        Ok(Cow::Owned(output))
    }

    fn removed<'a>(text: &'a str, command: &str, args: &[&str]) -> Result<Cow<'a, str>, String> {
        let top = members(text)?;
        let servers = top.0.iter().find(|(key, _)| key == "mcpServers");
        let existing = servers.map(|(_, value)| members(value.get())).transpose()?;
        match classify(text, command, args)? {
            Status::Available => return Ok(Cow::Borrowed(text)),
            Status::Conflict => return Err("config has a conflicting praxis-next entry".into()),
            Status::AlreadyConfigured => (),
        }
        let (_, object) = servers.ok_or("cannot locate mcpServers in source config")?;
        let entries = existing.ok_or("cannot locate server entries")?.0;
        let index = entries
            .iter()
            .position(|(key, _)| key == SERVER_NAME)
            .ok_or("cannot locate praxis-next in source config")?;
        let offset = |value: &RawValue| -> Result<usize, String> {
            let raw = value.get();
            let start = (raw.as_ptr() as usize)
                .checked_sub(text.as_ptr() as usize)
                .filter(|start| text.get(*start..start + raw.len()) == Some(raw))
                .ok_or("cannot locate server member in source config")?;
            Ok(start)
        };
        let value = entries[index].1;
        let end = offset(value)? + value.get().len();
        let after_space = |pos: usize| {
            text.len()
                - text[pos..]
                    .trim_start_matches([' ', '\t', '\r', '\n'])
                    .len()
        };
        let comma = |pos| {
            let pos = after_space(pos);
            (text.as_bytes().get(pos) == Some(&b','))
                .then_some(pos)
                .ok_or("cannot locate server member separator")
        };
        let (start, end) = if index > 0 {
            let previous = entries[index - 1].1;
            (comma(offset(previous)? + previous.get().len())?, end)
        } else {
            let start = after_space(offset(object)? + 1);
            if entries.len() > 1 {
                (start, comma(end)? + 1)
            } else {
                (start, end)
            }
        };
        let output = format!("{}{}", &text[..start], &text[end..]);
        if classify(&output, command, args) != Ok(Status::Available) {
            return Err("cannot remove server member from this JSON layout".into());
        }
        Ok(Cow::Owned(output))
    }

    fn removed_codex<'a>(
        text: &'a str,
        command: &str,
        args: &[&str],
    ) -> Result<Cow<'a, str>, String> {
        match classify_codex(text, command, args)? {
            Status::Available => return Ok(Cow::Borrowed(text)),
            Status::Conflict => return Err("config has a conflicting praxis-next entry".into()),
            Status::AlreadyConfigured => (),
        }
        // Only undo a final exact table written by the generator or stager.
        // Do not guess where hand-edited TOML tables or their comments end.
        let block = super::render_codex(command, args)?;
        let output = if text == block {
            ""
        } else {
            text.strip_suffix(&format!("\n{block}"))
                .ok_or("Codex removal requires a final, unmodified generated server table")?
        };
        if classify_codex(output, command, args) != Ok(Status::Available) {
            return Err("cannot remove server table from this TOML layout".into());
        }
        let parse = |input: &str| -> Result<toml::Table, String> {
            toml::from_str(input).map_err(|_| "cannot verify TOML removal".into())
        };
        let mut intended = parse(text)?;
        let actual = parse(output)?;
        let servers = intended
            .get_mut("mcp_servers")
            .and_then(toml::Value::as_table_mut)
            .ok_or("cannot locate mcp_servers in source config")?;
        servers.remove(SERVER_NAME);
        if servers.is_empty() && !actual.contains_key("mcp_servers") {
            intended.remove("mcp_servers");
        }
        if intended != actual {
            return Err("removal would change unrelated TOML settings".into());
        }
        Ok(Cow::Borrowed(output))
    }

    #[derive(Clone, Copy)]
    pub enum StageAction {
        Add,
        Remove,
    }

    #[derive(Serialize)]
    pub struct StageReport {
        pub schema_version: u8,
        pub status: &'static str,
        pub bytes_written: usize,
        pub warning: Option<&'static str>,
    }

    /// Create a separate, private candidate. Never replace any existing path.
    pub fn stage(
        config: &Path,
        output: &Path,
        binary: &Path,
        root: Option<&Path>,
    ) -> Result<StageReport, String> {
        stage_client(Client::ClaudeCode, config, output, binary, root)
    }

    /// Create a private candidate for the explicitly selected client.
    pub fn stage_client(
        client: Client,
        config: &Path,
        output: &Path,
        binary: &Path,
        root: Option<&Path>,
    ) -> Result<StageReport, String> {
        stage_action(client, config, output, binary, root, StageAction::Add)
    }

    /// Apply an explicit registration change to a create-only offline candidate.
    pub fn stage_action(
        client: Client,
        config: &Path,
        output: &Path,
        binary: &Path,
        root: Option<&Path>,
        action: StageAction,
    ) -> Result<StageReport, String> {
        let (command, args) = launch(client.into(), binary, root)?;
        literal_path(output, "output")?;
        let original = read_config(config)?;
        let candidate = match (action, client) {
            (StageAction::Add, Client::ClaudeCode) => merged(&original, command, &args)?,
            (StageAction::Add, Client::Codex) => merged_codex(&original, command, &args)?,
            (StageAction::Remove, Client::ClaudeCode) => removed(&original, command, &args)?,
            (StageAction::Remove, Client::Codex) => removed_codex(&original, command, &args)?,
        };
        let status = if candidate == original {
            "unchanged"
        } else {
            match action {
                StageAction::Add => "added",
                StageAction::Remove => "removed",
            }
        };
        let receipt = crate::atomic::write_file(output, candidate.as_bytes(), &Default::default())
            .map_err(|error| match error.kind() {
                std::io::ErrorKind::AlreadyExists => "staging output already exists",
                _ => "cannot publish staging output; use a new path in an existing directory",
            })?;
        Ok(StageReport {
            schema_version: 1,
            status,
            bytes_written: receipt.bytes_written,
            warning: receipt
                .warning
                .map(|_| "published; temporary cleanup or directory sync did not complete"),
        })
    }
}

/// The output is standalone native client syntax, not a shell command.
#[derive(Clone, Copy, Debug, ValueEnum)]
pub enum Client {
    ClaudeCode,
    Codex,
    Dsh,
}

/// Clients with supported explicit-file inspection and staging.
#[derive(Clone, Copy, Debug, ValueEnum)]
pub enum FileClient {
    ClaudeCode,
    Codex,
}

impl From<FileClient> for Client {
    fn from(client: FileClient) -> Self {
        match client {
            FileClient::ClaudeCode => Self::ClaudeCode,
            FileClient::Codex => Self::Codex,
        }
    }
}

pub const SERVER_NAME: &str = "praxis-next";
const MAX_PATH_BYTES: usize = 4096;

fn literal_path<'a>(path: &'a Path, label: &str) -> Result<&'a str, String> {
    let text = path
        .to_str()
        .filter(|s| s.len() <= MAX_PATH_BYTES && !s.chars().any(char::is_control))
        .ok_or_else(|| {
            format!("{label} must be control-free UTF-8 of at most {MAX_PATH_BYTES} bytes")
        })?;
    if !path.is_absolute() {
        return Err(format!("{label} must be absolute"));
    }
    Ok(text)
}

fn launch<'a>(
    client: Client,
    binary: &'a Path,
    root: Option<&'a Path>,
) -> Result<(&'a str, Vec<&'a str>), String> {
    let command = literal_path(binary, "binary")?;
    let mut args = vec!["mcp"];
    if let Some(root) = root {
        let root = literal_path(root, "root")?;
        args.extend(["--root", root]);
    }
    if matches!(client, Client::ClaudeCode)
        && std::iter::once(command)
            .chain(args.iter().copied())
            .any(|s| s.contains("${"))
    {
        return Err("Claude Code expands ${...} in launch paths; use a path without ${".into());
    }
    Ok((command, args))
}

/// Render a preview-only server entry without reading or changing any files.
/// The binary and optional root are validated lexically, not resolved or probed.
/// The returned snippet includes a trailing newline.
pub fn render(client: Client, binary: &Path, root: Option<&Path>) -> Result<String, String> {
    let (command, args) = launch(client, binary, root)?;
    let mut rendered = match client {
        Client::ClaudeCode => serde_json::to_string_pretty(&serde_json::json!({
            "mcpServers": { (SERVER_NAME): { "command": command, "args": args } }
        }))
        .map_err(|e| e.to_string())?,
        Client::Codex => return render_codex(command, &args),
        // JSON flow syntax is also YAML 1.2. Quoting every path through the
        // serializer keeps YAML punctuation and Loader tags literal.
        Client::Dsh => serde_json::to_string_pretty(&serde_json::json!([{
            "insert": [{
                "id": "praxis-next-mcp",
                "name": "@deepseek-ai/dsh-mcp-client",
                "config": {
                    "serverName": SERVER_NAME,
                    "transport": "stdio",
                    "command": command,
                    "args": args,
                    "expandTemplates": false,
                    "startupTimeoutMs": 8000,
                    "failOnStartupError": true
                }
            }]
        }]))
        .map_err(|e| e.to_string())?,
    };
    rendered.push('\n');
    Ok(rendered)
}

fn render_codex(command: &str, args: &[&str]) -> Result<String, String> {
    // Control-free paths make JSON string quoting a subset of TOML quoting.
    let command = serde_json::to_string(command).map_err(|_| "cannot encode launch command")?;
    let args = serde_json::to_string(args).map_err(|_| "cannot encode launch arguments")?;
    Ok(format!(
        "[mcp_servers.{SERVER_NAME}]\ncommand = {command}\nargs = {args}\n"
    ))
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;
    use std::{ffi::OsStr, os::unix::ffi::OsStrExt};

    #[test]
    fn rejects_ambiguous_or_unbounded_paths() {
        for path in [
            Path::new("bin/praxis-next"),
            Path::new("/has\nnewline"),
            Path::new(OsStr::from_bytes(b"/invalid-\xff")),
            Path::new("/nul\0byte"),
        ] {
            assert!(render(Client::Codex, path, None).is_err());
            assert!(render(Client::ClaudeCode, Path::new("/exe"), Some(path)).is_err());
        }
        let too_long = format!("/{}", "x".repeat(MAX_PATH_BYTES));
        assert!(render(Client::Codex, Path::new(&too_long), None).is_err());
    }

    #[test]
    fn dsh_patch_keeps_paths_as_plain_strings() {
        let bin = Path::new("/Apps/试验: # !!js \\\"${credential:demo}\\\"\\\\praxis-next");
        let root = Path::new("/agent workspace/[draft]");
        let snippet = render(Client::Dsh, bin, Some(root)).unwrap();
        let patch: serde_json::Value = serde_json::from_str(&snippet).unwrap();
        assert_eq!(
            patch,
            serde_json::json!([{"insert": [{
                "id": "praxis-next-mcp",
                "name": "@deepseek-ai/dsh-mcp-client",
                "config": {"serverName": "praxis-next", "transport": "stdio", "command": bin,
                    "args": ["mcp", "--root", root], "expandTemplates": false,
                    "startupTimeoutMs": 8000, "failOnStartupError": true}
            }]}])
        );
        assert!(render(Client::Dsh, Path::new("relative/praxis-next"), None).is_err());
    }

    #[test]
    fn launch_arguments_stay_literal() {
        let bin = Path::new("/Applications/试验 \"a\"\\bin");
        let root = Path::new("/agent workspace/$HOME");
        let json = render(Client::ClaudeCode, bin, Some(root)).unwrap();
        let snippet: serde_json::Value = serde_json::from_str(&json).unwrap();
        let entry = &snippet["mcpServers"][SERVER_NAME];
        assert_eq!(entry["command"], bin.to_str().unwrap());
        assert_eq!(entry["args"], serde_json::json!(["mcp", "--root", root]));
        let toml = render(Client::Codex, bin, Some(root)).unwrap();
        assert_eq!(
            toml,
            "[mcp_servers.praxis-next]\ncommand = \"/Applications/试验 \\\"a\\\"\\\\bin\"\nargs = [\"mcp\",\"--root\",\"/agent workspace/$HOME\"]\n"
        );
    }
}
