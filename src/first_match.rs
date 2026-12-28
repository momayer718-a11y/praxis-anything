//! Literal first occurrence in a bounded UTF-8 log. Completion is query-local.
use crate::bounded_text::{json_len, open, Lines};
pub use crate::bounded_text::{Options, StopReason};
use serde_json::{json, Value};
use std::path::Path;

pub fn read_file(path: &Path, literal: &str, options: &Options) -> Result<(Value, i32), String> {
    if literal.is_empty() || literal.contains(['\n', '\r']) {
        return Err("expected a nonempty single-line literal".into());
    }
    let mut lines = Lines::new(open(path, options, "first-match")?, *options);
    let (reason, status) = loop {
        let start = lines.bytes_scanned;
        match lines.next() {
            Ok((line, text)) => {
                let Some(column) = text.find(literal) else {
                    continue;
                };
                if text.len() > options.max_output_bytes {
                    break (StopReason::OutputLimit, 3);
                }
                let entry = json!({"line":line,"byte_offset":start + column,"text":text});
                let report = json!({"schema_version":2,"stop_reason":"match","complete":true,"match":entry,"bytes_scanned":lines.bytes_scanned});
                if json_len(&report)? <= options.max_output_bytes {
                    return Ok((report, 0));
                }
                break (StopReason::OutputLimit, 3);
            }
            Err(reason) => {
                break (
                    reason,
                    if reason.is_error() {
                        1
                    } else if reason == StopReason::Eof {
                        0
                    } else {
                        3
                    },
                )
            }
        }
    };
    Ok((
        json!({"schema_version":2,"stop_reason":reason,"complete":reason==StopReason::Eof,"match":null,"bytes_scanned":lines.bytes_scanned,"lines_scanned":lines.lines_scanned}),
        status,
    ))
}
