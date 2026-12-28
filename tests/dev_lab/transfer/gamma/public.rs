
#[cfg(test)]
mod gamma_public {
    use super::*;

    #[test]
    fn anonymous_constant_is_not_a_named_symbol() {
        let source = "const _: () = ();\nfn ready() {}\n";
        let report = scan(source.as_bytes(), &Options::default()).unwrap();
        assert_eq!(
            report.symbols.iter().map(|s| s.name.as_str()).collect::<Vec<_>>(),
            ["ready"]
        );
    }
}
