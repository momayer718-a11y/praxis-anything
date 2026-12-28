//! Strict, bounded JSONL scanning; independent of shell syntax and filesystem policy.
//! Budgets count logical input bytes (including LF) and the complete compact JSON
//! report, including its envelope. At an exact scan/record boundary we stop
//! conservatively without probing EOF: partial=true does not prove more data exists.
//! Reads may block: adapters own cancellation and nonblocking transport policy.
use serde_json::{json, Value};
use std::io::{BufReader, Read};

#[derive(Debug, Clone, Copy)]
pub enum Operation {
    Validate,
    Count,
    Select,
}
#[derive(Debug, Clone)]
pub struct Match {
    pub pointer: String,
    pub equals: Value,
}
#[derive(Debug, Clone)]
pub struct Options {
    pub operation: Operation,
    /// RFC6901; empty selects the whole value. Missing selections are errors.
    pub pointer: String,
    /// Missing match pointers do not match; comparison uses serde_json equality.
    pub filter: Option<Match>,
    /// Excludes LF, includes CR. Blank lines and BOM are errors.
    pub max_line_bytes: usize,
    pub max_scan_bytes: usize,
    /// Compact report budget, including envelope. At least 512 bytes; 512 bytes
    /// are conservatively reserved for bounded metadata, so payload may stop early.
    pub max_output_bytes: usize,
    /// Maximum matched records; applies to all operations, not just Select.
    pub limit: usize,
}
impl Default for Options {
    fn default() -> Self {
        Self {
            operation: Operation::Select,
            pointer: String::new(),
            filter: None,
            max_line_bytes: 1024 * 1024,
            max_scan_bytes: 16 * 1024 * 1024,
            max_output_bytes: 1024 * 1024,
            limit: 1000,
        }
    }
}
pub(crate) fn valid_pointer(pointer: &str) -> bool {
    if !pointer.is_empty() && !pointer.starts_with('/') {
        return false;
    }
    let mut chars = pointer.chars();
    while let Some(c) = chars.next() {
        if c == '~' && !matches!(chars.next(), Some('0' | '1')) {
            return false;
        }
    }
    true
}
impl Options {
    fn validate(&self) -> Result<(), String> {
        if !(1..=16 * 1024 * 1024).contains(&self.max_line_bytes)
            || !(1..=256 * 1024 * 1024).contains(&self.max_scan_bytes)
            || !(512..=16 * 1024 * 1024).contains(&self.max_output_bytes)
            || !(1..=100_000).contains(&self.limit)
        {
            return Err("invalid budgets: line 1..16MiB, scan 1..256MiB, output 512B..16MiB, limit 1..100000".into());
        }
        if self.pointer.len() > 4096 || !valid_pointer(&self.pointer) {
            return Err("invalid select JSON pointer".into());
        }
        if let Some(filter) = &self.filter {
            if filter.pointer.len() > 4096 || !valid_pointer(&filter.pointer) {
                return Err("invalid match JSON pointer".into());
            }
        }
        Ok(())
    }
}
struct Progress {
    records: Vec<Value>,
    bytes: usize,
    lines: usize,
    matched: usize,
    output: usize,
}
impl Progress {
    fn report(self, stop: &str, error: Option<Value>) -> Value {
        let mut report = json!({"schema_version":2, "complete": stop == "eof", "partial": stop != "eof", "stop_reason": stop,
            "error": error, "bytes_scanned": self.bytes, "records_scanned": self.lines,
            "records_matched": self.matched, "output_bytes": 0, "records": self.records});
        // Include the output_bytes field itself; iterate to its decimal fixed point.
        loop {
            let bytes = serde_json::to_vec(&report)
                .expect("JSON Value serialization")
                .len();
            if report["output_bytes"] == json!(bytes) {
                break;
            }
            report["output_bytes"] = json!(bytes);
        }
        report
    }
    fn line(&mut self, bytes: &[u8], options: &Options) -> Result<Option<&'static str>, Value> {
        let line = self.lines + 1;
        let text =
            std::str::from_utf8(bytes).map_err(|_| json!({"line":line,"kind":"invalid_utf8"}))?;
        let value: Value = serde_json::from_str(text)
            .map_err(|e| json!({"line":line,"column":e.column(),"kind":"invalid_json"}))?;
        self.lines += 1;
        if options
            .filter
            .as_ref()
            .is_some_and(|f| value.pointer(&f.pointer) != Some(&f.equals))
        {
            return Ok(None);
        }
        self.matched += 1;
        if matches!(options.operation, Operation::Select) {
            let selected = value
                .pointer(&options.pointer)
                .ok_or_else(|| json!({"line":line,"kind":"missing_pointer"}))?;
            let record = json!({"line":line,"value":selected});
            // A parsed line and its serialized projection are both bounded by the
            // input line cap (with JSON escaping overhead), never by whole input.
            let size = serde_json::to_vec(&record)
                .expect("JSON Value serialization")
                .len();
            if size + 1 > options.max_output_bytes - 512 - self.output {
                return Ok(Some("output_limit"));
            }
            self.output += size + 1;
            self.records.push(record);
        }
        Ok((self.matched >= options.limit).then_some("record_limit"))
    }
}
/// Invalid options return Err before reading. Data/IO errors return a structured
/// report retaining the valid prefix. Count/Validate never emit record payloads;
/// only complete=true establishes full-input validation/count. Duplicate keys use
/// last value and numbers use serde_json i64/u64/f64, not lexical preservation.
/// records_matched includes the matching record that triggers output_limit or a
/// missing-pointer error; records.len() counts only emitted records. The current
/// buffered byte-at-a-time scanner is correctness-first; throughput is unbenchmarked.
pub fn scan<R: Read>(reader: R, options: &Options) -> Result<Value, String> {
    options.validate()?;
    let report = scan_validated(reader, options);
    if serde_json::to_vec(&report)
        .expect("JSON Value serialization")
        .len()
        > options.max_output_bytes
    {
        return Err("report envelope exceeds output budget".into());
    }
    Ok(report)
}
fn scan_validated<R: Read>(reader: R, options: &Options) -> Value {
    let mut reader = BufReader::with_capacity(8192, reader.take(options.max_scan_bytes as u64));
    let mut progress = Progress {
        records: Vec::new(),
        bytes: 0,
        lines: 0,
        matched: 0,
        output: 0,
    };
    let mut line = Vec::new();
    loop {
        if progress.bytes == options.max_scan_bytes {
            return progress.report("scan_limit", None);
        }
        let mut byte = [0];
        let count = match reader.read(&mut byte) {
            Ok(n) => n,
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(e) => {
                let error = json!({"line":progress.lines+1,"kind":"io","io_kind":format!("{:?}", e.kind())});
                return progress.report("error", Some(error));
            }
        };
        if count == 0 && line.is_empty() {
            return progress.report("eof", None);
        }
        progress.bytes += count;
        if count == 0 || byte[0] == b'\n' {
            match progress.line(&line, options) {
                Ok(Some(stop)) => return progress.report(stop, None),
                Ok(None) => (),
                Err(error) => return progress.report("error", Some(error)),
            }
            line.clear();
            if count == 0 {
                return progress.report("eof", None);
            }
        } else {
            if line.len() == options.max_line_bytes {
                let error = json!({"line":progress.lines+1,"kind":"line_limit"});
                return progress.report("error", Some(error));
            }
            line.push(byte[0]);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn check(input: &[u8], options: Options) -> Value {
        scan(input, &options).unwrap()
    }
    #[test]
    fn strict_lines_and_final_eof() {
        let r = check("{\"x\":\"中文\"}\r\n2".as_bytes(), Options::default());
        assert_eq!(r["complete"], true);
        assert_eq!(r["records_scanned"], 2);
        assert_eq!(r["records"][1]["line"], 2);
        assert_eq!(check(b"", Options::default())["records_scanned"], 0);
    }
    #[test]
    fn invalid_data_preserves_prefix_and_line() {
        for (bytes, kind) in [
            (b"1\n{bad}".as_slice(), "invalid_json"),
            (b"1\n\"\xff\"", "invalid_utf8"),
            (b"1\n\n", "invalid_json"),
            (b"1\n\xef\xbb\xbf2", "invalid_json"),
        ] {
            let r = check(bytes, Options::default());
            assert_eq!(r["error"]["line"], 2);
            assert_eq!(r["error"]["kind"], kind);
            assert_eq!(r["records"].as_array().unwrap().len(), 1);
        }
    }
    #[test]
    fn line_and_scan_bounds() {
        let r = check(
            b"12345\n",
            Options {
                max_line_bytes: 4,
                ..Options::default()
            },
        );
        assert_eq!(r["error"]["kind"], "line_limit");
        assert_eq!(r["bytes_scanned"], 5);
        let r = check(
            b"12345\n",
            Options {
                max_scan_bytes: 3,
                ..Options::default()
            },
        );
        assert_eq!(r["stop_reason"], "scan_limit");
        assert_eq!(r["bytes_scanned"], 3);
        assert_eq!(r["records_scanned"], 0);
        assert_eq!(
            check(
                b"1\n",
                Options {
                    max_scan_bytes: 2,
                    ..Options::default()
                }
            )["complete"],
            false
        );
    }
    #[test]
    fn projection_match_and_record_limit() {
        let r = check(
            b"{\"x\":0}\n{\"x\":1}\n",
            Options {
                pointer: "/x".into(),
                filter: Some(Match {
                    pointer: "/x".into(),
                    equals: json!(1),
                }),
                limit: 1,
                ..Options::default()
            },
        );
        assert_eq!(r["records"][0], json!({"line":2,"value":1}));
        assert_eq!(r["stop_reason"], "record_limit");
        assert_eq!(
            check(
                b"{}",
                Options {
                    pointer: "/x".into(),
                    ..Options::default()
                }
            )["error"]["kind"],
            "missing_pointer"
        );
    }
    #[test]
    fn output_budget_never_emits_partial_record() {
        let size = serde_json::to_vec(&json!({"line":1,"value":1}))
            .unwrap()
            .len();
        let r = check(
            b"1\n2\n",
            Options {
                max_output_bytes: 512 + size + 1,
                ..Options::default()
            },
        );
        assert_eq!(r["records"].as_array().unwrap().len(), 1);
        assert!(r["output_bytes"].as_u64().unwrap() as usize <= 512 + size + 1);
        assert_eq!(r["output_bytes"], serde_json::to_vec(&r).unwrap().len());
        assert_eq!(r["stop_reason"], "output_limit");
        assert_eq!(
            check(
                b"1",
                Options {
                    max_output_bytes: 512,
                    ..Options::default()
                }
            )["records"],
            json!([])
        );
        assert!(scan(
            b"1".as_slice(),
            &Options {
                max_output_bytes: 511,
                ..Options::default()
            }
        )
        .is_err());
    }
    #[test]
    fn adversarial_errors_fit_envelope() {
        let options = Options {
            max_output_bytes: 512,
            ..Options::default()
        };
        let deep = format!("{}0{}", "[".repeat(256), "]".repeat(256));
        let report = scan(deep.as_bytes(), &options).unwrap();
        assert_eq!(report["error"]["kind"], "invalid_json");
        assert!(serde_json::to_vec(&report).unwrap().len() <= 512);
        let report = scan(
            b"{}".as_slice(),
            &Options {
                pointer: format!("/{}", "x".repeat(4095)),
                ..options.clone()
            },
        )
        .unwrap();
        assert_eq!(report["error"]["kind"], "missing_pointer");
        assert!(serde_json::to_vec(&report).unwrap().len() <= 512);
        struct BadReader;
        impl Read for BadReader {
            fn read(&mut self, _: &mut [u8]) -> std::io::Result<usize> {
                Err(std::io::Error::other("x".repeat(100_000)))
            }
        }
        let report = scan(BadReader, &options).unwrap();
        assert_eq!(report["error"]["kind"], "io");
        assert!(serde_json::to_vec(&report).unwrap().len() <= 512);
        assert!(scan(
            BadReader,
            &Options {
                pointer: format!("/{}", "x".repeat(4096)),
                ..options
            }
        )
        .is_err());
    }
    #[test]
    fn count_and_usage() {
        let r = check(
            b"1\n2",
            Options {
                operation: Operation::Count,
                ..Options::default()
            },
        );
        assert_eq!(r["records_scanned"], 2);
        assert_eq!(r["records"], json!([]));
        assert!(scan(
            b"1".as_slice(),
            &Options {
                pointer: "/~2".into(),
                ..Options::default()
            }
        )
        .is_err());
        assert!(scan(
            b"1".as_slice(),
            &Options {
                limit: 0,
                ..Options::default()
            }
        )
        .is_err());
    }
}
