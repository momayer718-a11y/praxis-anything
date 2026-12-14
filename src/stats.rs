//! Aggregate caller-supplied run receipts without collecting usage history.
use crate::bounded_text::{self, Lines, Options, StopReason};
use crate::contract::Outcome;
use serde::{Deserialize, Serialize};
use std::io::Read;
use std::path::Path;

#[derive(Deserialize)]
struct Stream {
    total_bytes: u64,
    truncated: bool,
}

#[derive(Deserialize)]
struct Receipt {
    schema_version: u32,
    outcome: Outcome,
    exit_code: Option<i32>,
    elapsed_ms: u64,
    stdout: Stream,
    stderr: Stream,
}

#[derive(Clone, Copy)]
pub struct Window {
    start_unix_ms: u64,
    end_unix_ms: u64,
}

impl Window {
    /// Fixed durations; no clock reads or local timezone interpretation.
    pub fn ending_at(period: &str, end_unix_ms: u64) -> Result<Self, String> {
        let duration = match period {
            "24h" => 86_400_000,
            "7d" => 604_800_000,
            _ => return Err("stats window must be 24h or 7d".into()),
        };
        let start_unix_ms = end_unix_ms
            .checked_sub(duration)
            .ok_or("stats window begins before Unix epoch")?;
        Ok(Self {
            start_unix_ms,
            end_unix_ms,
        })
    }
}

#[derive(Deserialize)]
struct Timestamp {
    observed_at_unix_ms: u64,
}

#[derive(Serialize)]
struct WindowReport {
    // Decimal strings preserve the full u64 range in JSON clients.
    start_unix_ms: String,
    end_unix_ms: String,
    outside_window_receipts: usize,
}

#[derive(Default, Serialize)]
struct Outcomes {
    success: usize,
    nonzero: usize,
    signaled: usize,
    timed_out: usize,
    cancelled: usize,
    spawn_failed: usize,
    io_failed: usize,
}

#[derive(Serialize)]
pub struct Report {
    schema_version: u32,
    complete: bool,
    pub stop_reason: &'static str,
    pub error_line: Option<usize>,
    bytes_scanned: usize,
    receipts: usize,
    outcomes: Outcomes,
    // u128 covers the sum even if every bounded line contains u64::MAX.
    // Encode as decimal strings to preserve exact values in JSON clients.
    elapsed_ms: String,
    stdout_bytes: String,
    stderr_bytes: String,
    truncated_receipts: usize,
    #[serde(skip_serializing_if = "Option::is_none")]
    window: Option<WindowReport>,
}

impl Report {
    pub fn exit_code(&self) -> i32 {
        match self.stop_reason {
            "eof" => 0,
            "scan_limit" => 3,
            _ => 1,
        }
    }

    /// A self-contained view: only derived integers and fixed labels reach HTML.
    pub fn to_html(&self) -> String {
        use std::fmt::Write;
        let mut html = String::from(concat!(
            "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">",
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">",
            "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; ",
            "style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'\">",
            "<title>Praxis run receipts</title>",
            "<style>:root{color-scheme:light dark}body{font:1rem system-ui,sans-serif;",
            "max-width:44rem;margin:2rem auto;padding:0 1rem}table{border-collapse:collapse;width:100%}",
            "th,td{padding:.45rem;border-bottom:1px solid;text-align:left}td{text-align:right;",
            "font-variant-numeric:tabular-nums}</style></head><body><main>",
            "<h1>Praxis run receipts</h1>"
        ));
        let status = match self.stop_reason {
            "eof" => "Complete: end of input.",
            "scan_limit" => "Partial: scan budget reached.",
            "line_limit" => "Partial: line exceeds its byte limit.",
            "invalid_utf8" => "Partial: invalid UTF-8.",
            "invalid_receipt" => "Partial: invalid run receipt.",
            "invalid_timestamp" => "Partial: missing or invalid observation timestamp.",
            "unsupported_schema" => "Partial: unsupported receipt schema.",
            _ => "Partial: input read failed.",
        };
        write!(html, "<p><strong>{status}</strong>").unwrap();
        if let Some(line) = self.error_line {
            write!(html, " Error at line {line}.").unwrap();
        }
        html.push_str("</p><p>Only completely read, valid receipts are counted. Elapsed time is a sum, not wall time.</p>");
        if let Some(window) = &self.window {
            write!(html, "<p>Observation window (Unix milliseconds, both endpoints included): {}–{}. Valid receipts outside window: {}.</p>", window.start_unix_ms, window.end_unix_ms, window.outside_window_receipts).unwrap();
        }
        for (title, rows) in [
            (
                "Totals",
                [
                    ("Run receipts", self.receipts.to_string()),
                    ("Input bytes scanned", self.bytes_scanned.to_string()),
                    ("Elapsed milliseconds", self.elapsed_ms.clone()),
                    ("Observed stdout bytes", self.stdout_bytes.clone()),
                    ("Observed stderr bytes", self.stderr_bytes.clone()),
                    (
                        "Receipts with truncation",
                        self.truncated_receipts.to_string(),
                    ),
                ]
                .as_slice(),
            ),
            (
                "Outcomes",
                [
                    ("Succeeded", self.outcomes.success.to_string()),
                    ("Nonzero exit", self.outcomes.nonzero.to_string()),
                    ("Signaled", self.outcomes.signaled.to_string()),
                    ("Timed out", self.outcomes.timed_out.to_string()),
                    ("Cancelled", self.outcomes.cancelled.to_string()),
                    ("Spawn failed", self.outcomes.spawn_failed.to_string()),
                    ("I/O failed", self.outcomes.io_failed.to_string()),
                ]
                .as_slice(),
            ),
        ] {
            write!(html, "<h2>{title}</h2><table aria-label=\"{title}\"><thead><tr><th scope=\"col\">Metric</th><th scope=\"col\">Count</th></tr></thead><tbody>").unwrap();
            for (label, value) in rows {
                write!(
                    html,
                    "<tr><th scope=\"row\">{label}</th><td>{value}</td></tr>"
                )
                .unwrap();
            }
            html.push_str("</tbody></table>");
        }
        html.push_str("</main></body></html>");
        html
    }
}

