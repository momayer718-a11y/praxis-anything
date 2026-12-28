//! Line-oriented ATX heading recognition with bounded fenced-code state.
//! This is deliberately not a Markdown parser: no Setext, container blocks,
//! front matter, inline markup interpretation, or heading normalization.

#[derive(Default)]
pub(crate) struct Scanner {
    started: bool,
    fence: Option<(u8, usize)>,
}

fn blank(byte: u8) -> bool {
    matches!(byte, b' ' | b'\t')
}

impl Scanner {
    /// Return a borrowed ATX title and level, excluding syntactic closing hashes.
    /// Input is one physical line, optionally ending in LF or CRLF. State tracks
    /// file start and fence syntax; no input text is retained or allocated.
    pub(crate) fn scan<'a>(&mut self, line: &'a str) -> Option<(u8, &'a str)> {
        let line = if self.started {
            line
        } else {
            self.started = true;
            line.strip_prefix('\u{feff}').unwrap_or(line)
        };
        let line = line.strip_suffix('\n').unwrap_or(line);
        let line = line.strip_suffix('\r').unwrap_or(line);
        let indent = line.bytes().take_while(|b| *b == b' ').count();
        // Four-space and tab indentation cannot open/close fences or ATX heads.
        if indent > 3 {
            return None;
        }
        let line = &line[indent..];
        let bytes = line.as_bytes();
        if let Some((delimiter, minimum)) = self.fence {
            let count = bytes.iter().take_while(|b| **b == delimiter).count();
            if count >= minimum && bytes[count..].iter().all(|b| blank(*b)) {
                self.fence = None;
            }
            return None;
        }
        if let Some(delimiter @ (b'`' | b'~')) = bytes.first().copied() {
            let count = bytes.iter().take_while(|b| **b == delimiter).count();
            if count >= 3 && (delimiter != b'`' || !bytes[count..].contains(&b'`')) {
                self.fence = Some((delimiter, count));
                return None;
            }
        }
        let level = bytes.iter().take_while(|b| **b == b'#').count();
        if !(1..=6).contains(&level) || bytes.get(level).is_some_and(|b| !blank(*b)) {
            return None;
        }
        let title = line[level..].trim_matches([' ', '\t']);
        let suffix = title.bytes().rev().take_while(|b| *b == b'#').count();
        let closing_start = title.len() - suffix;
        let title =
            if suffix > 0 && (closing_start == 0 || blank(title.as_bytes()[closing_start - 1])) {
                title[..closing_start].trim_end_matches([' ', '\t'])
            } else {
                title
            };
        Some((level as u8, title))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn atx_levels_whitespace_and_empty_titles() {
        let mut scanner = Scanner::default();
        for level in 1..=6 {
            let input = format!("{} title", "#".repeat(level));
            assert_eq!(scanner.scan(&input), Some((level as u8, "title")));
        }
        for input in [
            "####### title",
            "#title",
            "    # title",
            "\t# title",
            " #\u{a0}title",
            "plain",
            "Title",
            "===",
        ] {
            assert_eq!(scanner.scan(input), None, "{input:?}");
        }
        assert_eq!(scanner.scan("   ##\t标题 😀\t \r\n"), Some((2, "标题 😀")));
        assert_eq!(scanner.scan("#"), Some((1, "")));
        assert_eq!(scanner.scan("### \t"), Some((3, "")));
    }

    #[test]
    fn closing_hashes_are_syntactic_only() {
        let mut scanner = Scanner::default();
        for (input, title) in [
            ("# title ###", "title"),
            ("# title\t### \t", "title"),
            ("# ###", ""),
            ("# title###", "title###"),
            ("# title ### other", "title ### other"),
            ("# title \\###", "title \\###"),
            ("# title # #", "title #"),
            ("# *inline* [link](url) &amp;", "*inline* [link](url) &amp;"),
        ] {
            assert_eq!(scanner.scan(input), Some((1, title)), "{input:?}");
        }
    }

    #[test]
    fn fence_matching_length_indentation_and_trailing_blanks() {
        let mut scanner = Scanner::default();
        assert_eq!(scanner.scan("  ```` rust"), None);
        for input in [
            "# hidden",
            "```",
            "~~~~",
            "```` extra",
            "    ````",
            "\t````",
            "### still hidden",
        ] {
            assert_eq!(scanner.scan(input), None);
        }
        assert_eq!(scanner.scan("   ````` \t\r\n"), None);
        assert_eq!(scanner.scan("# visible"), Some((1, "visible")));
        assert_eq!(scanner.scan("~~~ info with `backticks`"), None);
        assert_eq!(scanner.scan("## hidden"), None);
        assert_eq!(scanner.scan("~~~~\t"), None);
        assert_eq!(scanner.scan("## visible"), Some((2, "visible")));
    }

    #[test]
    fn invalid_openers_do_not_hide_headings_and_unclosed_fences_do() {
        for opener in ["``", "~~", "    ```", "\t~~~", "``` bad`info"] {
            let mut scanner = Scanner::default();
            assert_eq!(scanner.scan(opener), None);
            assert_eq!(scanner.scan("# visible"), Some((1, "visible")));
        }
        let mut scanner = Scanner::default();
        scanner.scan("```");
        for _ in 0..1000 {
            assert_eq!(scanner.scan("# hidden"), None);
        }
    }
}
