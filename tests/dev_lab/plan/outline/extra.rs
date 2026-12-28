#[cfg(test)]
mod independent_outline_checks {
    use super::{Language, Lexer};

    fn check(lexer: &mut Lexer, lang: Language, n: usize, source: &str,
             expected: Option<(&str, &str)>) {
        let item = lexer.symbol(source, lang, n);
        let actual = item.as_ref().map(|s| (s.line, s.kind.as_str(), s.name.as_str()));
        assert_eq!(actual, expected.map(|(kind, name)| (n, kind, name)), "line {n}: {source:?}");
    }

    fn rust(source: &str, kind: &str, name: &str) {
        check(&mut Lexer::default(), Language::Rust, 317, source, Some((kind, name)));
    }

    #[test]
    fn qualifiers_can_change_spacing_independently() {
        let separators = [" ", "\t", "   ", " \t \t"];
        for visibility in ["pub", "pub(crate)", "pub(in crate::tools)"] {
            for a in separators {
                for b in separators {
                    for c in separators {
                        for d in separators {
                            let src = format!("\t{visibility}{a}const{b}unsafe{c}fn{d}_get42<T>(x: T) -> T {{ x }}");
                            rust(&src, "fn", "_get42");
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn other_supported_fn_prefixes_accept_tabs() {
        for src in [
            "async\tunsafe  fn\twork() {}",
            "pub(super)\tasync \tunsafe\tfn work() {}",
            "pub\t\tunsafe\tfn   work() {}",
            "pub(self)  const fn\twork() {}",
            "const\t fn  work() {}",
            "default\tunsafe fn work() {}",
            "pub async\tfn work() {}",
        ] {
            rust(src, "fn", "work");
        }
    }

    #[test]
    fn mutable_static_uses_the_name_after_the_mut_token() {
        for gap in ["\t", " \t ", "    ", "/* comment */"] {
            for vis in ["", "pub\t", "pub(crate)  "] {
                let src = format!("{vis}static\t mut{gap}mut_count9: usize = 0;");
                rust(&src, "static", "mut_count9");
            }
        }
    }

    #[test]
    fn prefixes_in_names_and_types_are_not_modifiers() {
        for name in ["fn_ptr", "fn2", "async_task", "unsafe2", "const_fn", "mut_count",
                     "mutable", "default_value", "static_bytes", "_fn"] {
            for kind in ["static", "const"] {
                rust(&format!("pub(crate) {kind} {name}: fn() = handler;"), kind, name);
                rust(&format!("{kind}\t{name}: unsafe fn(u8) = dispatch;"), kind, name);
            }
        }
        rust("const unsafe_table: &str = \"unsafe fn fake() {}\";", "const", "unsafe_table");
        rust("static mut_count: u8 = 9;", "static", "mut_count");
    }

    #[test]
    fn masked_comments_can_be_the_only_token_separator() {
        for src in [
            "pub/**/const/* ) } fn decoy */unsafe/**/fn/* id */launch() {}",
            "pub(in crate::api)/* { */async/* outer /* inner */ } */unsafe/**/fn/**/launch() {}",
            "/* pub fn decoy() {} */const/**/fn/**/launch() {} // }",
        ] {
            rust(src, "fn", "launch");
        }
        rust("pub/**/static/**/mut/* } */CACHE_2: usize = 0;", "static", "CACHE_2");
    }

    #[test]
    fn visibility_still_applies_to_non_function_items() {
        for (tail, kind, name) in [
            ("struct Packet<T>(T);", "struct", "Packet"),
            ("enum Mode { A, B }", "enum", "Mode"),
            ("unsafe trait Lock {}", "trait", "Lock"),
            ("mod internals;", "mod", "internals"),
            ("type Handle = fn();", "type", "Handle"),
            ("const A: i32 = 0;", "const", "A"),
            ("static B: i32 = 1;", "static", "B"),
        ] {
            for vis in ["pub(in crate::scope) ", "pub(crate)\t", "pub\t  "] {
                rust(&format!("{vis}{tail}"), kind, name);
            }
        }
    }

    #[test]
    fn modified_function_bodies_change_depth_before_the_next_call() {
        let mut lexer = Lexer::default();
        let lines = [
            ("pub const unsafe fn begin() {", Some(("fn", "begin"))),
            ("    fn local() {}", None),
            ("    const LOCAL: usize = 10;", None),
            ("}", None),
            ("pub async unsafe fn next() {", Some(("fn", "next"))),
            ("    static mut INNER: u8 = 1;", None),
            ("}", None),
            ("const END: u8 = 2;", Some(("const", "END"))),
        ];
        for (i, (source, want)) in lines.into_iter().enumerate() {
            check(&mut lexer, Language::Rust, 97 + i, source, want);
        }
    }

    #[test]
    fn braces_in_literals_and_comments_do_not_end_nested_scope() {
        let mut lexer = Lexer::default();
        let lines = [
            ("pub fn run<'a>(_s: &'a str) {", Some(("fn", "run"))),
            ("let _x = '}'; // }", None),
            ("let _s = \"}\"; /* } */", None),
            ("const unsafe fn inner() {}", None),
            ("if true {", None),
            ("static\tmut\tN: u8 = 0;", None),
            ("}", None),
            ("async unsafe fn also_inner() {}", None),
            ("}", None),
            ("pub(crate) fn done() {}", Some(("fn", "done"))),
        ];
        for (i, (source, want)) in lines.into_iter().enumerate() {
            check(&mut lexer, Language::Rust, 44 + i, source, want);
        }
    }

    #[test]
    fn multi_line_masks_suppress_decoys_and_resume_at_real_items() {
        let mut lexer = Lexer::default();
        let lines = [
            ("// pub const unsafe fn bogus() {", None),
            ("/* outer /* inner */", None),
            ("pub const unsafe fn bogus() {", None),
            ("*/ pub struct Real;", Some(("struct", "Real"))),
            ("const RAW: &str = r##\"", Some(("const", "RAW"))),
            ("pub\tasync unsafe fn hidden() {", None),
            ("\"# static mut GHOST: i32 = 0;", None),
            ("\"##;", None),
            ("static TEXT: &str = \"", Some(("static", "TEXT"))),
            ("const unsafe fn ghost() {", None),
            ("\";", None),
            ("fn visible() {}", Some(("fn", "visible"))),
        ];
        for (i, (source, want)) in lines.into_iter().enumerate() {
            check(&mut lexer, Language::Rust, 800 + i, source, want);
        }
    }

    #[test]
    fn identifier_and_line_start_constraints_survive_tokenization() {
        for src in [
            "const unsafe fn 2invalid() {}", "pub async unsafe fn /* missing */ () {}",
            "static mut 0bad: i32 = 0;", "const 4bad: u8 = 1;",
            "let value = unsafe { 42 }; // fn decoy() {}",
            "wrapper!(pub const unsafe fn enclosed() {});",
            "pub use crate::some_fn;", "// static mut COUNTER: i32 = 0;",
        ] {
            check(&mut Lexer::default(), Language::Rust, 2, src, None);
        }
    }

    #[test]
    fn python_nested_definitions_and_strings_keep_their_existing_behavior() {
        let mut lexer = Lexer::default();
        let lines = [
            ("class Tool:", Some(("class", "Tool"))),
            ("    async def run_2(self):", Some(("def", "run_2"))),
            ("        doc = rf\"\"\"", None),
            ("        async def decoy():", None),
            ("        class Hidden:", None),
            ("        \"\"\"", None),
            ("        # def fake():", None),
            ("        def helper(): pass", Some(("def", "helper"))),
            ("def end(): pass", Some(("def", "end"))),
        ];
        for (i, (source, want)) in lines.into_iter().enumerate() {
            check(&mut lexer, Language::Python, 111 + i, source, want);
        }
    }
}
