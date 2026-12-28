//! Heuristic declaration outline, NOT an AST or a language validator.
//! Python: line-leading class/def/async def at any indentation; Rust: line-leading
//! fn/struct/enum/trait/mod/type/const/static at brace depth zero, with common
//! visibility/function modifiers. ASCII identifiers only. Multiline signatures,
//! macro expansion, cfg evaluation, Unicode names and Python f-string expression
//! parsing are not supported. JS/TS and unknown languages are explicitly rejected.
//! Comments and ordinary/multiline/raw strings are masked to reduce false hits.
//! Python r/f/u/b string prefixes are conservatively masked with their quoted
//! bodies; f-string expressions are not inspected. Rust ASCII/escaped character
//! literals are distinguished from lifetimes; Unicode char literals, raw
//! identifiers, extern ABI modifiers and declarations split across lines may be
//! missed or misclassified. Complete means EOF scanned, not syntactic validity.
//! Unterminated strings/comments suppress later matches rather than diagnose syntax.
//! No directory walking, regex filters, cache, fallback encoding or sandbox.
use serde::Serialize;
use std::io::{BufRead, BufReader, Read};
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Language {
    Rust,
    Python,
}
impl Language {
    pub fn parse(name: &str) -> Result<Self, String> {
        match name {
            "rust" | "rs" => Ok(Self::Rust),
            "python" | "py" => Ok(Self::Python),
            _ => Err("unsupported outline language (supported: rust, python)".into()),
        }
    }
}
#[derive(Debug, Clone)]
pub struct Options {
    pub language: Language,
    pub max_file_bytes: usize,
    pub max_scan_bytes: usize,
    pub max_line_bytes: usize,
    pub max_output_bytes: usize,
}
impl Default for Options {
    fn default() -> Self {
        Self {
            language: Language::Rust,
            max_file_bytes: 16 * 1024 * 1024,
            max_scan_bytes: 16 * 1024 * 1024,
            max_line_bytes: 1024 * 1024,
            max_output_bytes: 1024 * 1024,
        }
    }
}
#[derive(Debug, Serialize)]
pub struct Symbol {
    pub line: usize,
    pub kind: String,
    pub name: String,
}
#[derive(Debug, Serialize)]
pub struct Diagnostic {
    pub line: usize,
    pub kind: &'static str,
}
#[derive(Debug, Serialize)]
pub struct Report {
    pub schema_version: u8,
    pub language: Language,
    pub heuristic: bool,
    pub complete: bool,
    pub partial: bool,
    pub stop_reason: &'static str,
    pub bytes_scanned: usize,
    pub output_bytes: usize,
    pub symbols: Vec<Symbol>,
    pub diagnostics: Vec<Diagnostic>,
}
impl Report {
    fn finish(mut self, reason: &'static str, options: &Options) -> Result<Self, String> {
        self.stop_reason = reason;
        self.complete = reason == "eof";
        self.partial = !self.complete;
        loop {
            let n = serde_json::to_vec(&self).map_err(|e| e.to_string())?.len();
            if n > options.max_output_bytes {
                return Err("report budget exceeded".into());
            }
            if n == self.output_bytes {
                return Ok(self);
            }
            self.output_bytes = n;
        }
    }
}
/// Regular files only; symlinks to regular files accepted. Canonical containment
/// and snapshot consistency are not promised. File size is a preflight check;
/// the scan cap independently bounds physical reads if the file grows.
pub fn read_file(path: &Path, options: &Options) -> Result<Report, String> {
    validate(options)?;
    let file = std::fs::OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NONBLOCK)
        .open(path)
        .map_err(|e| e.to_string())?;
    let meta = file.metadata().map_err(|e| e.to_string())?;
    if !meta.is_file() {
        return Err("outline requires a regular file".into());
    }
    if meta.len() > options.max_file_bytes as u64 {
        return Err("file exceeds size budget".into());
    }
    scan(file, options)
}
fn validate(o: &Options) -> Result<(), String> {
    if !(1..=256 * 1024 * 1024).contains(&o.max_file_bytes)
        || !(1..=256 * 1024 * 1024).contains(&o.max_scan_bytes)
        || !(1..=16 * 1024 * 1024).contains(&o.max_line_bytes)
        || !(512..=16 * 1024 * 1024).contains(&o.max_output_bytes)
    {
        return Err("invalid outline budgets".into());
    }
    Ok(())
}
#[derive(Default)]
struct Lexer {
    quote: Option<u8>,
    triple: bool,
    raw: Option<usize>,
    block: usize,
    depth: usize,
}
impl Lexer {
    fn mask(&mut self, line: &[u8], lang: Language) -> Vec<u8> {
        let mut out = vec![b' '; line.len()];
        let mut i = 0;
        while i < line.len() {
            if let Some(hashes) = self.raw {
                if line[i] == b'"'
                    && line
                        .get(i + 1..i + 1 + hashes)
                        .is_some_and(|s| s.iter().all(|b| *b == b'#'))
                {
                    self.raw = None;
                    i += 1 + hashes;
                } else {
                    i += 1;
                }
                continue;
            }
            if self.block > 0 {
                if line[i..].starts_with(b"/*") {
                    self.block += 1;
                    i += 2;
                } else if line[i..].starts_with(b"*/") {
                    self.block -= 1;
                    i += 2;
                } else {
                    i += 1;
                }
                continue;
            }
            if let Some(q) = self.quote {
                if line[i] == b'\\' {
                    i = (i + 2).min(line.len());
                    continue;
                }
                if self.triple {
                    if line[i..].starts_with(&[q, q, q]) {
                        self.quote = None;
                        self.triple = false;
                        i += 3;
                    } else {
                        i += 1;
                    }
                } else if line[i] == q {
                    self.quote = None;
                    i += 1;
                } else {
                    i += 1;
                }
                continue;
            }
            if (lang == Language::Python && line[i] == b'#')
                || (lang == Language::Rust && line[i..].starts_with(b"//"))
            {
                break;
            }
            if lang == Language::Rust && line[i..].starts_with(b"/*") {
                self.block = 1;
                i += 2;
                continue;
            }
            if lang == Language::Rust && line[i] == b'r' {
                let mut j = i + 1;
                while line.get(j) == Some(&b'#') {
                    j += 1;
                }
                if line.get(j) == Some(&b'"') {
                    self.raw = Some(j - i - 1);
                    i = j + 1;
                    continue;
                }
            }
            let quote = line[i] == b'"'
                || (line[i] == b'\''
                    && (lang == Language::Python
                        || line.get(i + 2) == Some(&b'\'')
                        || line.get(i + 1) == Some(&b'\\')));
            if quote {
                self.quote = Some(line[i]);
                self.triple = lang == Language::Python && line[i..].starts_with(&[line[i]; 3]);
                i += if self.triple { 3 } else { 1 };
                continue;
            }
            out[i] = line[i];
            i += 1;
        }
        out
    }
    fn symbol(&mut self, text: &str, lang: Language, line: usize) -> Option<Symbol> {
        let masked = self.mask(text.as_bytes(), lang);
        let code = String::from_utf8_lossy(&masked);
        let at_top = self.depth == 0;
        for b in &masked {
            if *b == b'{' {
                self.depth += 1;
            } else if *b == b'}' {
                self.depth = self.depth.saturating_sub(1);
            }
        }
        if lang == Language::Rust && !at_top {
            return None;
        }
        let mut s = code.trim_start();
        if lang == Language::Rust {
            if let Some(rest) = s.strip_prefix("pub") {
                if let Some(scope) = rest.trim_start().strip_prefix('(') {
                    s = scope.split_once(')')?.1.trim_start();
                } else if rest.starts_with(char::is_whitespace) {
                    s = rest.trim_start();
                }
            }
            while let Some(rest) = ["async", "unsafe", "default"]
                .iter()
                .find_map(|modifier| after_word(s, modifier))
            {
                s = rest;
            }
            // Consume const only if the remaining tokens introduce a function.
            if let Some(rest) = after_word(s, "const") {
                let candidate = after_word(rest, "unsafe").unwrap_or(rest);
                if after_word(candidate, "fn").is_some() {
                    s = candidate;
                }
            }
        } else if let Some(rest) = s.strip_prefix("async ") {
            s = rest.trim_start();
        }
        let (kind, rest) = s.split_once(char::is_whitespace)?;
        let valid = match lang {
            Language::Rust => matches!(
                kind,
                "fn" | "struct" | "enum" | "trait" | "mod" | "type" | "const" | "static"
            ),
            Language::Python => matches!(kind, "class" | "def"),
        };
        if !valid {
            return None;
        }
        let rest = rest.trim_start();
        let rest = if kind == "static" {
            after_word(rest, "mut").unwrap_or(rest)
        } else {
            rest
        };
        let name = identifier(rest)?;
        if lang == Language::Rust && kind == "const" && name == "_" {
            return None;
        }
        Some(Symbol {
            line,
            kind: kind.into(),
            name,
        })
    }
}
fn after_word<'a>(s: &'a str, word: &str) -> Option<&'a str> {
    let tail = s.strip_prefix(word)?;
    tail.starts_with(char::is_whitespace)
        .then(|| tail.trim_start())
}

