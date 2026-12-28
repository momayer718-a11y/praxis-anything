//! Command-line entry point for the standalone execution service.
use clap::{Parser, Subcommand};
use praxis::contract::{RunRequest, Workspace};
use std::path::PathBuf;

#[derive(Parser)]
#[command(name = "praxis-next", about = "Standalone Agent-oriented executor")]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}
#[derive(Subcommand)]
enum Commands {
    /// Search one UTF-8 file for literal, case-sensitive matching lines.
    /// Exit: 0 EOF (even with zero matches), 1 data/IO error, 2 usage/open, 3 budget partial.
    TextSearch {
        file: PathBuf,
        #[arg(long, required = true, value_name = "TEXT", require_equals = true)]
        literal: String,
        #[arg(long, default_value_t = 16777216)]
        max_scan_bytes: usize,
        #[arg(long, default_value_t = 1048576)]
        max_line_bytes: usize,
        #[arg(long, default_value_t = 65536)]
        max_output_bytes: usize,
    },
    /// Route a read-only JSON evidence request (read, json, jsonl_count, first).
    /// Only complete evidence exits 0. Data error 1, bad request/open 2, budget 3.
    Route {
        file: PathBuf,
        /// Exact typed request. No automatic broadening on failures.
        #[arg(
            long,
            required_unless_present_any = ["hint", "candidates"],
            conflicts_with_all = [
                "hint", "candidates", "allow_inline", "allow_names", "allow_small_json",
                "allow_overview", "allow_sample",
            ]
        )]
        query: Option<String>,
        /// Select candidate scalars by exact keys and an optional one-based position.
        /// Requires permission to disclose values from anywhere in the JSON file.
        #[arg(
            long,
            conflicts_with_all = [
                "hint", "allow_inline", "allow_names", "allow_small_json",
                "allow_overview", "allow_sample",
            ]
        )]
        candidates: Option<String>,
        /// Prefetch evidence for explicit backtick hints, or defer with exit 3.
        #[arg(long)]
        hint: Option<String>,
        /// Permit a complete short .txt or .md to be returned for a hint.
        #[arg(long, requires = "hint")]
        allow_inline: bool,
        /// Allow narrow, unquoted scalar JSON name requests with a hint.
        #[arg(long, requires = "hint")]
        allow_names: bool,
        /// Allow returning an entire small JSON document for an unmarked task.
        #[arg(long, requires = "hint")]
        allow_small_json: bool,
        /// Allow all top-level scalars and container names for larger unmarked JSON.
        #[arg(long, requires = "hint")]
        allow_overview: bool,
        /// Allow sampling shallow JSON values, including nested content. Requires full access.
        #[arg(long, requires = "hint", conflicts_with = "allow_overview")]
        allow_sample: bool,
        #[arg(long, default_value_t = 4096)]
        max_output_bytes: usize,
    },
    /// Encode adjacent exact UTF-8 lines as reversible JSON runs.
    /// Exit: 0 EOF, 1 data/IO error, 2 usage/open, 3 budget partial.
    Compact {
        file: PathBuf,
        #[arg(long, default_value_t = 16777216)]
        max_scan_bytes: usize,
        #[arg(long, default_value_t = 1048576)]
        max_line_bytes: usize,
        #[arg(long, default_value_t = 65536)]
        max_output_bytes: usize,
    },
    /// Return the first UTF-8 line containing a literal. Exit 0 for match or EOF,
    /// 1 for data errors, 2 for usage/open, 3 for incomplete search.
    FirstMatch {
        file: PathBuf,
        literal: String,
        #[arg(long, default_value_t = 16777216)]
        max_scan_bytes: usize,
        #[arg(long, default_value_t = 1048576)]
        max_line_bytes: usize,
        #[arg(long, default_value_t = 65536)]
        max_output_bytes: usize,
    },
    /// Index Markdown ATX headings outside fences, not a legacy summary.
    /// Exit: 0 EOF, 1 data/IO error, 2 usage/open, 3 budget partial.
    Digest {
        file: PathBuf,
        #[arg(long, default_value_t = 16777216)]
        max_scan_bytes: usize,
        #[arg(long, default_value_t = 1048576)]
        max_line_bytes: usize,
        #[arg(long, default_value_t = 65536)]
        max_output_bytes: usize,
    },
    /// SHA-256 of a complete bounded regular file, not a document summary.
    Hash {
        file: PathBuf,
        #[arg(long, default_value_t = 16777216)]
        max_bytes: u64,
    },
    /// Heuristic declarations, not an AST. Explicit Rust/Python only.
    /// Exit: 0 EOF, 1 diagnostic error, 2 usage/open, 3 budget partial.
    Outline {
        file: PathBuf,
        #[arg(long, value_parser = ["rust", "python"])]
        language: String,
        #[arg(long, default_value_t = 16777216)]
        max_file_bytes: usize,
        #[arg(long, default_value_t = 16777216)]
        max_scan_bytes: usize,
        #[arg(long, default_value_t = 1048576)]
        max_line_bytes: usize,
        #[arg(long, default_value_t = 1048576)]
        max_output_bytes: usize,
    },
    /// Atomically publish text or raw stdin bytes; default refuses existing targets.
    /// Choose --content (UTF-8 argument) or --stdin (raw bytes, up to 16 MiB).
    /// Publication precedes receipt output: cancellation/output failure does not
    /// undo a published file. Missing receipt is NOT proof that no write occurred.
    Write {
        file: PathBuf,
        #[arg(long, required_unless_present = "stdin", conflicts_with = "stdin")]
        content: Option<String>,
        #[arg(long)]
        stdin: bool,
        #[arg(long)]
        overwrite: bool,
    },
    /// Read an inclusive 1-based line range from a regular UTF-8 file.
    /// Exit: 0 range/EOF reached, 1 data error, 2 usage/open, 3 budget partial.
    Slice {
        file: PathBuf,
        /// One line N or an inclusive range START:END (decimal, 1-based).
        #[arg(long, value_name = "N|START:END", conflicts_with_all = ["start_line", "end_line"], value_parser = parse_slice_range)]
        lines: Option<(usize, usize)>,
        #[arg(long)]
        start_line: Option<usize>,
        #[arg(long)]
        end_line: Option<usize>,
        #[arg(long, default_value_t = 1048576)]
        max_line_bytes: usize,
        #[arg(long, default_value_t = 16777216)]
        max_scan_bytes: usize,
        #[arg(long, default_value_t = 1048576)]
        max_output_bytes: usize,
    },
    /// Scan a regular JSONL file (not stdin). Exit: 0 complete, 1 data/IO error,
    /// 2 usage/open failure, 3 budget-limited partial result. No OS sandbox.
    Jsonl {
        #[arg(value_parser = ["validate", "count", "select"])]
        operation: String,
        file: PathBuf,
        /// RFC 6901 projection for select. Omit to return the whole record.
        #[arg(long)]
        pointer: Option<String>,
        /// RFC 6901 equality filter for count or select; empty means the whole record.
        #[arg(long, requires = "match_json")]
        match_pointer: Option<String>,
        /// JSON value to match (not a shell expression), at most 16 KiB.
        #[arg(long, requires = "match_pointer", allow_hyphen_values = true, value_parser = parse_jsonl_match)]
        match_json: Option<serde_json::Value>,
        #[arg(long, default_value_t = 1048576)]
        max_line_bytes: usize,
        #[arg(long, default_value_t = 16777216)]
        max_scan_bytes: usize,
        #[arg(long, default_value_t = 1048576)]
        max_output_bytes: usize,
        #[arg(long, default_value_t = 1000)]
        limit: usize,
    },
    /// Aggregate explicit v2 run receipts in a regular JSONL file. No history collection.
    /// Exit: 0 complete, 1 invalid receipt/IO, 2 usage/open, 3 scan-budget partial.
    Stats {
        file: PathBuf,
        #[arg(long, default_value_t = 16777216)]
        max_scan_bytes: usize,
        #[arg(long, default_value_t = 1048576)]
        max_line_bytes: usize,
        /// Emit a self-contained HTML overview rather than JSON. Does not open a browser.
        #[arg(long)]
        html: bool,
        /// Select the inclusive trailing 24h or 7d of caller-stamped receipts.
        #[arg(long, value_parser = ["24h", "7d"], requires = "as_of_unix_ms")]
        window: Option<String>,
        /// Explicit window end, in Unix milliseconds. Never reads the clock.
        #[arg(long, requires = "window")]
        as_of_unix_ms: Option<u64>,
    },
    /// Evaluate a host PreToolUse payload on stdin. Never executes its command.
    Hook {
        #[arg(value_enum)]
        host: praxis::shell_hook::Host,
        /// Deny recognized native shell calls in favor of configured Praxis MCP tools.
        #[arg(long)]
        route_shell: bool,
    },
    /// Report local tool availability without executing or configuring tools.
    Doctor,
    /// Print a standalone preview MCP configuration; never installs or edits config.
    ClientConfig {
        #[arg(value_enum)]
        client: praxis::client_config::Client,
        #[arg(long)]
        binary: PathBuf,
        /// Bound MCP cwd selection; not a filesystem sandbox.
        #[arg(long)]
        root: Option<PathBuf>,
    },
    /// Discover conventional MCP config files in explicitly selected directories.
    ClientConfigDiscover {
        /// Existing absolute Claude Code project directory (checks .mcp.json).
        #[arg(long)]
        project: PathBuf,
        /// Existing absolute Codex config directory (checks config.toml).
        #[arg(long)]
        codex_home: Option<PathBuf>,
        #[arg(long)]
        binary: PathBuf,
        /// Expected MCP cwd constraint; not a filesystem sandbox.
        #[arg(long)]
        root: Option<PathBuf>,
    },
    /// Check an explicit Claude Code or Codex MCP configuration without changing it.
    ClientConfigCheck {
        #[arg(long, value_enum, default_value = "claude-code")]
        client: praxis::client_config::FileClient,
        /// Absolute path to an existing JSON or TOML configuration file.
        #[arg(long)]
        config: PathBuf,
        #[arg(long)]
        binary: PathBuf,
        /// Bound MCP cwd selection; not a filesystem sandbox.
        #[arg(long)]
        root: Option<PathBuf>,
    },
    /// Create a separate Claude Code or Codex MCP candidate without overwriting any file.
    ClientConfigStage {
        #[arg(long, value_enum, default_value = "claude-code")]
        client: praxis::client_config::FileClient,
        #[arg(long)]
        config: PathBuf,
        /// New absolute output path; keep candidates private as they may contain secrets.
        #[arg(long)]
        output: PathBuf,
        /// Stage removal instead of addition; requires an exact launch match.
        #[arg(long)]
        remove: bool,
        #[arg(long)]
        binary: PathBuf,
        /// Bound MCP cwd selection; not a filesystem sandbox.
        #[arg(long)]
        root: Option<PathBuf>,
    },
    /// Serve the Agent tools over stdio MCP; stdout is protocol-only.
    Mcp {
        #[arg(long)]
        root: Option<PathBuf>,
    },
    /// Run a local command directly in /bin/bash with inherited stdin/stdout/stderr.
    /// No capture, timeout, output limit, root checking, or JSON receipt; use run for those.
    Exec {
        /// Bash command string (quote it as a single argument).
        cmd: std::ffi::OsString,
    },
    /// Execute with supervision using the native shell. Root bounds cwd selection, NOT filesystem access.
    Run {
        cmd: String,
        #[arg(long)]
        cwd: Option<PathBuf>,
        #[arg(long)]
        root: Option<PathBuf>,
        #[arg(long)]
        timeout_ms: Option<u64>,
        /// Maximum raw bytes retained per stream (default 16384).
        #[arg(long)]
        max_output_bytes: Option<usize>,
        /// Emit a JSON receipt with decoded text instead of exact retained bytes.
        #[arg(long)]
        json: bool,
    },
    /// Execute validated jobs from positional commands or a JSON array on stdin.
    Batch {
        /// Each argument is one shell command. If omitted, read stdin.
        #[arg(value_name = "COMMAND", conflicts_with = "stdin")]
        cmds: Vec<String>,
        /// Explicitly read the JSON array from stdin (also the default).
        #[arg(long)]
        stdin: bool,
        /// Default cwd for jobs without an explicit cwd.
        #[arg(long)]
        cwd: Option<PathBuf>,
        /// Default timeout for jobs without an explicit timeout.
        #[arg(long)]
        timeout_ms: Option<u64>,
        #[arg(long)]
        root: Option<PathBuf>,
        #[arg(long, default_value_t = 4)]
        max_concurrency: usize,
        #[arg(long)]
        fail_fast: bool,
    },
}
/// CLI result/diagnostic writes are serialized while this guard is alive.
/// O_NONBLOCK is shared by the open file description (dup cannot isolate it):
/// external holders of that description can observe the temporary flag change.
/// Supervised children use separate capture pipes. Restore flags on every exit.
/// Clap's pre-dispatch help/usage writer is outside this result-output policy.
struct OutputFlags {
    fd: libc::c_int,
    original: libc::c_int,
}
impl OutputFlags {
    fn new(fd: libc::c_int) -> Result<Self, String> {
        let original = unsafe { libc::fcntl(fd, libc::F_GETFL) };
        if original < 0
            || unsafe { libc::fcntl(fd, libc::F_SETFL, original | libc::O_NONBLOCK) } < 0
        {
            return Err(std::io::Error::last_os_error().to_string());
        }
        Ok(Self { fd, original })
    }
}
impl Drop for OutputFlags {
    fn drop(&mut self) {
        unsafe {
            libc::fcntl(self.fd, libc::F_SETFL, self.original);
        }
    }
}
fn write_output(
    fd: libc::c_int,
    mut bytes: &[u8],
    cancel: &praxis::process::Cancellation,
    deadline: Option<std::time::Instant>,
) -> Result<(), String> {
    let _flags = OutputFlags::new(fd)?;
    while !bytes.is_empty() {
        if cancel.is_cancelled() || deadline.is_some_and(|end| std::time::Instant::now() >= end) {
            return Ok(()); // Signal exit status is selected by run_with_signals.
        }
        let n = unsafe { libc::write(fd, bytes.as_ptr().cast(), bytes.len().min(8192)) };
        if n > 0 {
            bytes = &bytes[n as usize..];
            continue;
        }
        if n == 0 {
            return Err("output write made no progress".into());
        }
        let error = std::io::Error::last_os_error();
        if error.kind() == std::io::ErrorKind::Interrupted {
            continue;
        }
        if error.kind() != std::io::ErrorKind::WouldBlock {
            return Err(error.to_string());
        }
        let mut pollfd = libc::pollfd {
            fd,
            events: libc::POLLOUT,
            revents: 0,
        };
        if unsafe { libc::poll(&mut pollfd, 1, 20) } < 0 {
            let error = std::io::Error::last_os_error();
            if error.kind() != std::io::ErrorKind::Interrupted {
                return Err(error.to_string());
            }
        }
        if pollfd.revents & libc::POLLNVAL != 0 {
            return Err("invalid output descriptor".into());
        }
    }
    Ok(())
}
fn emit(
    fd: libc::c_int,
    bytes: &[u8],
    cancel: &praxis::process::Cancellation,
) -> Result<(), String> {
    write_output(fd, bytes, cancel, None)
}
fn emit_line(
    fd: libc::c_int,
    text: &str,
    cancel: &praxis::process::Cancellation,
) -> Result<(), String> {
    emit(fd, text.as_bytes(), cancel)?;
    emit(fd, b"\n", cancel)
}
fn workspace(root: Option<PathBuf>) -> Result<Workspace, String> {
    Workspace::new(&root.unwrap_or(std::env::current_dir().map_err(|e| e.to_string())?))
}
fn execute(cli: Cli, cancel: praxis::process::Cancellation) -> Result<i32, String> {
    match cli.command {
        Commands::TextSearch {
            file,
            literal,
            max_scan_bytes,
            max_line_bytes,
            max_output_bytes,
        } => {
            let report = praxis::text_search::read_file(
                &file,
                &literal,
                &praxis::text_search::Options {
                    max_scan_bytes,
                    max_line_bytes,
                    max_output_bytes,
                },
            )?;
            emit(
                libc::STDOUT_FILENO,
                &serde_json::to_vec(&report).map_err(|e| e.to_string())?,
                &cancel,
            )?;
            Ok(if report.stop_reason.is_error() {
                1
            } else if report.complete {
                0
            } else {
                3
            })
        }
        Commands::Route {
            file,
            query,
            candidates,
            hint,
            allow_inline,
            allow_names,
            allow_small_json,
            allow_overview,
            allow_sample,
            max_output_bytes,
        } => {
            let (report, code) = if let Some(request) = candidates {
                praxis::route::project_candidates(&file, &request, max_output_bytes)?
            } else if let Some(task) = hint {
                praxis::route::prefetch_with_options(
                    &file,
                    &task,
                    praxis::route::HintOptions {
                        allow_inline,
                        allow_names,
                        allow_small_json,
                        allow_overview,
                        allow_sample,
                    },
                    max_output_bytes,
                )?
            } else {
                let query = query.ok_or("expected --query or --hint")?;
                if query.len() > 16384 {
                    return Err("route query exceeds 16 KiB".into());
                }
                let need = serde_json::from_str(&query).map_err(|e| e.to_string())?;
                praxis::route::resolve(&file, need, max_output_bytes)?
            };
            emit(
                libc::STDOUT_FILENO,
                &serde_json::to_vec(&report).map_err(|e| e.to_string())?,
                &cancel,
            )?;
            Ok(code)
        }
        Commands::FirstMatch {
            file,
            literal,
            max_scan_bytes,
            max_line_bytes,
            max_output_bytes,
        } => {
            let (report, status) = praxis::first_match::read_file(
                &file,
                &literal,
                &praxis::first_match::Options {
                    max_scan_bytes,
                    max_line_bytes,
                    max_output_bytes,
                },
            )?;
            emit(
                libc::STDOUT_FILENO,
                &serde_json::to_vec(&report).map_err(|e| e.to_string())?,
                &cancel,
            )?;
            Ok(status)
        }
        Commands::Compact {
            file,
            max_scan_bytes,
            max_line_bytes,
            max_output_bytes,
        } => {
            let report = praxis::compact::read_file(
                &file,
                &praxis::compact::Options {
                    max_scan_bytes,
                    max_line_bytes,
                    max_output_bytes,
                },
            )?;
            emit(
                libc::STDOUT_FILENO,
                &serde_json::to_vec(&report).map_err(|e| e.to_string())?,
                &cancel,
            )?;
            Ok(if report.stop_reason.is_error() {
                1
            } else if report.complete {
                0
            } else {
                3
            })
        }
        Commands::Digest {
            file,
            max_scan_bytes,
            max_line_bytes,
            max_output_bytes,
        } => {
            let report = praxis::document::read_file(
                &file,
                &praxis::document::Options {
                    max_scan_bytes,
                    max_line_bytes,
                    max_output_bytes,
                },
            )?;
            emit(
                libc::STDOUT_FILENO,
                &serde_json::to_vec(&report).map_err(|e| e.to_string())?,
                &cancel,
            )?;
            Ok(if report.stop_reason.is_error() {
                1
            } else if report.complete {
                0
            } else {
                3
            })
        }
        Commands::Outline {
            file,
            language,
            max_file_bytes,
            max_scan_bytes,
            max_line_bytes,
            max_output_bytes,
        } => {
            let report = praxis::outline::read_file(
                &file,
                &praxis::outline::Options {
                    language: praxis::outline::Language::parse(&language)?,
                    max_file_bytes,
                    max_scan_bytes,
                    max_line_bytes,
                    max_output_bytes,
                },
            )?;
            emit(
                libc::STDOUT_FILENO,
                &serde_json::to_vec(&report).map_err(|e| e.to_string())?,
                &cancel,
            )?;
            Ok(if !report.diagnostics.is_empty() {
                1
            } else if report.complete {
                0
            } else {
                3
            })
        }
        Commands::Hash { file, max_bytes } => {
            if cancel.is_cancelled() {
                return Ok(130);
            }
            let report =
                praxis::content_digest::digest_file(&file, max_bytes).map_err(|e| e.to_string())?;
            emit(
                libc::STDOUT_FILENO,
                &serde_json::to_vec(&report).map_err(|e| e.to_string())?,
                &cancel,
            )?;
            Ok(0)
        }
        Commands::Write {
            file,
            content,
            stdin,
            overwrite,
        } => {
            let bytes = if stdin {
                match read_stdin(
                    &cancel,
                    praxis::atomic::MAX_BYTES,
                    "write input exceeds 16 MiB",
                )? {
                    Some(bytes) => bytes,
                    None => return Ok(130),
                }
            } else {
                content.ok_or("missing write content")?.into_bytes()
            };
            if cancel.is_cancelled() {
                return Ok(130);
            }
            // Once started, publication is not rolled back on cancellation. The
            // receipt is a separate, best-effort output operation; filesystem IO
            // itself is synchronous and may block. Never report output failure as
            // an uncommitted write that is safe to retry.
            let receipt =
                praxis::atomic::write_file(&file, &bytes, &praxis::atomic::Options { overwrite })
                    .map_err(|e| e.to_string())?;
            let bytes = serde_json::to_vec(&receipt)
                .map_err(|e| format!("file published, but receipt serialization failed: {e}"))?;
            emit(libc::STDOUT_FILENO, &bytes, &cancel)
                .map_err(|e| format!("file published, but receipt output failed: {e}"))?;
            Ok(0)
        }
        Commands::Slice {
            file,
            lines,
            start_line,
            end_line,
            max_line_bytes,
            max_scan_bytes,
            max_output_bytes,
        } => {
            let defaults = praxis::slice::Options::default();
            let (start_line, end_line) = lines.unwrap_or((
                start_line.unwrap_or(defaults.start_line),
                end_line.unwrap_or(defaults.end_line),
            ));
            let report = praxis::slice::read_file(
                &file,
                &praxis::slice::Options {
                    start_line,
                    end_line,
                    max_line_bytes,
                    max_scan_bytes,
                    max_output_bytes,
                },
            )?;
            emit(
                libc::STDOUT_FILENO,
                &serde_json::to_vec(&report).map_err(|e| e.to_string())?,
                &cancel,
            )?;
            Ok(if report.error.is_some() {
                1
            } else if report.complete {
                0
            } else {
                3
            })
        }
        Commands::Jsonl {
            operation,
            file,
            pointer,
            match_pointer,
            match_json,
            max_line_bytes,
            max_scan_bytes,
            max_output_bytes,
            limit,
        } => {
            if pointer.is_some() && operation != "select" {
                return Err("--pointer is only supported for jsonl select".into());
            }
            if match_pointer.is_some() && operation == "validate" {
                return Err("matching is only supported for jsonl count or select".into());
            }
            let filter = match_pointer
                .zip(match_json)
                .map(|(pointer, equals)| praxis::jsonl::Match { pointer, equals });
            use std::os::unix::fs::OpenOptionsExt;
            let file = std::fs::OpenOptions::new()
                .read(true)
                .custom_flags(libc::O_NONBLOCK)
                .open(&file)
                .map_err(|e| e.to_string())?;
            if !file.metadata().map_err(|e| e.to_string())?.is_file() {
                return Err(
                    "jsonl requires a regular file; stdin, FIFO and devices are unsupported".into(),
                );
            }
            let operation = match operation.as_str() {
                "validate" => praxis::jsonl::Operation::Validate,
                "count" => praxis::jsonl::Operation::Count,
                "select" => praxis::jsonl::Operation::Select,
                _ => return Err("invalid jsonl operation".into()),
            };
            let report = praxis::jsonl::scan(
                file,
                &praxis::jsonl::Options {
                    operation,
                    pointer: pointer.unwrap_or_default(),
                    max_line_bytes,
                    max_scan_bytes,
                    max_output_bytes,
                    limit,
                    filter,
                },
            )?;
            // No trailing newline: the emitted bytes equal report.output_bytes.
            emit(
                libc::STDOUT_FILENO,
                &serde_json::to_vec(&report).map_err(|e| e.to_string())?,
                &cancel,
            )?;
            Ok(if !report["error"].is_null() {
                1
            } else if report["complete"] == true {
                0
            } else {
                3
            })
        }
        Commands::Stats {
            file,
            max_scan_bytes,
            max_line_bytes,
            html,
            window,
            as_of_unix_ms,
        } => {
            let window = window
                .as_deref()
                .zip(as_of_unix_ms)
                .map(|(period, end)| praxis::stats::Window::ending_at(period, end))
                .transpose()?;
            let report = praxis::stats::read_file_with_window(
                &file,
                max_scan_bytes,
                max_line_bytes,
                window,
            )?;
            let output = if html {
                report.to_html()
            } else {
                serde_json::to_string(&report).map_err(|e| e.to_string())?
            };
            emit_line(libc::STDOUT_FILENO, &output, &cancel)?;
            Ok(report.exit_code())
        }
        Commands::Hook { host, route_shell } => {
            let input = match read_stdin(
                &cancel,
                praxis::shell_hook::MAX_PAYLOAD_BYTES,
                "hook payload exceeds 256 KiB",
            )? {
                Some(input) => input,
                None => return Ok(130),
            };
            let reply = praxis::shell_hook::reply(host, &input, route_shell);
            emit_line(libc::STDOUT_FILENO, &reply.to_string(), &cancel)?;
            Ok(0)
        }
        Commands::Doctor => {
            emit_line(
                libc::STDOUT_FILENO,
                &serde_json::to_string_pretty(&praxis::doctor::inspect())
                    .map_err(|e| e.to_string())?,
                &cancel,
            )?;
            Ok(0)
        }
        Commands::ClientConfig {
            client,
            binary,
            root,
        } => {
            let snippet = praxis::client_config::render(client, &binary, root.as_deref())?;
            emit(libc::STDOUT_FILENO, snippet.as_bytes(), &cancel)?;
            Ok(0)
        }
        Commands::ClientConfigDiscover {
            project,
            codex_home,
            binary,
            root,
        } => {
            let candidates = praxis::client_config::preflight::discover(
                &project,
                codex_home.as_deref(),
                &binary,
                root.as_deref(),
            )?;
            emit_line(
                libc::STDOUT_FILENO,
                &serde_json::json!({
                    "schema_version": 1,
                    "candidates": candidates,
                })
                .to_string(),
                &cancel,
            )?;
            Ok(i32::from(
                candidates
                    .iter()
                    .any(|candidate| candidate.needs_attention()),
            ))
        }
        Commands::ClientConfigCheck {
            client,
            config,
            binary,
            root,
        } => {
            let report = praxis::client_config::preflight::inspect_client(
                client,
                &config,
                &binary,
                root.as_deref(),
            )?;
            emit_line(
                libc::STDOUT_FILENO,
                &serde_json::to_string(&report).map_err(|e| e.to_string())?,
                &cancel,
            )?;
            Ok(
                if report.status == praxis::client_config::preflight::Status::Conflict {
                    1
                } else {
                    0
                },
            )
        }
        Commands::ClientConfigStage {
            client,
            config,
            output,
            remove,
            binary,
            root,
        } => {
            use praxis::client_config::preflight::{stage_action, StageAction};
            let report = stage_action(
                client,
                &config,
                &output,
                &binary,
                root.as_deref(),
                if remove {
                    StageAction::Remove
                } else {
                    StageAction::Add
                },
            )?;
            emit_line(
                libc::STDOUT_FILENO,
                &serde_json::to_string(&report).map_err(|e| e.to_string())?,
                &cancel,
            )?;
            Ok(0)
        }
        Commands::Mcp { .. } => unreachable!("MCP uses the async adapter"),
        Commands::Exec { .. } => unreachable!("exec runs before the runtime starts"),
        Commands::Run {
            cmd,
            cwd,
            root,
            timeout_ms,
            max_output_bytes,
            json,
        } => {
            let request = workspace(root)?.validate(RunRequest {
                cmd,
                cwd,
                timeout_ms,
                max_output_bytes,
            })?;
            let (result, retained) = if json {
                (praxis::process::run(&request, &cancel), None)
            } else {
                let (result, retained) = praxis::process::run_with_retained(&request, &cancel);
                (result, Some(retained))
            };
            if let Some(retained) = retained {
                emit(libc::STDOUT_FILENO, &retained.stdout, &cancel)?;
                emit(libc::STDERR_FILENO, &retained.stderr, &cancel)?;
                if result.stdout.truncated || result.stderr.truncated {
                    emit_line(
                        libc::STDERR_FILENO,
                        "praxis: output truncated; use --json for counts",
                        &cancel,
                    )?;
                }
                if let Some(error) = &result.error {
                    emit_line(libc::STDERR_FILENO, &format!("praxis: {error}"), &cancel)?;
                }
            } else {
                emit_line(
                    libc::STDOUT_FILENO,
                    &serde_json::to_string(&result).map_err(|e| e.to_string())?,
                    &cancel,
                )?;
            }
            use praxis::contract::Outcome;
            Ok(match result.outcome {
                Outcome::Exited => {
                    if result.error.is_some() {
                        125
                    } else {
                        result.exit_code.unwrap_or(125)
                    }
                }
                Outcome::TimedOut => 124,
                Outcome::Cancelled => 130,
                Outcome::Signaled => 128 + result.signal.unwrap_or(0),
                Outcome::SpawnFailed | Outcome::IoFailed => 125,
            })
        }
        Commands::Batch {
            cmds,
            stdin: _,
            cwd,
            timeout_ms,
            root,
            max_concurrency,
            fail_fast,
        } => {
            let entries = if cmds.is_empty() {
                let input = match read_stdin(&cancel, 1024 * 1024, "batch input exceeds 1 MiB")? {
                    Some(input) => input,
                    None => return Ok(130),
                };
                serde_json::from_slice(&input).map_err(|e| e.to_string())?
            } else {
                cmds.into_iter().map(BatchEntry::Command).collect()
            };
            let jobs = batch_requests(entries, cwd.as_deref(), timeout_ms);
            let plan = praxis::batch::Plan::validate(&workspace(root)?, jobs, max_concurrency)?;
            let results = plan.execute(&cancel, fail_fast);
            emit_line(
                libc::STDOUT_FILENO,
                &serde_json::to_string(&results).map_err(|e| e.to_string())?,
                &cancel,
            )?;
            Ok(if results.iter().all(|r| matches!(&r.outcome, praxis::batch::JobOutcome::Completed {result} if result.success())) { 0 } else { 1 })
        }
    }
}
#[derive(serde::Deserialize)]
#[serde(untagged)]
enum BatchEntry {
    Command(String),
    Shorthand(RunRequest),
    Job(praxis::batch::JobRequest),
}

