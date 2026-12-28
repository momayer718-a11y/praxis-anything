#[cfg(test)]
mod reviewer_example {
    use super::{Language, Lexer};

    #[test]
    fn check_full_identifier_boundaries() {
        let mut lexer = Lexer::default();
        let item = lexer.symbol("pub (self) const fn_table: u8 = 1;", Language::Rust, 6).unwrap();
        assert_eq!((item.kind.as_str(), item.name.as_str()), ("const", "fn_table"));
        assert!(lexer.symbol("pub const unsafe fn 9oops() {}", Language::Rust, 7).is_none());
    }
}
