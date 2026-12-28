#[cfg(test)]
mod named_bom_hidden {
    use super::Scanner;

    #[test]
    fn borrowed_title_keeps_interior_text_and_removes_only_syntax() {
        let mut scanner = Scanner::default();
        let input = String::from("\u{feff}   ####\tΩ\u{feff}项目 😀\t### \r\n");
        let (level, title) = scanner
            .scan(&input)
            .expect("first physical line is a heading");
        assert_eq!((level, title), (4, "Ω\u{feff}项目 😀"));
        assert_eq!(title.as_ptr(), input[input.find('Ω').unwrap()..].as_ptr());
        assert_eq!(
            scanner.scan("## \u{feff}label\n"),
            Some((2, "\u{feff}label"))
        );
    }

    #[test]
    fn file_start_is_consumed_even_by_a_blank_or_ignored_first_line() {
        for first in [
            "",
            "\n",
            "plain\r\n",
            "    # skipped",
            "\u{feff}",
            "\u{feff}\n",
        ] {
            let mut scanner = Scanner::default();
            assert_eq!(scanner.scan(first), None);
            assert_eq!(scanner.scan("\u{feff}## not a heading"), None, "{first:?}");
            assert_eq!(scanner.scan("\u{feff}~~~"), None);
            assert_eq!(scanner.scan("## yes"), Some((2, "yes")));
        }
    }

    #[test]
    fn only_one_signature_is_special_and_only_at_byte_zero() {
        for first in [
            "\u{feff}\u{feff}# double",
            " \u{feff}# indented marker",
            "\u{feff}    # code block",
            "\u{feff}\t# code block",
            "\u{feff}#joined",
            "\u{feff}####### too deep",
        ] {
            let mut scanner = Scanner::default();
            assert_eq!(scanner.scan(first), None, "{first:?}");
            assert_eq!(scanner.scan("# next"), Some((1, "next")));
        }
        assert_eq!(Scanner::default().scan("\u{feff}######"), Some((6, "")));
    }

    #[test]
    fn initial_backtick_fence_keeps_its_width_and_closing_rules() {
        let mut scanner = Scanner::default();
        for line in [
            "\u{feff}   ````rust\r\n",
            "## hidden\r\n",
            "```\n",
            "\u{feff}````\n",
            "### still hidden",
            "   ````` \t\n",
        ] {
            assert_eq!(scanner.scan(line), None, "{line:?}");
        }
        assert_eq!(scanner.scan(" # outside ###"), Some((1, "outside")));
    }

    #[test]
    fn invalid_first_fence_and_independent_scanners() {
        let mut first = Scanner::default();
        let mut second = Scanner::default();
        assert_eq!(first.scan("\u{feff}``` bad`info"), None);
        assert_eq!(first.scan("# real\n"), Some((1, "real")));
        assert_eq!(second.scan("\u{feff}## separate"), Some((2, "separate")));
        assert_eq!(first.scan("\u{feff}# later"), None);
    }
}
