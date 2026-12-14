//! Bounded, literal search of one regular UTF-8 file (no shell or regex).
use crate::bounded_text::{json_len, open, size_report, Lines, ENVELOPE};
pub use crate::bounded_text::{Options, StopReason};
use serde::Serialize;
use std::{io::Read, path::Path};

const MAX_PATTERN_BYTES: usize = 4096;

#[derive(Debug, Serialize)]
pub struct Match {
    pub line: usize,
    pub text: String,
}

#[derive(Debug, Serialize)]
pub struct Report {
    pub schema_version: u8,
    pub complete: bool,
    pub stop_reason: StopReason,
    pub bytes_scanned: usize,
    pub lines_scanned: usize,
    pub error_line: Option<usize>,
    pub output_bytes: usize,
    pub matches: Vec<Match>,
}

pub fn read_file(path: &Path, pattern: &str, options: &Options) -> Result<Report, String> {
    if pattern.is_empty() || pattern.len() > MAX_PATTERN_BYTES || pattern.contains(['\r', '\n']) {
        return Err("text-search pattern must be 1..4096 UTF-8 bytes without CR or LF".into());
    }
    scan(open(path, options, "text-search")?, pattern, *options)
}

fn scan(input: impl Read, pattern: &str, options: Options) -> Result<Report, String> {
    let mut lines = Lines::new(input, options);
    let mut remaining = options.max_output_bytes - ENVELOPE;
    let mut matches = Vec::new();
    let stop_reason = loop {
        let (line, text) = match lines.next() {
            Ok(item) => item,
            Err(reason) => break reason,
        };
        let content = text
            .strip_suffix('\n')
            .map_or(text, |body| body.strip_suffix('\r').unwrap_or(body));
        if !content.contains(pattern) {
            continue;
        }
        if text.len() > remaining {
            break StopReason::OutputLimit;
        }
        let found = Match {
            line,
            text: text.into(),
        };
        let cost = json_len(&found)? + 1; // include a separator even for the first entry
        if cost > remaining {
            break StopReason::OutputLimit;
        }
        remaining -= cost;
        matches.push(found);
    };
    size_report(
        Report {
            schema_version: 1,
            complete: stop_reason == StopReason::Eof,
            stop_reason,
            bytes_scanned: lines.bytes_scanned,
            lines_scanned: lines.lines_scanned,
            error_line: stop_reason.is_error().then_some(lines.lines_scanned + 1),
            output_bytes: 0,
            matches,
        },
        |report| &mut report.output_bytes,
        options.max_output_bytes,
    )
}
