//! Shared physical-line and serialized-report budgets for document readers.
use serde::Serialize;
use std::fs::{File, OpenOptions};
use std::io::{self, BufRead, BufReader, Read, Take, Write};
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;

const MIB: usize = 1024 * 1024;
pub(crate) const ENVELOPE: usize = 512;

#[derive(Debug, Clone, Copy)]
pub struct Options {
    /// Physical reads never exceed this budget, even if the file grows.
    pub max_scan_bytes: usize,
    /// Excludes LF; includes CR. Reaching the limit is allowed.
    pub max_line_bytes: usize,
    /// Complete compact JSON report, without a trailing newline.
    pub max_output_bytes: usize,
}
impl Default for Options {
    fn default() -> Self {
        Self {
            max_scan_bytes: 16 * MIB,
            max_line_bytes: MIB,
            max_output_bytes: 64 * 1024,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StopReason {
    Eof,
    ScanLimit,
    OutputLimit,
    LineLimit,
    InvalidUtf8,
    Io,
}
impl StopReason {
    pub fn is_error(self) -> bool {
        matches!(self, Self::LineLimit | Self::InvalidUtf8 | Self::Io)
    }
}

pub(crate) fn open(path: &Path, options: &Options, operation: &str) -> Result<File, String> {
    if !(1..=256 * MIB).contains(&options.max_scan_bytes)
        || !(1..=16 * MIB).contains(&options.max_line_bytes)
        || !(ENVELOPE..=16 * MIB).contains(&options.max_output_bytes)
    {
        return Err(format!(
            "invalid {operation} budgets: scan 1..256MiB, line 1..16MiB, output 512B..16MiB"
        ));
    }
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NONBLOCK)
        .open(path)
        .map_err(|e| e.to_string())?;
    if !file.metadata().map_err(|e| e.to_string())?.is_file() {
        return Err(format!("{operation} requires a regular file"));
    }
    Ok(file)
}

pub(crate) struct Lines<R> {
    reader: BufReader<Take<R>>,
    bytes: Vec<u8>,
    options: Options,
    pub(crate) bytes_scanned: usize,
    pub(crate) lines_scanned: usize,
}
impl<R: Read> Lines<R> {
    pub(crate) fn new(input: R, options: Options) -> Self {
        Self {
            reader: BufReader::with_capacity(8192, input.take(options.max_scan_bytes as u64)),
            bytes: Vec::new(),
            options,
            bytes_scanned: 0,
            lines_scanned: 0,
        }
    }
    /// Return one validated physical line (including its terminator), or a stop reason.
    pub(crate) fn next(&mut self) -> Result<(usize, &str), StopReason> {
        self.bytes.clear();
        loop {
            // Never probe past the limit or emit a potentially incomplete final line.
            if self.bytes_scanned == self.options.max_scan_bytes {
                return Err(StopReason::ScanLimit);
            }
            let chunk = match self.reader.fill_buf() {
                Ok(chunk) => chunk,
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(_) => return Err(StopReason::Io),
            };
            let eof = chunk.is_empty();
            if eof && self.bytes.is_empty() {
                return Err(StopReason::Eof);
            }
            let newline = chunk.iter().position(|&b| b == b'\n');
            let n = newline.unwrap_or(chunk.len());
            let remaining = self.options.max_line_bytes - self.bytes.len();
            if n > remaining {
                self.bytes_scanned += remaining + 1;
                return Err(StopReason::LineLimit);
            }
            let consumed = n + usize::from(newline.is_some());
            self.bytes.extend_from_slice(&chunk[..consumed]);
            self.reader.consume(consumed);
            self.bytes_scanned += consumed;
            if newline.is_none() && !eof {
                continue;
            }
            let text = std::str::from_utf8(&self.bytes).map_err(|_| StopReason::InvalidUtf8)?;
            self.lines_scanned += 1;
            return Ok((self.lines_scanned, text));
        }
    }
}

#[derive(Default)]
struct Counter(usize);
impl Write for Counter {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        self.0 += buf.len();
        Ok(buf.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}
pub(crate) fn json_len(x: &impl Serialize) -> Result<usize, String> {
    let mut count = Counter::default();
    serde_json::to_writer(&mut count, x).map_err(|e| e.to_string())?;
    Ok(count.0)
}

pub(crate) fn size_report<T: Serialize>(
    mut report: T,
    size: impl Fn(&mut T) -> &mut usize,
    limit: usize,
) -> Result<T, String> {
    loop {
        let actual = json_len(&report)?;
        if actual > limit {
            return Err("report exceeds output budget".into());
        }
        let stored = size(&mut report);
        if actual == *stored {
            return Ok(report);
        }
        *stored = actual;
    }
}
