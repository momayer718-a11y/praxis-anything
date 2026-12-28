#[cfg(test)]
mod named_bom_public {
    use super::Scanner;

    #[test]
    fn first_heading_with_utf8_signature() {
        let mut scanner = Scanner::default();
        assert_eq!(scanner.scan("\u{feff}# 首页\n"), Some((1, "首页")));
    }

    #[test]
    fn opening_fence_after_signature_controls_following_lines() {
        let mut scanner = Scanner::default();
        let lines = ["\u{feff}~~~rust\n", "# hidden\n", "~~~\n", "# visible\n"];
        let headings = lines
            .iter()
            .enumerate()
            .filter_map(|(i, line)| {
                scanner
                    .scan(line)
                    .map(|(level, title)| (i + 1, level, title))
            })
            .collect::<Vec<_>>();
        assert_eq!(headings, [(4, 1, "visible")]);
    }
}