fn batch_requests(
    entries: Vec<BatchEntry>,
    cwd: Option<&std::path::Path>,
    timeout_ms: Option<u64>,
) -> Vec<praxis::batch::JobRequest> {
    use praxis::batch::JobRequest;
    entries
        .into_iter()
        .enumerate()
        .map(|(index, entry)| {
            let independent = |run| JobRequest {
                id: format!("job-{}", index + 1),
                run,
                after: Vec::new(),
                after_any: Vec::new(),
                inputs: Default::default(),
            };
            let mut job = match entry {
                BatchEntry::Job(job) => job,
                BatchEntry::Command(cmd) => independent(RunRequest {
                    cmd,
                    cwd: None,
                    timeout_ms: None,
                    max_output_bytes: None,
                }),
                BatchEntry::Shorthand(run) => independent(run),
            };
            job.run.cwd = job.run.cwd.or_else(|| cwd.map(std::path::Path::to_owned));
            job.run.timeout_ms = job.run.timeout_ms.or(timeout_ms);
            job
        })
        .collect()
}

fn parse_jsonl_match(value: &str) -> Result<serde_json::Value, String> {
    if value.len() > 16 * 1024 {
        return Err("match JSON exceeds 16 KiB".into());
    }
    serde_json::from_str(value).map_err(|_| "expected a single JSON value".into())
}

