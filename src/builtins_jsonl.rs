//! Bounded, read-only JSONL operations. See `jsonl help` / `jsonl describe`.
use std::collections::HashSet;
use std::fs::{File, OpenOptions};
use std::io::{self, BufRead, BufReader, Read, Write};
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};

use deno_task_shell::{ExecuteResult, ShellCommand, ShellCommandContext, ShellPipeReader};
use futures::{future::LocalBoxFuture, FutureExt};
use serde_json::{json, Value};

use crate::shell::{arg_strings, ExecCtx, PathAccess};

const LINE_DEFAULT: usize = 1024 * 1024;
const LINE_MAX: usize = 16 * 1024 * 1024;
const STATE_DEFAULT: usize = 64 * 1024 * 1024;
const STATE_MAX: usize = 256 * 1024 * 1024;
const UNIQUE_DEFAULT: usize = 100_000;
const UNIQUE_MAX: usize = 1_000_000;
const HELP: &str = "jsonl: read-only, strict UTF-8 JSON Lines\n\
Usage: jsonl help | --help | describe\n\
       jsonl validate|count|unique [OPTIONS] [FILE|-]\n\
       jsonl select --pointer POINTER [OPTIONS] [FILE|-]\n\
Omitted FILE or '-' reads stdin; at most one file; '--' ends options.\n\
All operations: --max-line-bytes N (default 1048576, max 16777216).\n\
unique only: --max-unique N (default 100000, max 1000000),\n\
             --max-state-bytes N (default 67108864, max 268435456).\n\
Positive limits only. Line limit includes CR before LF, excludes LF.\n\
One complete JSON value per line; blank/whitespace-only lines, BOM, invalid\n\
UTF-8 and non-finite/out-of-range numbers rejected. Empty input is valid.\n\
CRLF and final line without LF accepted. JSON nesting uses serde_json limits.\n\
validate emits {\"valid\":true,\"records\":N}; count emits N, after full success.\n\
select emits one compact JSON value per record; RFC6901 pointer (empty = root),\n\
missing fields are errors. Duplicate object keys use last value, as serde_json.\n\
select uses serde_json numeric representation (i64/u64/f64); decimal precision\n\
may round. Do not use select to preserve arbitrary precision numbers.\n\
unique preserves first-seen input lines, ignoring object key order and JSON\n\
whitespace, comparing decoded strings and ordered arrays. Number tokens compare\n\
exactly: 1, 1.0, 1e0 are distinct. Duplicate object keys use last value.\n\
No semantic/fuzzy deduplication. State budget counts canonical key bytes + 64\n\
bytes per key (accounting bound, not a process RSS bound), plus item count.\n\
Errors report 1-based input line; select/unique may already have emitted a\n\
valid prefix. Check exit status: 0 success, 1 data/IO/limit, 2 usage, 124 cancelled.\n\
Only regular files with UTF-8 canonical paths accepted. No file writes;\n\
shell redirection is separate.\n\
Cancellation checked between chunks/records; a blocked stdin read or output\n\
write cannot be interrupted here. Root fence is not an OS sandbox.\n";

pub(crate) struct JsonlCommand {
    pub(crate) ctx: ExecCtx,
}

impl ShellCommand for JsonlCommand {
    fn execute(&self, context: ShellCommandContext) -> LocalBoxFuture<'static, ExecuteResult> {
        self.ctx.stats.used_builtin.store(true, Ordering::Relaxed);
        let ctx = self.ctx.clone();
        async move {
            let args = arg_strings(&context.args);
            let cwd = context.state.cwd().clone();
            let mut stdout = PipeWriter(context.stdout);
            let mut stderr = context.stderr;
            let code = tokio::task::spawn_blocking(move || {
                let result = run(&args, &cwd, &ctx, context.stdin, &mut stdout);
                match result {
                    Ok(()) => 0,
                    Err((code, message)) => {
                        let _ = stderr.write_all(format!("jsonl: {message}\n").as_bytes());
                        code
                    }
                }
            })
            .await
            .unwrap_or(1);
            ExecuteResult::from_exit_code(code)
        }
        .boxed_local()
    }
}

