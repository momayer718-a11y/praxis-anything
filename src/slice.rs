//! Bounded, strict UTF-8 line-range reading, not an OS sandbox.
//! Replaces the core of legacy slice only: no multi-file shorthand, implicit
//! context, smart encoding fallback, cache, text headers or outline declarations.
//! Symlinks to regular files are accepted; permissions are those of the process.
//! A file may change during scanning; this is not a transactional snapshot.
//! All scanned lines, including those before start_line, are checked for UTF-8
//! and length: seeking a late range costs linear prefix IO/validation. Invalid
//! prefix encoding is an error, unlike the legacy fallback/lossy decoder. BOM is
//! ordinary text. LF is removed and one trailing CR is removed from each line.
use serde::Serialize;
use std::io::{BufRead, BufReader, Read};
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;

#[derive(Debug, Clone)]
pub struct Options {
    pub start_line: usize,
    pub end_line: usize,
    /// Excludes LF, includes CR. Applies also to lines preceding the range.
    pub max_line_bytes: usize,
    /// Includes LF; limits physical input reads as well as logical scanning.
    pub max_scan_bytes: usize,
    /// Complete compact JSON report, with 512 bytes conservatively reserved.
    pub max_output_bytes: usize,
}
impl Default for Options {
    fn default() -> Self {
        Self {
            start_line: 1,
            end_line: 100,
            max_line_bytes: 1024 * 1024,
            max_scan_bytes: 16 * 1024 * 1024,
            max_output_bytes: 1024 * 1024,
        }
    }
}
#[derive(Debug, Serialize)]
pub struct Line {
    pub line: usize,
    pub text: String,
}
#[derive(Debug, Serialize)]
pub struct ScanError {
    pub line: usize,
    pub kind: &'static str,
}
#[derive(Debug, Serialize)]
pub struct Report {
    pub schema_version: u8,
    /// True when the requested range is satisfied OR EOF is encountered.
    /// Does not imply any validation of the unscanned suffix.
    pub complete: bool,
    pub partial: bool,
    pub stop_reason: &'static str,
    pub bytes_scanned: usize,
    pub lines_scanned: usize,
    pub output_bytes: usize,
    pub error: Option<ScanError>,
    pub lines: Vec<Line>,
}
impl Report {
    fn finish(mut self, reason: &'static str, options: &Options) -> Result<Self, String> {
        self.stop_reason = reason;
        self.complete = matches!(reason, "eof" | "range_end");
        self.partial = !self.complete;
        loop {
            let size = serde_json::to_vec(&self).map_err(|e| e.to_string())?.len();
            if size > options.max_output_bytes {
                return Err("report exceeds output budget".into());
            }
            if size == self.output_bytes {
                return Ok(self);
            }
            self.output_bytes = size;
        }
    }
    fn error(mut self, kind: &'static str, options: &Options) -> Result<Self, String> {
        self.error = Some(ScanError {
            line: self.lines_scanned + 1,
            kind,
        });
        self.finish("error", options)
    }
}
fn validate(options: &Options) -> Result<(), String> {
    if options.start_line == 0
        || options.end_line < options.start_line
        || !(1..=16 * 1024 * 1024).contains(&options.max_line_bytes)
        || !(1..=256 * 1024 * 1024).contains(&options.max_scan_bytes)
        || !(512..=16 * 1024 * 1024).contains(&options.max_output_bytes)
    {
        return Err("invalid range/budgets: 1-based inclusive range; line 1..16MiB, scan 1..256MiB, output 512B..16MiB".into());
    }
    Ok(())
}
/// Usage/open/non-regular-file failures return Err. Scan failures retain a valid
/// prefix in Report. Nonblocking open rejects FIFOs without waiting for writers;
/// regular-file IO may still block (e.g. a remote filesystem). No stdin support.
pub fn read_file(path: &Path, options: &Options) -> Result<Report, String> {
    validate(options)?;
    let file = std::fs::OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NONBLOCK)
        .open(path)
        .map_err(|e| e.to_string())?;
    if !file.metadata().map_err(|e| e.to_string())?.is_file() {
        return Err("slice requires a regular file".into());
    }
    scan(file, options)
}
fn scan<R: Read>(reader: R, options: &Options) -> Result<Report, String> {
    let mut reader = BufReader::with_capacity(8192, reader.take(options.max_scan_bytes as u64));
    let mut report = Report {
        schema_version: 2,
        complete: false,
        partial: true,
        stop_reason: "",
        bytes_scanned: 0,
        lines_scanned: 0,
        output_bytes: 0,
        error: None,
        lines: Vec::new(),
    };
    let mut line = Vec::new();
    let mut payload = 0;
    loop {
        if report.bytes_scanned == options.max_scan_bytes {
            return report.finish("scan_limit", options);
        }
        let chunk = match reader.fill_buf() {
            Ok(chunk) => chunk,
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(_) => return report.error("io", options),
        };
        let eof = chunk.is_empty();
        if eof && line.is_empty() {
            return report.finish("eof", options);
        }
        let newline = chunk.iter().position(|b| *b == b'\n');
        let length = newline.unwrap_or(chunk.len());
        let remaining = options.max_line_bytes - line.len();
        if length > remaining {
            report.bytes_scanned += remaining + 1;
            return report.error("line_limit", options);
        }
        line.extend_from_slice(&chunk[..length]);
        let consumed = length + usize::from(newline.is_some());
        reader.consume(consumed);
        report.bytes_scanned += consumed;
        if newline.is_none() && !eof {
            continue;
        }
        let text = match std::str::from_utf8(&line) {
            Ok(text) => text.strip_suffix('\r').unwrap_or(text),
            Err(_) => return report.error("invalid_utf8", options),
        };
        report.lines_scanned += 1;
        if report.lines_scanned >= options.start_line {
            let item = Line {
                line: report.lines_scanned,
                text: text.to_owned(),
            };
            let bytes = serde_json::to_vec(&item).map_err(|e| e.to_string())?.len() + 1;
            if bytes > options.max_output_bytes - 512 - payload {
                return report.finish("output_limit", options);
            }
            payload += bytes;
            report.lines.push(item);
        }
        if report.lines_scanned == options.end_line {
            return report.finish("range_end", options);
        }
        line.clear();
        if eof {
            return report.finish("eof", options);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn run(bytes: &[u8], options: Options) -> Report {
        validate(&options).unwrap();
        scan(bytes, &options).unwrap()
    }
    #[test]
    fn ranges_crlf_unicode_and_no_final_lf() {
        let r = run(
            "skip\n中文\r\nlast".as_bytes(),
            Options {
                start_line: 2,
                end_line: 3,
                ..Options::default()
            },
        );
        assert!(r.complete);
        assert_eq!(r.stop_reason, "range_end");
        assert_eq!(r.lines[0].line, 2);
        assert_eq!(r.lines[0].text, "中文");
        assert_eq!(r.lines[1].text, "last");
        assert_eq!(r.output_bytes, serde_json::to_vec(&r).unwrap().len());
        let r = run(
            b"a\n",
            Options {
                start_line: 3,
                ..Options::default()
            },
        );
        assert!(r.complete);
        assert_eq!(r.stop_reason, "eof");
        assert!(r.lines.is_empty());
        assert_eq!(run(b"", Options::default()).lines_scanned, 0);
    }
    #[test]
    fn budgets_and_error_lines() {
        let r = run(
            b"a\n12345",
            Options {
                max_line_bytes: 4,
                ..Options::default()
            },
        );
        assert_eq!(r.error.unwrap().line, 2);
        let r = run(
            b"a\n\xff\n",
            Options {
                start_line: 3,
                ..Options::default()
            },
        );
        assert_eq!(r.error.unwrap().kind, "invalid_utf8");
        let r = run(
            b"a\nb\n",
            Options {
                max_scan_bytes: 2,
                ..Options::default()
            },
        );
        assert!(r.partial);
        assert_eq!(r.stop_reason, "scan_limit");
        let r = run(
            b"a\n",
            Options {
                max_output_bytes: 512,
                ..Options::default()
            },
        );
        assert_eq!(r.stop_reason, "output_limit");
        assert!(r.output_bytes <= 512);
        assert!(validate(&Options {
            start_line: 0,
            ..Options::default()
        })
        .is_err());
        assert!(validate(&Options {
            max_output_bytes: 511,
            ..Options::default()
        })
        .is_err());
    }
    #[test]
    fn physical_read_cap_and_chunk_boundary() {
        use std::cell::Cell;
        struct Meter<'a> {
            bytes: &'a Cell<usize>,
        }
        impl Read for Meter<'_> {
            fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
                self.bytes.set(self.bytes.get() + buf.len());
                buf.fill(b'a');
                Ok(buf.len())
            }
        }
        let bytes = Cell::new(0);
        let r = scan(
            Meter { bytes: &bytes },
            &Options {
                max_scan_bytes: 20,
                ..Options::default()
            },
        )
        .unwrap();
        assert_eq!(bytes.get(), 20);
        assert_eq!(r.bytes_scanned, 20);
        assert_eq!(r.stop_reason, "scan_limit");
        let mut input = vec![b'x'; 8191];
        input.extend_from_slice("中\nend".as_bytes());
        let r = run(&input, Options::default());
        assert!(r.complete);
        assert_eq!(r.lines.len(), 2);
    }
    #[test]
    fn file_and_fifo_contract() {
        use std::ffi::CString;
        use std::os::unix::ffi::OsStrExt;
        let root = std::env::temp_dir().join(format!(
            "praxis-slice-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir(&root).unwrap();
        let file = root.join("regular");
        let fifo = root.join("fifo");
        std::fs::write(&file, b"a\nb").unwrap();
        assert_eq!(
            read_file(&file, &Options::default()).unwrap().lines.len(),
            2
        );
        let path = CString::new(fifo.as_os_str().as_bytes()).unwrap();
        assert_eq!(unsafe { libc::mkfifo(path.as_ptr(), 0o600) }, 0);
        assert!(read_file(&fifo, &Options::default()).is_err());
        assert_eq!(file.parent(), Some(root.as_path()));
        assert_eq!(fifo.parent(), Some(root.as_path()));
        std::fs::remove_file(file).unwrap();
        std::fs::remove_file(fifo).unwrap();
        std::fs::remove_dir(root).unwrap();
    }
    #[test]
    fn io_error_keeps_valid_prefix() {
        struct Fails(bool);
        impl Read for Fails {
            fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
                if self.0 {
                    return Err(std::io::Error::other("failure"));
                }
                self.0 = true;
                buf[..2].copy_from_slice(b"a\n");
                Ok(2)
            }
        }
        let report = scan(Fails(false), &Options::default()).unwrap();
        assert_eq!(report.lines.len(), 1);
        assert_eq!(report.error.unwrap().line, 2);
    }
    #[test]
    fn rejects_devices_and_directories() {
        assert!(read_file(Path::new("/dev/null"), &Options::default()).is_err());
        assert!(read_file(Path::new("/"), &Options::default()).is_err());
    }
}