fn identifier(s: &str) -> Option<String> {
    let name: String = s
        .chars()
        .take_while(|c| c.is_ascii_alphanumeric() || *c == '_')
        .collect();
    if name.is_empty() || name.as_bytes()[0].is_ascii_digit() {
        None
    } else {
        Some(name)
    }
}
fn scan<R: Read>(input: R, o: &Options) -> Result<Report, String> {
    let mut reader = BufReader::new(input.take(o.max_scan_bytes as u64));
    let mut lexer = Lexer::default();
    let mut line = Vec::new();
    let mut number = 1;
    let mut payload = 0;
    let mut report = Report {
        schema_version: 2,
        language: o.language,
        heuristic: true,
        complete: false,
        partial: true,
        stop_reason: "",
        bytes_scanned: 0,
        output_bytes: 0,
        symbols: Vec::new(),
        diagnostics: Vec::new(),
    };
    loop {
        if report.bytes_scanned == o.max_scan_bytes {
            return report.finish("scan_limit", o);
        }
        let chunk = match reader.fill_buf() {
            Ok(c) => c,
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(_) => {
                report.diagnostics.push(Diagnostic {
                    line: number,
                    kind: "io",
                });
                return report.finish("error", o);
            }
        };
        let eof = chunk.is_empty();
        if eof && line.is_empty() {
            return report.finish("eof", o);
        }
        let newline = chunk.iter().position(|b| *b == b'\n');
        let len = newline.unwrap_or(chunk.len());
        if len > o.max_line_bytes - line.len() {
            report.bytes_scanned += o.max_line_bytes - line.len() + 1;
            report.diagnostics.push(Diagnostic {
                line: number,
                kind: "line_limit",
            });
            return report.finish("error", o);
        }
        line.extend_from_slice(&chunk[..len]);
        let used = len + usize::from(newline.is_some());
        reader.consume(used);
        report.bytes_scanned += used;
        if newline.is_none() && !eof {
            continue;
        }
        let text = match std::str::from_utf8(&line) {
            Ok(s) => s,
            Err(_) => {
                report.diagnostics.push(Diagnostic {
                    line: number,
                    kind: "invalid_utf8",
                });
                return report.finish("error", o);
            }
        };
        if let Some(symbol) = lexer.symbol(text, o.language, number) {
            let n = serde_json::to_vec(&symbol)
                .map_err(|e| e.to_string())?
                .len()
                + 1;
            if n > o.max_output_bytes - 512 - payload {
                return report.finish("output_limit", o);
            }
            payload += n;
            report.symbols.push(symbol);
        }
        line.clear();
        number += 1;
        if eof {
            return report.finish("eof", o);
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn run(s: &[u8], language: Language) -> Report {
        scan(
            s,
            &Options {
                language,
                ..Options::default()
            },
        )
        .unwrap()
    }
    #[test]
    fn python_indentation() {
        let r = run(
            b"class A:\n    async def method(self):\n        pass\ndef top():\n pass",
            Language::Python,
        );
        assert_eq!(
            r.symbols
                .iter()
                .map(|s| s.name.as_str())
                .collect::<Vec<_>>(),
            vec!["A", "method", "top"]
        );
        assert!(r.complete);
    }
    #[test]
    fn python_async_prefix_requires_a_word_boundary() {
        let r = run(
            b"asyncdef = None\nasyncdef is None\nasync def run():\n    pass\n",
            Language::Python,
        );
        assert_eq!(r.symbols.len(), 1);
        assert_eq!(r.symbols[0].name, "run");
        assert_eq!(r.symbols[0].line, 3);
    }
    #[test]
    fn python_strings_comments() {
        let r = run(
            b"# def fake():\nx = '''\ndef fake():\n'''\ndef real():\n pass",
            Language::Python,
        );
        assert_eq!(r.symbols.len(), 1);
        assert_eq!(r.symbols[0].line, 5);
    }
    #[test]
    fn rust_top_level() {
        let r=run(b"pub(crate) struct A {}\npub async fn yes() {\n fn nested() {}\n}\nconst fn value() {}",Language::Rust);
        assert_eq!(r.symbols.len(), 3);
    }
    #[test]
    fn rust_modifiers_and_anonymous_constants() {
        let code = b"const _: () = ();\n\
            pub(crate) const\t unsafe  fn\tfetch() {}\n\
            pub (super)\tasync/* comment */unsafe fn publish() {}\n\
            static\tmut\tCOUNT: u8 = 0;\n\
            const fn_ptr: fn() = callback;\n\
            const _KEPT: i32 = 1;";
        let r = run(code, Language::Rust);
        assert!(r.complete);
        let items: Vec<_> = r
            .symbols
            .iter()
            .map(|item| (item.line, item.kind.as_str(), item.name.as_str()))
            .collect();
        assert_eq!(
            items,
            [
                (2, "fn", "fetch"),
                (3, "fn", "publish"),
                (4, "static", "COUNT"),
                (5, "const", "fn_ptr"),
                (6, "const", "_KEPT"),
            ]
        );
        let python = run(b"def _(): pass", Language::Python);
        assert_eq!(python.symbols[0].name, "_");
    }

    #[test]
    fn rust_comments_raw_strings() {
        let r=run(b"/* nested /* x */\nfn fake() {}\n*/\nconst S: &str = r##\"\nfn fake() {}\n\"##;\nfn real() {}",Language::Rust);
        assert_eq!(r.symbols.len(), 2);
        assert_eq!(r.symbols[1].name, "real");
    }
    #[test]
    fn invalid_encoding_and_budget() {
        let r = run(b"fn good() {}\n\xff", Language::Rust);
        assert_eq!(r.diagnostics[0].kind, "invalid_utf8");
        assert_eq!(r.symbols.len(), 1);
        let r = scan(
            &b"fn x() {}\n"[..],
            &Options {
                max_output_bytes: 512,
                ..Options::default()
            },
        )
        .unwrap();
        assert_eq!(r.stop_reason, "output_limit");
        assert_eq!(r.output_bytes, serde_json::to_vec(&r).unwrap().len());
    }
    #[test]
    fn limits() {
        let r = scan(
            &b"fn x() {}"[..],
            &Options {
                max_scan_bytes: 4,
                ..Options::default()
            },
        )
        .unwrap();
        assert_eq!(r.stop_reason, "scan_limit");
        let r = scan(
            &b"abcdef"[..],
            &Options {
                max_line_bytes: 3,
                ..Options::default()
            },
        )
        .unwrap();
        assert_eq!(r.diagnostics[0].kind, "line_limit");
        assert!(Language::parse("typescript").is_err());
        assert!(Language::parse("unknown").is_err());
    }
    #[test]
    fn prefixed_python_strings_and_rust_lifetimes() {
        let r = run(
            b"x = rf\"\"\"\ndef fake():\n\"\"\"\ny = r'''\nclass Fake:\n'''\ndef real(): pass",
            Language::Python,
        );
        assert_eq!(r.symbols.len(), 1);
        assert_eq!(r.symbols[0].name, "real");
        let r = run(
            b"fn borrow<'a>(s: &'a str) {\n let x = '{';\n let y = '\\n';\n}\nfn next() {}",
            Language::Rust,
        );
        assert_eq!(r.symbols.len(), 2);
        assert_eq!(r.symbols[1].name, "next");
    }
    #[test]
    fn rejects_special() {
        assert!(read_file(Path::new("/dev/null"), &Options::default()).is_err());
        assert!(read_file(Path::new("/"), &Options::default()).is_err());
    }
}
