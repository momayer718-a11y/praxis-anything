
#[cfg(test)]
mod gamma_hidden {
    use super::*;

    #[test]
    fn anonymous_blocks_still_hide_nested_declarations() {
        let source = concat!(
            "const _: () = {\n",
            "    struct Local;\n",
            "    const INNER: usize = 3;\n",
            "};\n",
            "const _: [u8; 1] = [0];\n",
            "struct Exported;\n",
        );
        let report = scan(source.as_bytes(), &Options::default()).unwrap();
        assert_eq!(
            report.symbols.iter().map(|s| (s.line, s.kind.as_str(), s.name.as_str())).collect::<Vec<_>>(),
            [(6, "struct", "Exported")]
        );
        assert!(report.complete);
        assert_eq!(report.bytes_scanned, source.len());
        assert!(report.diagnostics.is_empty());
    }

    #[test]
    fn underscores_can_start_real_rust_identifiers() {
        let source = concat!(
            "const __: usize = 1;\n",
            "const _7: usize = 2;\n",
            "const _MAX: usize = 3;\n",
            "fn _helper() {}\n",
        );
        let report = scan(source.as_bytes(), &Options::default()).unwrap();
        assert_eq!(
            report.symbols.iter().map(|s| s.name.as_str()).collect::<Vec<_>>(),
            ["__", "_7", "_MAX", "_helper"]
        );
    }
}
