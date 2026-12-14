//! Reversible run-length encoding of adjacent identical physical UTF-8 lines.
//! No diagnostic classification or escape stripping; reconstruct the accepted
//! prefix by repeating each run's exact text `count` times in order.
use crate::bounded_text::{json_len, open, size_report, Lines, ENVELOPE};
pub use crate::bounded_text::{Options, StopReason};
use serde::Serialize;
use std::{io::Read, path::Path};

#[derive(Debug, Serialize)]
pub struct LineRun {
    pub line: usize,
    pub count: usize,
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
    pub runs: Vec<LineRun>,
}

/// Regular files only; symlinks to regular files are accepted. Filesystem IO
/// may block, and neither a transactional snapshot nor confinement is promised.
pub fn read_file(path: &Path, options: &Options) -> Result<Report, String> {
    scan(open(path, options, "compact")?, *options)
}

fn scan(input: impl Read, options: Options) -> Result<Report, String> {
    let mut lines = Lines::new(input, options);
    let mut runs: Vec<LineRun> = Vec::new();
    let mut remaining = options.max_output_bytes - ENVELOPE;
    let stop_reason = loop {
        let (line, text) = match lines.next() {
            Ok(line) => line,
            Err(reason) => break reason,
        };
        if let Some(last) = runs.last_mut().filter(|last| last.text == text) {
            let next = last.count + 1;
            // Compare digit counts only. Do not reserialize a potentially large
            // retained string for every exact repeat.
            let growth = (next.ilog10() - last.count.ilog10()) as usize;
            if growth > remaining {
                break StopReason::OutputLimit;
            }
            remaining -= growth;
            last.count = next;
        } else {
            if text.len() > remaining {
                break StopReason::OutputLimit;
            }
            let run = LineRun {
                line,
                count: 1,
                text: text.into(),
            };
            let cost = json_len(&run)? + 1; // conservatively reserve the comma
            if cost > remaining {
                break StopReason::OutputLimit;
            }
            remaining -= cost;
            runs.push(run);
        }
    };
    size_report(
        Report {
            schema_version: 2,
            complete: stop_reason == StopReason::Eof,
            stop_reason,
            bytes_scanned: lines.bytes_scanned,
            lines_scanned: lines.lines_scanned,
            error_line: stop_reason.is_error().then_some(lines.lines_scanned + 1),
            output_bytes: 0,
            runs,
        },
        |report| &mut report.output_bytes,
        options.max_output_bytes,
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn decimal_growth_cannot_exceed_budget() {
        let text = "error\n";
        let cost = json_len(&LineRun {
            line: 1,
            count: 1,
            text: text.into(),
        })
        .unwrap()
            + 1;
        let input = text.repeat(100);
        let r = scan(
            input.as_bytes(),
            Options {
                max_output_bytes: ENVELOPE + cost + 1,
                ..Options::default()
            },
        )
        .unwrap();
        assert_eq!(r.stop_reason, StopReason::OutputLimit);
        assert_eq!(r.runs.len(), 1);
        assert_eq!(r.runs[0].count, 99);
        assert_eq!(r.lines_scanned, 100);
        assert_eq!(r.bytes_scanned, input.len());
    }

    #[test]
    fn large_adjacent_runs_stay_small_across_read_chunks() {
        let input = "\n".repeat(64 * 1024);
        let r = scan(input.as_bytes(), Options::default()).unwrap();
        assert!(r.complete);
        assert_eq!(r.runs.len(), 1);
        assert_eq!(r.runs[0].count, input.len());
        assert_eq!(r.runs[0].text, "\n");
        assert!(r.output_bytes < 512);
    }
}
