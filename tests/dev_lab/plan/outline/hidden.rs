#[cfg(test)]
mod named_outline_hidden {
    use super::{Language, Lexer};

    fn symbols(lines: &[&str]) -> Vec<(usize, String, String)> {
        let mut lexer = Lexer::default();
        lines
            .iter()
            .enumerate()
            .filter_map(|(i, line)| {
                lexer
                    .symbol(line, Language::Rust, i + 1)
                    .map(|symbol| (symbol.line, symbol.kind, symbol.name))
            })
            .collect()
    }

    #[test]
    fn tabs_and_extra_spaces_between_each_pair_of_tokens() {
        for a in [" ", "\t", "  ", " \t"] {
            for b in [" ", "\t", "\t ", "   "] {
                let decls = [
                    (
                        format!("  pub{a}const{b}unsafe{a}fn{b}take_u16() {{}}"),
                        "fn",
                        "take_u16",
                    ),
                    (
                        format!("pub(crate){a}const{b}fn{a}identity<T>(v: T) -> T {{ v }}"),
                        "fn",
                        "identity",
                    ),
                    (
                        format!("pub{a}async{b}unsafe{a}fn{b}flush() {{}}"),
                        "fn",
                        "flush",
                    ),
                    (
                        format!("pub{a}static{b}mut{a}BUFFER_2: usize = 0;"),
                        "static",
                        "BUFFER_2",
                    ),
                    (
                        format!("pub(self){a}unsafe{b}trait{a}Bridge {{}}"),
                        "trait",
                        "Bridge",
                    ),
                ];
                for (src, kind, name) in decls {
                    let mut lexer = Lexer::default();
                    let item = lexer.symbol(&src, Language::Rust, 173).expect(&src);
                    assert_eq!(
                        (item.line, item.kind.as_str(), item.name.as_str()),
                        (173, kind, name),
                        "{src:?}"
                    );
                }
            }
        }
    }

    #[test]
    fn modifiers_are_whole_words_and_constants_remain_constants() {
        let got = symbols(&[
            "pub const fn_count: usize = 1;",
            "const unsafe_limit: u32 = 8;",
            "const  fnPointer: fn() = call;",
            "static mutable: bool = false;",
            "pub(crate) static mut_mask: u16 = 1;",
            "pub\tconst\tCAP: u8 = 7;",
            "pub\tstatic\tmut\tCAPACITY: usize = 8;",
        ]);
        let expected = [
            (1, "const", "fn_count"),
            (2, "const", "unsafe_limit"),
            (3, "const", "fnPointer"),
            (4, "static", "mutable"),
            (5, "static", "mut_mask"),
            (6, "const", "CAP"),
            (7, "static", "CAPACITY"),
        ];
        assert_eq!(
            got,
            expected.map(|(line, kind, name)| (line, kind.into(), name.into()))
        );
    }

    #[test]
    fn masked_comments_count_as_spacing_and_nested_items_stay_hidden() {
        let got = symbols(&[
            "/* pub const unsafe fn fake() {} */",
            "pub(crate) const /* note */ unsafe fn outer() {",
            "    const unsafe fn nested() {}",
            "    let _ = \"} pub async fn pretend() {\";",
            "    static mut OTHER: u32 = 0;",
            "}",
            "// pub static mut missing: i16 = 1;",
            "pub(in crate) static mut /* id */ INDEX: u16 = 9;",
            "pub const fn next() {}",
        ]);
        assert_eq!(
            got,
            vec![
                (2, "fn".into(), "outer".into()),
                (8, "static".into(), "INDEX".into()),
                (9, "fn".into(), "next".into()),
            ]
        );
    }

    #[test]
    fn ordinary_forms_keep_their_kinds_and_source_locations() {
        let got = symbols(&[
            "pub struct Header;",
            "pub(crate) fn ping() {}",
            "const fn size() -> usize { 0 }",
            "static LABEL: &str = \"pub const unsafe fn pretend() {}\";",
            "pub unsafe fn stop() {}",
            "pub(crate) const VALUE: u8 = 1;",
            "pub async fn start() {}",
        ]);
        assert_eq!(
            got,
            vec![
                (1, "struct".into(), "Header".into()),
                (2, "fn".into(), "ping".into()),
                (3, "fn".into(), "size".into()),
                (4, "static".into(), "LABEL".into()),
                (5, "fn".into(), "stop".into()),
                (6, "const".into(), "VALUE".into()),
                (7, "fn".into(), "start".into()),
            ]
        );
    }
}
