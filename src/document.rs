//! Bounded Markdown heading index. This is not an AST or semantic summary.
use crate::bounded_text::{json_len, open, size_report, Lines, ENVELOPE};
pub use crate::bounded_text::{Options, StopReason};
use crate::document_markdown::Scanner;
use serde::Serialize;
use std::{io::Read, path::Path};

#[derive(Debug, Serialize)]
pub struct Heading {
    pub line: usize,
    pub level: u8,
    pub title: String,
}
#[derive(Debug, Serialize)]
pub struct Report {
    pub schema_version: u8,
    pub format: &'static str,
    pub complete: bool,
    pub stop_reason: StopReason,
    pub bytes_scanned: usize,
    pub lines_scanned: usize,
    pub error_line: Option<usize>,
    pub output_bytes: usize,
    pub headings: Vec<Heading>,
}
/// Regular files only. Symlinks to regular files are accepted; no transactional
/// snapshot or sandbox. Nonblocking open prevents a FIFO from waiting for peers,
/// but regular file I/O may still block. No stdin or implicit format selection.
pub fn read_file(path: &Path, options: &Options) -> Result<Report, String> {
    scan(open(path, options, "digest")?, options)
}

fn scan(input: impl Read, options: &Options) -> Result<Report, String> {
    let mut lines = Lines::new(input, *options);
    let mut scanner = Scanner::default();
    let mut remaining = options.max_output_bytes - ENVELOPE;
    let mut headings = Vec::new();
    let stop_reason = loop {
        let (line, text) = match lines.next() {
            Ok(line) => line,
            Err(reason) => break reason,
        };
        if let Some((level, title)) = scanner.scan(text) {
            if title.len() > remaining {
                break StopReason::OutputLimit;
            }
            let heading = Heading {
                line,
                level,
                title: title.into(),
            };
            let cost = json_len(&heading)? + 1;
            if cost > remaining {
                break StopReason::OutputLimit;
            }
            remaining -= cost;
            headings.push(heading);
        }
    };
    size_report(
        Report {
            schema_version: 2,
            format: "markdown",
            complete: stop_reason == StopReason::Eof,
            stop_reason,
            bytes_scanned: lines.bytes_scanned,
            lines_scanned: lines.lines_scanned,
            error_line: stop_reason.is_error().then_some(lines.lines_scanned + 1),
            output_bytes: 0,
            headings,
        },
        |report| &mut report.output_bytes,
        options.max_output_bytes,
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn headings_keep_exact_utf8_and_locations() {
        let input = "# 主页\r\n```bash\n# ignored\n```\n   ### [Next](x) ###";
        let r = scan(input.as_bytes(), &Options::default()).unwrap();
        assert!(r.complete);
        assert_eq!(r.bytes_scanned, input.len());
        assert_eq!(r.lines_scanned, 5);
        assert_eq!(r.headings.len(), 2);
        assert_eq!(
            (r.headings[0].line, r.headings[0].title.as_str()),
            (1, "主页")
        );
        assert_eq!(
            (
                r.headings[1].line,
                r.headings[1].level,
                r.headings[1].title.as_str()
            ),
            (5, 3, "[Next](x)")
        );
        assert_eq!(r.output_bytes, json_len(&r).unwrap());
    }
    #[test]
    fn leading_bom_counts_as_bytes_but_does_not_hide_markup() {
        for (input, expected) in [
            ("\u{feff}# Intro\r\n\u{feff}# Later", (1, "Intro")),
            ("\u{feff}~~~rs\n# hidden\n~~~~\n## Visible", (4, "Visible")),
            ("\n\u{feff}# hidden\n# A\u{feff}B", (3, "A\u{feff}B")),
            ("\u{feff}\u{feff}# hidden\n# Final", (2, "Final")),
        ] {
            let r = scan(input.as_bytes(), &Options::default()).unwrap();
            assert!(r.complete);
            assert_eq!(r.headings.len(), 1);
            assert_eq!((r.headings[0].line, r.headings[0].title.as_str()), expected);
            assert_eq!(r.bytes_scanned, input.len());
            assert_eq!(r.output_bytes, json_len(&r).unwrap());
        }
    }

    #[test]
    fn cap_never_confuses_cut_utf8_or_unterminated_line_with_eof() {
        for (length, lines) in [(4, 1), (5, 1), (7, 1), (10, 2), (11, 2), (13, 2)] {
            let r = scan(
                "# a\n# 中\n# z".as_bytes(),
                &Options {
                    max_scan_bytes: length,
                    ..Options::default()
                },
            )
            .unwrap();
            assert_eq!(r.stop_reason, StopReason::ScanLimit);
            assert_eq!(r.bytes_scanned, length);
            assert_eq!(r.lines_scanned, lines);
        }
    }
    #[test]
    fn prefix_survives_invalid_text_or_line_limit() {
        let r = scan(&b"# ok\n\xff\n"[..], &Options::default()).unwrap();
        assert_eq!(r.stop_reason, StopReason::InvalidUtf8);
        assert_eq!(r.error_line, Some(2));
        assert_eq!(r.headings.len(), 1);
        let r = scan(
            &b"# ok\n12345\n"[..],
            &Options {
                max_line_bytes: 4,
                ..Options::default()
            },
        )
        .unwrap();
        assert_eq!(r.stop_reason, StopReason::LineLimit);
        assert_eq!(r.error_line, Some(2));
        assert_eq!(r.bytes_scanned, 10);
    }
    #[test]
    fn escaped_titles_count_against_json_budget() {
        let input = format!("# small\n# {}\n# later\n", "\u{1}".repeat(100));
        let r = scan(
            input.as_bytes(),
            &Options {
                max_output_bytes: 1024,
                ..Options::default()
            },
        )
        .unwrap();
        assert_eq!(r.stop_reason, StopReason::OutputLimit);
        assert_eq!(r.headings.len(), 1);
        assert!(r.output_bytes <= 1024);
        assert_eq!(r.output_bytes, json_len(&r).unwrap());
    }
}