#[derive(Debug)]
struct Options {
    op: String,
    file: Option<String>,
    pointer: Option<String>,
    line: usize,
    items: usize,
    state: usize,
}

fn pointer_valid(s: &str) -> bool {
    if !s.is_empty() && !s.starts_with('/') {
        return false;
    }
    let mut chars = s.chars();
    while let Some(c) = chars.next() {
        if c == '~' && !matches!(chars.next(), Some('0' | '1')) {
            return false;
        }
    }
    true
}

fn parse(args: &[String]) -> Result<Options, String> {
    let op = args.first().ok_or("expected operation; use jsonl help")?;
    if !matches!(op.as_str(), "validate" | "count" | "select" | "unique") {
        return Err(format!("unknown operation '{op}'; use jsonl help"));
    }
    let mut o = Options {
        op: op.clone(),
        file: None,
        pointer: None,
        line: LINE_DEFAULT,
        items: UNIQUE_DEFAULT,
        state: STATE_DEFAULT,
    };
    let mut i = 1;
    let mut end = false;
    let mut seen = HashSet::new();
    while i < args.len() {
        let a = &args[i];
        if !end && a == "--" {
            end = true;
            i += 1;
            continue;
        }
        if !end && a.starts_with('-') && a != "-" {
            if !seen.insert(a.clone()) {
                return Err(format!("duplicate option {a}"));
            }
            if !matches!(
                a.as_str(),
                "--pointer" | "--max-line-bytes" | "--max-unique" | "--max-state-bytes"
            ) {
                return Err(format!("unsupported option {a}"));
            }
            i += 1;
            let value = args
                .get(i)
                .ok_or_else(|| format!("missing value for {a}"))?;
            if a == "--pointer" {
                if op != "select" || !pointer_valid(value) {
                    return Err("--pointer requires select and a valid JSON pointer".into());
                }
                o.pointer = Some(value.clone());
            } else {
                if a != "--max-line-bytes" && op != "unique" {
                    return Err(format!("{a} requires unique"));
                }
                let max = match a.as_str() {
                    "--max-line-bytes" => LINE_MAX,
                    "--max-unique" => UNIQUE_MAX,
                    _ => STATE_MAX,
                };
                let n = value
                    .parse::<usize>()
                    .map_err(|_| format!("invalid limit for {a}"))?;
                if n == 0 || n > max {
                    return Err(format!("{a} must be in 1..={max}"));
                }
                match a.as_str() {
                    "--max-line-bytes" => o.line = n,
                    "--max-unique" => o.items = n,
                    _ => o.state = n,
                }
            }
        } else if o.file.replace(a.clone()).is_some() {
            return Err("expected at most one input file".into());
        }
        i += 1;
    }
    if op == "select" && o.pointer.is_none() {
        return Err("select requires --pointer".into());
    }
    Ok(o)
}

fn describe() -> Value {
    json!({"name":"jsonl", "version":1,"operations":["validate","count","select","unique"],
        "input":{"sources":["stdin","one_regular_file"],"encoding":"strict UTF-8","blank_lines":"error","empty_input":"valid","crlf":true,"final_lf_required":false},
        "options":{"--pointer":{"operation":"select","required":true,"syntax":"RFC6901","missing":"error"},
            "--max-line-bytes":{"default":LINE_DEFAULT,"maximum":LINE_MAX,"minimum":1},
            "--max-unique":{"operation":"unique","default":UNIQUE_DEFAULT,"maximum":UNIQUE_MAX,"minimum":1},
            "--max-state-bytes":{"operation":"unique","default":STATE_DEFAULT,"maximum":STATE_MAX,"minimum":1}},
        "output":{"validate":"JSON object: valid, records","count":"decimal count plus LF","select":"compact JSONL","unique":"first-seen original lines plus LF","partial_output_on_error":true},
        "unique":{"stable":true,"semantic":false,"object_order":"ignored","array_order":"significant","strings":"decoded","numbers":"exact lexical tokens","duplicate_object_keys":"last wins","state_accounting":"canonical key bytes + 64 per key; not RSS"},
        "select_numbers":"serde_json i64/u64/f64; precision may round", "writes_files":false,
        "exit_codes":{"success":0,"data_io_limit":1,"usage":2,"cancelled":124},"help":HELP})
}

