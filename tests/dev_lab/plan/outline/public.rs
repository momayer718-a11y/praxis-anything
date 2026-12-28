#[cfg(test)]
mod named_outline_public {
    use super::{Language, Lexer};

    #[test]
    fn const_unsafe_is_a_function() {
        let mut lexer = Lexer::default();
        let item = lexer
            .symbol("pub const unsafe fn load() {}", Language::Rust, 18)
            .unwrap();
        assert_eq!(
            (item.line, item.kind.as_str(), item.name.as_str()),
            (18, "fn", "load")
        );
    }

    #[test]
    fn modifier_separators_do_not_change_the_outline() {
        let mut lexer = Lexer::default();
        for (src, kind, name) in [
            ("const  fn value() {}", "fn", "value"),
            ("pub\tasync fn hello() {}", "fn", "hello"),
            ("static mut  COUNT: u8 = 0;", "static", "COUNT"),
        ] {
            let item = lexer.symbol(src, Language::Rust, 7).expect(src);
            assert_eq!(
                (item.line, item.kind.as_str(), item.name.as_str()),
                (7, kind, name),
                "{src}"
            );
        }
    }
}
