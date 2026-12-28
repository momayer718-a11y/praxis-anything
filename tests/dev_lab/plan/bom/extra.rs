#[cfg(test)]
mod independent_markdown_checks {
    use super::Scanner;
    use std::alloc::{GlobalAlloc, Layout, System};
    use std::cell::Cell;

    const BOM: &str = "\u{FEFF}";

    #[test]
    fn fresh_documents_accept_all_levels_and_line_endings() {
        for level in 1_u8..=6 {
            for indent in 0..=3 {
                for end in ["", "\n", "\r\n"] {
                    let text = format!("{BOM}{}{}\t文档 #2\t ### \t{end}",
                        " ".repeat(indent), "#".repeat(level.into()));
                    assert_eq!(Scanner::default().scan(&text), Some((level, "文档 #2")), "{text:?}");
                }
            }
        }
    }

    #[test]
    fn first_title_is_an_exact_slice_and_outlives_the_scan_borrow() {
        let title = "\u{FEFF}前\u{FEFF}后##\u{FEFF}";
        let prefix = "\u{FEFF}  ### \t";
        let text = format!("{prefix}{title}\t###\r\n");
        let mut scanner = Scanner::default();
        let (level, found) = scanner.scan(&text).expect("first ATX title");
        assert_eq!(scanner.scan("## next\n"), Some((2, "next")));
        assert_eq!((level, found), (3, title));
        assert_eq!(found.as_ptr(), text[prefix.len()..].as_ptr());
    }

    #[test]
    fn empty_and_attached_hashes_keep_their_meaning() {
        for (line, level, title) in [
            ("#", 1, ""), ("  ####\t### \r\n", 4, ""),
            ("## x###\n", 2, "x###"), ("## x # #", 2, "x #"),
            ("# \u{FEFF} ###", 1, "\u{FEFF}"),
        ] {
            assert_eq!(Scanner::default().scan(&format!("{BOM}{line}")),
                       Some((level, title)), "{line:?}");
        }
    }

    #[test]
    fn every_first_call_spends_the_signature_position() {
        for first in ["", "\n", "\r\n", "  \t ", "ordinary", "    # skipped",
                      "\t~~~", "####### skipped", BOM, "\u{FEFF}\r\n"] {
            let mut scanner = Scanner::default();
            assert_eq!(scanner.scan(first), None, "{first:?}");
            assert_eq!(scanner.scan("\u{FEFF}# later"), None, "{first:?}");
            assert_eq!(scanner.scan("\u{FEFF}~~~later"), None);
            assert_eq!(scanner.scan("# \u{FEFF}still text"), Some((1, "\u{FEFF}still text")));
        }
    }

    #[test]
    fn repeated_or_displaced_markers_are_not_prefixes() {
        for prefix in ["\u{FEFF}\u{FEFF}", " \u{FEFF}", "   \u{FEFF}", "\u{FEFF} \u{FEFF}"] {
            for rest in ["# no", "~~~", "```"] {
                let mut scanner = Scanner::default();
                assert_eq!(scanner.scan(&format!("{prefix}{rest}")), None, "{prefix:?} {rest}");
                assert_eq!(scanner.scan("## visible"), Some((2, "visible")));
            }
        }
    }

    #[test]
    fn signature_does_not_relax_atx_or_fence_syntax() {
        for rest in ["    # deep", "\t# tab", "####### excess", "#tight", "#\u{FEFF}title",
                     "#\u{a0}title", "    ~~~", "\t```", "~~", "``` bad`info"] {
            let mut scanner = Scanner::default();
            assert_eq!(scanner.scan(&format!("{BOM}{rest}\r\n")), None, "{rest:?}");
            assert_eq!(scanner.scan("# open"), Some((1, "open")), "{rest:?}");
        }
    }

    #[test]
    fn signed_openers_preserve_fence_width_delimiter_and_closing_rules() {
        for (delimiter, info, other) in [('`', "rust", "~~~~~"), ('~', "lang`x", "`````")] {
            let fence = delimiter.to_string().repeat(4);
            let mut scanner = Scanner::default();
            assert_eq!(scanner.scan(&format!("{BOM}   {fence}{info}\r\n")), None);
            assert_eq!(scanner.scan("# immediately inside"), None);
            for invalid in [fence[..3].to_owned(), other.to_owned(), format!("{fence} x"),
                            format!("    {fence}"), format!("{BOM}{fence}")] {
                assert_eq!(scanner.scan(&invalid), None);
                assert_eq!(scanner.scan("## hidden"), None, "{invalid:?}");
            }
            assert_eq!(scanner.scan(&format!("  {fence}{delimiter}\t \r\n")), None);
            assert_eq!(scanner.scan("\u{FEFF}# ignored"), None);
            assert_eq!(scanner.scan("# back"), Some((1, "back")));
        }
    }

    #[test]
    fn documents_have_independent_progress() {
        let mut left = Scanner::default();
        let mut right = Scanner::default();
        assert_eq!(left.scan("\u{FEFF}```"), None);
        assert_eq!(right.scan("\u{FEFF}## right"), Some((2, "right")));
        assert_eq!(left.scan("# hidden"), None);
        assert_eq!(right.scan("\u{FEFF}## not first"), None);
        assert_eq!(left.scan("```"), None);
        assert_eq!(left.scan("# left"), Some((1, "left")));
    }

    // Observe only this test thread during scan. Other tests and the harness may allocate.
    std::thread_local! {
        static ALLOCATED: Cell<Option<bool>> = const { Cell::new(None) };
    }
    struct Probe;
    impl Probe {
        fn observe() {
            let _ = ALLOCATED.try_with(|state| {
                if state.get() == Some(false) {
                    state.set(Some(true));
                }
            });
        }
    }
    #[global_allocator]
    static ALLOCATOR: Probe = Probe;
    unsafe impl GlobalAlloc for Probe {
        unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
            Self::observe();
            unsafe { System.alloc(layout) }
        }
        unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
            unsafe { System.dealloc(ptr, layout) }
        }
        unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 {
            Self::observe();
            unsafe { System.alloc_zeroed(layout) }
        }
        unsafe fn realloc(&self, ptr: *mut u8, layout: Layout, size: usize) -> *mut u8 {
            Self::observe();
            unsafe { System.realloc(ptr, layout, size) }
        }
    }

    #[test]
    fn long_lines_do_not_require_heap_storage() {
        let title = "ab文".repeat(16_384);
        let line = format!("{BOM}# {title} ###\r\n");
        let fence = "~".repeat(65_537);
        let opening = format!("{BOM}{fence}info");
        let short = &fence[1..];
        ALLOCATED.with(|state| {
            state.set(Some(false));
            let mut first = Scanner::default();
            let mut second = Scanner::default();
            let got = first.scan(&line);
            let open = second.scan(&opening);
            let inside = second.scan("# hidden");
            let insufficient = second.scan(short);
            let still_inside = second.scan("# still hidden");
            let close = second.scan(&fence);
            let after = second.scan("# visible");
            let allocated = state.take();
            assert_eq!(allocated, Some(false));
            assert!(got == Some((1, title.as_str())));
            assert_eq!((insufficient, still_inside), (None, None));
            assert_eq!((open, inside, close, after), (None, None, None, Some((1, "visible"))));
        });
    }
}