struct PipeWriter(deno_task_shell::ShellPipeWriter);
impl Write for PipeWriter {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        self.0.write_all(buf)?;
        Ok(buf.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

struct PipeReader(ShellPipeReader);
impl Read for PipeReader {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        self.0.read(buf)
    }
}

fn open_input(cwd: &Path, raw: &str, ctx: &ExecCtx) -> Result<File, String> {
    let path = ctx.resolve_path(cwd, raw, PathAccess::Read)?;
    // Re-resolve the canonical target through the fence, then refuse a final symlink
    // race on Unix. Like the existing fence, this is not a race-proof OS sandbox.
    let canonical = std::fs::canonicalize(path).map_err(|e| e.to_string())?;
    let raw_canonical = canonical
        .to_str()
        .ok_or("canonical input path must be UTF-8")?;
    let path = ctx.resolve_path(cwd, raw_canonical, PathAccess::Read)?;
    let mut options = OpenOptions::new();
    options.read(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.custom_flags(libc::O_NONBLOCK | libc::O_NOFOLLOW);
    }
    let file = options.open(path).map_err(|e| e.to_string())?;
    if !file.metadata().map_err(|e| e.to_string())?.is_file() {
        return Err("input must be a regular file".into());
    }
    Ok(file)
}

type Failure = (i32, String);
fn run(
    args: &[String],
    cwd: &Path,
    ctx: &ExecCtx,
    stdin: ShellPipeReader,
    out: &mut dyn Write,
) -> Result<(), Failure> {
    if args.len() == 1 && matches!(args[0].as_str(), "help" | "--help" | "describe") {
        let text = if args[0] == "describe" {
            format!("{}\n", describe())
        } else {
            HELP.into()
        };
        return out
            .write_all(text.as_bytes())
            .map_err(|e| (1, e.to_string()));
    }
    let o = parse(args).map_err(|e| (2, e))?;
    if ctx.stats.abort_flag.load(Ordering::Relaxed) {
        return Err((124, "line 1: cancelled".into()));
    }
    let input: Box<dyn Read> = match o.file.as_deref() {
        None | Some("-") => Box::new(PipeReader(stdin)),
        Some(raw) => Box::new(open_input(cwd, raw, ctx).map_err(|e| (1, format!("line 1: {e}")))?),
    };
    process(BufReader::new(input), out, &o, &ctx.stats.abort_flag)
}

// Encode string and numeric tokens into separate tagged string namespaces, then
// let serde_json sort object keys. Numeric lexemes are never converted to f64.
fn unique_key(line: &str) -> Result<Vec<u8>, String> {
    let bytes = line.as_bytes();
    let mut encoded = String::with_capacity(line.len());
    let mut i = 0;
    while i < bytes.len() {
        match bytes[i] {
            b'"' => {
                let start = i;
                i += 1;
                while i < bytes.len() {
                    if bytes[i] == b'\\' {
                        i += 2;
                    } else if bytes[i] == b'"' {
                        i += 1;
                        break;
                    } else {
                        i += 1;
                    }
                }
                let s: String = serde_json::from_str(&line[start..i]).map_err(|e| e.to_string())?;
                encoded
                    .push_str(&serde_json::to_string(&format!("s{s}")).map_err(|e| e.to_string())?);
            }
            b'-' | b'0'..=b'9' => {
                let start = i;
                while i < bytes.len()
                    && matches!(bytes[i], b'-' | b'+' | b'.' | b'e' | b'E' | b'0'..=b'9')
                {
                    i += 1;
                }
                encoded.push('"');
                encoded.push('n');
                encoded.push_str(&line[start..i]);
                encoded.push('"');
            }
            c => {
                encoded.push(c as char);
                i += 1;
            }
        }
    }
    let value: Value = serde_json::from_str(&encoded).map_err(|e| e.to_string())?;
    serde_json::to_vec(&value).map_err(|e| e.to_string())
}

fn process(
    mut input: impl BufRead,
    out: &mut dyn Write,
    o: &Options,
    cancel: &AtomicBool,
) -> Result<(), Failure> {
    let mut line = Vec::new();
    let mut records = 0u64;
    let mut keys = HashSet::new();
    let mut state = 0usize;
    loop {
        let number = records + 1;
        let fail = |msg: String| (1, format!("line {number}: {msg}"));
        line.clear();
        let mut saw_input = false;
        loop {
            if cancel.load(Ordering::Relaxed) {
                return Err((124, format!("line {number}: cancelled")));
            }
            let buf = input.fill_buf().map_err(|e| fail(e.to_string()))?;
            if buf.is_empty() {
                break;
            }
            saw_input = true;
            let newline = buf.iter().position(|b| *b == b'\n');
            let n = newline.unwrap_or(buf.len());
            if n > o.line.saturating_sub(line.len()) {
                return Err(fail("maximum line bytes exceeded".into()));
            }
            line.extend_from_slice(&buf[..n]);
            input.consume(n + usize::from(newline.is_some()));
            if newline.is_some() {
                break;
            }
        }
        if !saw_input {
            return finish(out, records, o);
        }
        if line.iter().all(|b| b.is_ascii_whitespace()) {
            return Err(fail("blank lines are not allowed".into()));
        }
        let text = std::str::from_utf8(&line).map_err(|e| fail(format!("invalid UTF-8: {e}")))?;
        let value: Value =
            serde_json::from_str(text).map_err(|e| fail(format!("invalid JSON: {e}")))?;
        if cancel.load(Ordering::Relaxed) {
            return Err((124, format!("line {number}: cancelled")));
        }
        match o.op.as_str() {
            "select" => {
                let pointer = o.pointer.as_deref().unwrap_or("");
                let selected = value
                    .pointer(pointer)
                    .ok_or_else(|| fail(format!("missing JSON pointer {pointer:?}")))?;
                serde_json::to_writer(&mut *out, selected).map_err(|e| fail(e.to_string()))?;
                out.write_all(b"\n").map_err(|e| fail(e.to_string()))?;
            }
            "unique" => {
                let key = unique_key(text).map_err(fail)?;
                if !keys.contains(&key) {
                    let cost = key
                        .len()
                        .checked_add(64)
                        .ok_or_else(|| fail("state limit exceeded".into()))?;
                    if keys.len() >= o.items || cost > o.state.saturating_sub(state) {
                        return Err(fail("unique state limit exceeded".into()));
                    }
                    state += cost;
                    keys.insert(key);
                    out.write_all(text.strip_suffix('\r').unwrap_or(text).as_bytes())
                        .map_err(|e| fail(e.to_string()))?;
                    out.write_all(b"\n").map_err(|e| fail(e.to_string()))?;
                }
            }
            _ => {}
        }
        records += 1;
    }
}

fn finish(out: &mut dyn Write, records: u64, o: &Options) -> Result<(), Failure> {
    let result = match o.op.as_str() {
        "count" => writeln!(out, "{records}"),
        "validate" => writeln!(out, "{{\"valid\":true,\"records\":{records}}}"),
        _ => Ok(()),
    };
    result.map_err(|e| (1, format!("line {}: {e}", records + 1)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::shell::{run_command, run_command_with_root};

    fn invoke(args: &[&str], data: &[u8]) -> (Result<(), Failure>, String) {
        let options = parse(&args.iter().map(|s| s.to_string()).collect::<Vec<_>>()).unwrap();
        let mut out = Vec::new();
        let result = process(
            io::Cursor::new(data),
            &mut out,
            &options,
            &AtomicBool::new(false),
        );
        (result, String::from_utf8(out).unwrap())
    }

    #[test]
    fn counts_and_validates_complete_streams() {
        assert_eq!(invoke(&["count"], b"1\r\n{\"x\":2}").1, "2\n");
        assert_eq!(
            invoke(&["validate"], b"").1,
            "{\"valid\":true,\"records\":0}\n"
        );
        assert_eq!(
            invoke(&["validate"], b"null\n").1,
            "{\"valid\":true,\"records\":1}\n"
        );
    }

    #[test]
    fn strict_lines_and_utf8() {
        for data in [
            b"\n".as_slice(),
            b" \t\r\n",
            b"\xef\xbb\xbf{}\n",
            b"\xff\n",
            b"{} {}\n",
            b"1e999\n",
            b"NaN\n",
        ] {
            let (r, out) = invoke(&["count"], data);
            assert!(r.unwrap_err().1.contains("line 1"));
            assert!(out.is_empty());
        }
        assert!(invoke(&["count"], b"1\n\n")
            .0
            .unwrap_err()
            .1
            .contains("line 2"));
    }

    #[test]
    fn pointers_and_partial_output() {
        let (r, out) = invoke(
            &["select", "--pointer", "/a~1b/~0/0"],
            b"{\"a/b\":{\"~\":[null]}}\n{}\n",
        );
        assert_eq!(out, "null\n");
        assert!(r.unwrap_err().1.contains("line 2: missing"));
        assert_eq!(invoke(&["select", "--pointer", ""], b"true").1, "true\n");
    }

    #[test]
    fn stable_unique_structural_keys_and_exact_numbers() {
        let input = b"{\"z\":{\"b\":2,\"a\":1},\"s\":\"a\"}\n{\"s\":\"\\u0061\",\"z\":{\"a\":1,\"b\":2}}\n1\n1.0\n1e0\n9007199254740993.0\n9007199254740992.0\n";
        let (r, out) = invoke(&["unique"], input);
        r.unwrap();
        assert_eq!(out.lines().count(), 6);
        assert!(out.starts_with("{\"z\""));
        assert_eq!(
            invoke(&["unique"], b"{\"a\":1,\"a\":2}\n{\"a\":2}\n")
                .1
                .lines()
                .count(),
            1
        );
        assert_eq!(
            invoke(
                &["unique"],
                "\"汉字\"\n\"\\u6c49字\"\n[1,2]\n[2,1]\n".as_bytes()
            )
            .1
            .lines()
            .count(),
            3
        );
        assert_eq!(
            unique_key(r#"{"a":1,"\u0061":2}"#).unwrap(),
            unique_key(r#"{"a":2}"#).unwrap()
        );
        assert_ne!(unique_key("1").unwrap(), unique_key("\"n1\"").unwrap());
    }

    #[test]
    fn resource_limits_and_usage() {
        assert!(invoke(&["count", "--max-line-bytes", "2"], b"123\n")
            .0
            .is_err());
        assert!(invoke(&["count", "--max-line-bytes", "2"], b"12\n")
            .0
            .is_ok());
        let (r, out) = invoke(&["unique", "--max-unique", "1"], b"1\n1\n2\n");
        assert!(r.unwrap_err().1.contains("line 3"));
        assert_eq!(out, "1\n");
        assert!(invoke(&["unique", "--max-state-bytes", "1"], b"1")
            .0
            .is_err());
        for args in [
            vec!["select"],
            vec!["select", "--pointer", "a"],
            vec!["select", "--pointer", "/a~2"],
            vec!["count", "a", "b"],
            vec!["count", "--max-unique", "2"],
            vec!["count", "--max-line-bytes", "0"],
        ] {
            assert!(parse(&args.iter().map(|s| s.to_string()).collect::<Vec<_>>()).is_err());
        }
    }

    #[test]
    fn cancellation_and_describe() {
        let o = parse(&["count".into()]).unwrap();
        let r = process(
            io::Cursor::new(b"1\n"),
            &mut Vec::new(),
            &o,
            &AtomicBool::new(true),
        );
        assert_eq!(r.unwrap_err().0, 124);
        assert_eq!(describe()["name"], "jsonl");
    }

    #[tokio::test]
    async fn shell_pipeline_and_help() {
        let result = run_command(
            "printf '1\\n2\\n2\\n' | jsonl unique | jsonl count",
            None,
            Some(5000),
        )
        .await
        .unwrap();
        assert_eq!(result.exit_code, 0, "{}", result.stderr);
        assert_eq!(result.stdout.trim(), "2");
        let result = run_command("jsonl describe", None, Some(5000))
            .await
            .unwrap();
        assert_eq!(result.exit_code, 0);
        assert_eq!(
            serde_json::from_str::<Value>(result.stdout.trim()).unwrap()["name"],
            "jsonl"
        );
    }

    #[tokio::test]
    async fn shell_file_fence_and_redirection() {
        let base = std::env::temp_dir().join(format!(
            "praxis-jsonl-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        let root = base.join("root");
        std::fs::create_dir_all(&root).unwrap();
        std::fs::write(root.join("data.jsonl"), b"{\"x\":1}\n").unwrap();
        std::fs::write(base.join("outside.jsonl"), b"2\n").unwrap();
        let cwd = root.to_string_lossy();
        for cmd in [
            "jsonl count data.jsonl",
            "jsonl select --pointer /x < data.jsonl | jsonl count",
        ] {
            let result = run_command_with_root(cmd, Some(&cwd), Some(5000), Some(&root))
                .await
                .unwrap();
            assert_eq!(result.exit_code, 0, "{}", result.stderr);
            assert_eq!(result.stdout.trim(), "1");
        }
        for cmd in ["jsonl count ../outside.jsonl", "jsonl count ."] {
            let result = run_command_with_root(cmd, Some(&cwd), Some(5000), Some(&root))
                .await
                .unwrap();
            assert_ne!(result.exit_code, 0);
        }
        #[cfg(unix)]
        {
            std::os::unix::fs::symlink(base.join("outside.jsonl"), root.join("link.jsonl"))
                .unwrap();
            let result = run_command_with_root(
                "jsonl count link.jsonl",
                Some(&cwd),
                Some(5000),
                Some(&root),
            )
            .await
            .unwrap();
            assert_ne!(result.exit_code, 0);
            let fifo = root.join("input.fifo");
            let c_path = std::ffi::CString::new(fifo.as_os_str().as_encoded_bytes()).unwrap();
            // SAFETY: c_path is a live NUL-terminated path, mode has no pointers.
            assert_eq!(unsafe { libc::mkfifo(c_path.as_ptr(), 0o600) }, 0);
            let result =
                run_command_with_root("jsonl count input.fifo", Some(&cwd), Some(500), Some(&root))
                    .await
                    .unwrap();
            assert_ne!(result.exit_code, 0);
            assert!(!result.timed_out, "FIFO must be rejected without waiting");
            assert!(result.stderr.contains("regular file"));
        }
        assert!(base.is_absolute() && base.starts_with(std::env::temp_dir()));
        assert!(base
            .file_name()
            .unwrap()
            .to_string_lossy()
            .starts_with("praxis-jsonl-"));
        std::fs::remove_dir_all(&base).unwrap();
    }
}
