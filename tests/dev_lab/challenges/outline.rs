#[cfg(test)]
mod separated_visibility {
    use super::{Language, Lexer};

    #[test]
    fn whitespace_between_visibility_tokens_is_allowed() {
        for visibility in ["pub (crate)", "pub\t(super)", "pub/* comment */(in crate::items)"] {
            let src = format!("{visibility} const\tunsafe fn fire() {{}}");
            let found = Lexer::default().symbol(&src, Language::Rust, 7).unwrap();
            assert_eq!((found.kind.as_str(), found.name.as_str(), found.line), ("fn", "fire", 7));
        }
    }
}