fn parse_slice_range(value: &str) -> Result<(usize, usize), String> {
    fn line(value: &str) -> Option<usize> {
        if value.is_empty() || !value.bytes().all(|byte| byte.is_ascii_digit()) {
            return None;
        }
        value.parse::<usize>().ok().filter(|line| *line != 0)
    }

    let (first, last) = value.split_once(':').unwrap_or((value, value));
    match (line(first), line(last)) {
        (Some(first), Some(last)) if first <= last => Ok((first, last)),
        _ => Err("expected N or START:END with positive, ordered decimal line numbers".into()),
    }
}

/// Wait for stdin readiness rather than blocking in read_to_end. Tokio's stdin
/// also uses an uncancellable blocking read, so it is unsuitable here.
fn read_stdin(
    cancel: &praxis::process::Cancellation,
    max_bytes: usize,
    limit_error: &str,
) -> Result<Option<Vec<u8>>, String> {
    use std::io::{Error, ErrorKind};
    let mut input = Vec::new();
    let mut chunk = [0u8; 8192];
    loop {
        if cancel.is_cancelled() {
            return Ok(None);
        }
        // Darwin poll can report POLLNVAL for /dev/null. select handles
        // that common EOF source and only needs to watch descriptor zero.
        let ready = unsafe {
            let mut fds: libc::fd_set = std::mem::zeroed();
            libc::FD_SET(libc::STDIN_FILENO, &mut fds);
            let mut timeout = libc::timeval {
                tv_sec: 0,
                tv_usec: 20_000,
            };
            libc::select(
                libc::STDIN_FILENO + 1,
                &mut fds,
                std::ptr::null_mut(),
                std::ptr::null_mut(),
                &mut timeout,
            )
        };
        if ready < 0 {
            let error = Error::last_os_error();
            if error.kind() == ErrorKind::Interrupted {
                continue;
            }
            return Err(error.to_string());
        }
        if ready == 0 {
            continue;
        }
        // Read at most one byte past the limit to distinguish exact-size EOF.
        let remaining = max_bytes - input.len();
        let len = chunk.len().min(remaining.saturating_add(1));
        let n = unsafe { libc::read(libc::STDIN_FILENO, chunk.as_mut_ptr().cast(), len) };
        if n < 0 {
            let error = Error::last_os_error();
            if matches!(error.kind(), ErrorKind::Interrupted | ErrorKind::WouldBlock) {
                continue;
            }
            return Err(error.to_string());
        }
        if n == 0 {
            return Ok(Some(input));
        }
        let n = n as usize;
        if n > remaining {
            return Err(limit_error.into());
        }
        input.extend_from_slice(&chunk[..n]);
    }
}
fn main() {
    let cli = Cli::parse();
    match cli.command {
        Commands::Exec { cmd } => {
            use std::os::unix::process::CommandExt;
            // On success exec never returns. Bash takes over this PID and the
            // caller's cwd, environment, and stdio without a Praxis supervisor.
            let error = std::process::Command::new("/bin/bash")
                .args(["--noprofile", "--norc", "-c"])
                .arg(cmd)
                .exec();
            exit_with_result(Err(format!("cannot exec /bin/bash: {error}")))
        }
        Commands::Mcp { root } => with_runtime(tokio::runtime::Builder::new_multi_thread(), |rt| {
            let root = root
                .map(Ok)
                .unwrap_or_else(std::env::current_dir)
                .map_err(|error| error.to_string())?;
            rt.block_on(praxis::mcp::serve(root))
                .map(|_| 0)
                .map_err(|error| error.to_string())
        }),
        _ => {
            // One-shot CLI drives signals on the main thread while blocking
            // work runs separately; it does not need the MCP worker pool.
            with_runtime(tokio::runtime::Builder::new_current_thread(), |rt| {
                rt.block_on(run_with_signals(cli))
            })
        }
    }
}

