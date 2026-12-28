
#[cfg(test)]
mod gamma_extra {
    use super::*;

    #[test]
    fn unnamed_checks_do_not_exhaust_the_symbol_budget() {
        let source = "const _: () = ();\r\nconst _: bool = true;";
        let options = Options { max_output_bytes: 512, ..Options::default() };
        let report = scan(source.as_bytes(), &options).unwrap();
        assert_eq!(report.stop_reason, "eof");
        assert!(report.complete && !report.partial);
        assert!(report.symbols.is_empty() && report.diagnostics.is_empty());
        assert_eq!(report.bytes_scanned, source.len());
        assert_eq!(report.output_bytes, serde_json::to_vec(&report).unwrap().len());
        assert!(report.output_bytes <= options.max_output_bytes);
    }

    #[test]
    fn real_symbols_still_trigger_the_output_limit_on_their_own_line() {
        let source = "const _: u8 = 0;\nconst _KEEP: u8 = 1;\n";
        let options = Options { max_output_bytes: 512, ..Options::default() };
        let report = scan(source.as_bytes(), &options).unwrap();
        assert_eq!(report.stop_reason, "output_limit");
        assert!(report.partial && !report.complete);
        assert_eq!(report.bytes_scanned, source.len());
        assert!(report.symbols.is_empty());
    }

    #[test]
    fn python_single_underscore_remains_a_name() {
        let source = "class _:\n    def _(self): pass\n";
        let options = Options { language: Language::Python, ..Options::default() };
        let report = scan(source.as_bytes(), &options).unwrap();
        assert_eq!(
            report.symbols.iter().map(|s| (s.line, s.kind.as_str(), s.name.as_str())).collect::<Vec<_>>(),
            [(1, "class", "_"), (2, "def", "_")]
        );
    }
}