pub fn read_file(
    path: &Path,
    max_scan_bytes: usize,
    max_line_bytes: usize,
) -> Result<Report, String> {
    read_file_with_window(path, max_scan_bytes, max_line_bytes, None)
}

pub fn read_file_with_window(
    path: &Path,
    max_scan_bytes: usize,
    max_line_bytes: usize,
    window: Option<Window>,
) -> Result<Report, String> {
    let options = Options {
        max_scan_bytes,
        max_line_bytes,
        ..Options::default()
    };
    let input = bounded_text::open(path, &options, "stats")?;
    Ok(scan(input, options, window))
}

fn scan(input: impl Read, options: Options, window: Option<Window>) -> Report {
    let mut lines = Lines::new(input, options);
    let mut outside = 0;
    let mut outcomes = Outcomes::default();
    let (mut receipts, mut truncated, mut elapsed, mut stdout, mut stderr) =
        (0, 0, 0u128, 0u128, 0u128);
    let (stop_reason, error_line) = loop {
        let (line, text) = match lines.next() {
            Ok(result) => result,
            Err(StopReason::Eof) => break ("eof", None),
            Err(StopReason::ScanLimit) => break ("scan_limit", None),
            Err(reason) => {
                break (
                    match reason {
                        StopReason::LineLimit => "line_limit",
                        StopReason::InvalidUtf8 => "invalid_utf8",
                        _ => "io",
                    },
                    Some(receipts + outside + 1),
                )
            }
        };
        let Ok(row) = serde_json::from_str::<Receipt>(text) else {
            break ("invalid_receipt", Some(line));
        };
        if row.schema_version != 2 {
            break ("unsupported_schema", Some(line));
        }
        let count = match (row.outcome, row.exit_code) {
            (Outcome::Exited, Some(0)) => &mut outcomes.success,
            (Outcome::Exited, Some(1..=255)) => &mut outcomes.nonzero,
            (Outcome::Signaled, None) => &mut outcomes.signaled,
            // Forced outcomes take precedence over a child's eventual wait status.
            (Outcome::TimedOut, None | Some(0..=255)) => &mut outcomes.timed_out,
            (Outcome::Cancelled, None | Some(0..=255)) => &mut outcomes.cancelled,
            (Outcome::SpawnFailed, None) => &mut outcomes.spawn_failed,
            (Outcome::IoFailed, None | Some(0..=255)) => &mut outcomes.io_failed,
            _ => break ("invalid_receipt", Some(line)),
        };
        if let Some(window) = window {
            let Ok(timestamp) = serde_json::from_str::<Timestamp>(text) else {
                break ("invalid_timestamp", Some(line));
            };
            if !(window.start_unix_ms..=window.end_unix_ms).contains(&timestamp.observed_at_unix_ms)
            {
                outside += 1;
                continue;
            }
        }
        *count += 1;
        receipts += 1;
        elapsed += u128::from(row.elapsed_ms);
        stdout += u128::from(row.stdout.total_bytes);
        stderr += u128::from(row.stderr.total_bytes);
        truncated += usize::from(row.stdout.truncated || row.stderr.truncated);
    };
    Report {
        schema_version: 1,
        complete: stop_reason == "eof",
        stop_reason,
        error_line,
        bytes_scanned: lines.bytes_scanned,
        receipts,
        outcomes,
        elapsed_ms: elapsed.to_string(),
        stdout_bytes: stdout.to_string(),
        stderr_bytes: stderr.to_string(),
        truncated_receipts: truncated,
        window: window.map(|window| WindowReport {
            start_unix_ms: window.start_unix_ms.to_string(),
            end_unix_ms: window.end_unix_ms.to_string(),
            outside_window_receipts: outside,
        }),
    }
}