fn with_runtime(
    mut builder: tokio::runtime::Builder,
    run: impl FnOnce(&tokio::runtime::Runtime) -> Result<i32, String>,
) -> ! {
    let runtime = builder.enable_all().build();
    exit_with_result(match &runtime {
        Ok(runtime) => run(runtime),
        Err(error) => Err(error.to_string()),
    })
}

fn exit_with_result(result: Result<i32, String>) -> ! {
    let code = match result {
        Ok(code) => code,
        Err(error) => {
            // Startup/MCP errors have no CLI cancellation worker. Never block
            // shutdown indefinitely on an unread diagnostic pipe.
            let _ = write_output(
                libc::STDERR_FILENO,
                format!("praxis: {error}\n").as_bytes(),
                &praxis::process::Cancellation::default(),
                Some(std::time::Instant::now() + std::time::Duration::from_millis(100)),
            );
            2
        }
    };
    std::process::exit(code);
}
async fn run_with_signals(cli: Cli) -> Result<i32, String> {
    use tokio::signal::unix::{signal, SignalKind};
    let mut interrupt = signal(SignalKind::interrupt()).map_err(|e| e.to_string())?;
    let mut terminate = signal(SignalKind::terminate()).map_err(|e| e.to_string())?;
    let cancel = praxis::process::Cancellation::default();
    let worker_cancel = cancel.clone();
    let mut worker =
        tokio::task::spawn_blocking(move || match execute(cli, worker_cancel.clone()) {
            Ok(code) => Ok(code),
            Err(error) => {
                emit_line(
                    libc::STDERR_FILENO,
                    &format!("praxis: {error}"),
                    &worker_cancel,
                )?;
                Ok(2)
            }
        });
    tokio::select! {
        result = &mut worker => result.map_err(|e| e.to_string())?,
        _ = interrupt.recv() => { cancel.cancel(); let _ = worker.await.map_err(|e| e.to_string())?; Ok(130) }
        _ = terminate.recv() => { cancel.cancel(); let _ = worker.await.map_err(|e| e.to_string())?; Ok(143) }
    }
}

#[cfg(test)]
mod output_tests {
    use super::*;
    use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};

    #[test]
    fn restores_flags_on_success_cancellation_and_error() {
        for nonblocking in [false, true] {
            let mut fds = [-1; 2];
            assert_eq!(unsafe { libc::pipe(fds.as_mut_ptr()) }, 0);
            let reader = unsafe { OwnedFd::from_raw_fd(fds[0]) };
            let writer = unsafe { OwnedFd::from_raw_fd(fds[1]) };
            let fd = writer.as_raw_fd();
            let duplicate = unsafe { OwnedFd::from_raw_fd(libc::dup(fd)) };
            assert_eq!(
                unsafe {
                    libc::fcntl(
                        fd,
                        libc::F_SETFL,
                        if nonblocking { libc::O_NONBLOCK } else { 0 },
                    )
                },
                0
            );
            // Darwin adds an internal "was written" flag after the first write;
            // establish that state before comparing restored F_GETFL values.
            assert_eq!(unsafe { libc::write(fd, b"x".as_ptr().cast(), 1) }, 1);
            let original = unsafe { libc::fcntl(fd, libc::F_GETFL) };
            let cancel = praxis::process::Cancellation::default();
            emit(fd, b"ok", &cancel).unwrap();
            assert_eq!(unsafe { libc::fcntl(fd, libc::F_GETFL) }, original);
            assert_eq!(
                unsafe { libc::fcntl(duplicate.as_raw_fd(), libc::F_GETFL) },
                original
            );
            cancel.cancel();
            emit(fd, b"cancelled", &cancel).unwrap();
            assert_eq!(unsafe { libc::fcntl(fd, libc::F_GETFL) }, original);
            assert_eq!(
                unsafe { libc::fcntl(duplicate.as_raw_fd(), libc::F_GETFL) },
                original
            );
            drop(reader);
            assert!(emit(fd, b"broken", &praxis::process::Cancellation::default()).is_err());
            assert_eq!(unsafe { libc::fcntl(fd, libc::F_GETFL) }, original);
            assert_eq!(
                unsafe { libc::fcntl(duplicate.as_raw_fd(), libc::F_GETFL) },
                original
            );
        }
    }
}
