"""Independent, read-only maintenance questions on a pinned public source tree."""

from snapshot_bank import SourceBank

# SHA-256 of sorted relative paths and byte-exact blobs, each NUL-terminated.
_SOURCE_HASH = "100ce8757a4a824fb48b4d510eec7ac3515a37928edf663ee35172921b090c43"

# The evidence identifies the relevant branches, operands and assertions.
# All line numbers are one-based. Only the goal is for the answering session.
_CASES = (
    (
        "lookup-release",
        (
            "For a build reproducibility check, read [profile.release] in Cargo.toml. "
            "Return only a JSON object with lto (string), codegen_units (integer, "
            "from codegen-units) and strip (string), exactly as configured."
        ),
        {"lto": "thin", "codegen_units": 1, "strip": "none"},
        {
            "Cargo.toml": {
                32: "[profile.release]",
                33: 'lto = "thin"',
                34: "codegen-units = 1",
                36: 'strip = "none"',
            }
        },
    ),
    (
        "lookup-filter-pointer",
        (
            "给 JSONL 过滤器补边界测试。看 src/jsonl.rs 中 filter.pointer.len() 的校验，"
            "对语法正确的过滤指针，最多允许多少字节？超长时返回的完整错误文本是什么？"
            "只返回 JSON 对象，字段为 max_bytes（整数）和 message（字符串）。"
        ),
        {"max_bytes": 4096, "message": "invalid match JSON pointer"},
        {
            "src/jsonl.rs": {
                74: "filter.pointer.len() > 4096",
                75: 'Err("invalid match JSON pointer".into())',
            }
        },
    ),
    (
        "lookup-outline",
        (
            "I'm updating an editor integration. In src/outline.rs, check the "
            "pub fn parse(name: &str) implementation for Language. Return only a JSON "
            "object with python_alias (string, the shorter accepted spelling for Python) "
            "and error (string, the exact fallback message for an unsupported language)."
        ),
        {"python_alias": "py", "error": "unsupported outline language (supported: rust, python)"},
        {
            "src/outline.rs": {
                29: '"python" | "py" => Ok(Self::Python)',
                30: 'Err("unsupported outline language (supported: rust, python)".into())',
            }
        },
    ),
    (
        "lookup-slice",
        (
            "核对 src/slice.rs 的 ranges_crlf_unicode_and_no_final_lf 回归测试。"
            "断言中首条返回记录的 text 原文和整份报告的 stop_reason 分别是什么？"
            "只返回 JSON 对象，字段为 first_text 和 stop_reason，均为字符串。"
        ),
        {"first_text": "中文", "stop_reason": "range_end"},
        {
            "src/slice.rs": {
                188: "fn ranges_crlf_unicode_and_no_final_lf()",
                198: 'assert_eq!(r.stop_reason, "range_end")',
                200: 'assert_eq!(r.lines[0].text, "中文")',
            }
        },
    ),
    (
        "inspect-artifact",
        (
            "在 src/artifact.rs 里核对 Store::create 采用的默认配额和 put 的拒绝条件。"
            "容量规划需要知道默认总字节上限、条目数上限，以及超过任一配额时的原始报错。"
            "只返回 JSON 对象，字段为 max_bytes（整数字节数）、max_entries（整数）和 message（字符串）。"
        ),
        {"max_bytes": 67108864, "max_entries": 1024, "message": "artifact quota exhausted"},
        {
            "src/artifact.rs": {
                31: "max_bytes: 64 * 1024 * 1024",
                32: "max_entries: 1024",
                145: "Self::with_limits(root, Limits::default())",
                188: "total > self.limits.max_bytes || state.entries.len() >= self.limits.max_entries",
                189: 'io::Error::other("artifact quota exhausted")',
            }
        },
    ),
    (
        "inspect-atomic",
        (
            "Audit two stages of write_inner in src/atomic.rs for a filesystem test. "
            "If temporary names keep colliding, how many creation attempts are allowed "
            "including the first? In a separate successful run, which fs function "
            "publishes the file for each overwrite setting? Return only a JSON object "
            "with attempts (integer), overwrite_true and overwrite_false (strings, "
            "bare Rust function names without the module or parentheses)."
        ),
        {"attempts": 32, "overwrite_true": "rename", "overwrite_false": "hard_link"},
        {
            "src/atomic.rs": {
                117: "for _ in 0..32",
                133: "io::ErrorKind::AlreadyExists => continue",
                165: "if options.overwrite",
                166: "fs::rename(&guard.path, &target)",
                169: "fs::hard_link(&guard.path, &target)",
            }
        },
    ),
    (
        "inspect-compact",
        (
            "检查 src/compact.rs 的连续重复行压缩逻辑。按 scan 中的 growth 算法，"
            "同一段的计数从 9 增至 10 要多占多少字节？再看 decimal_growth_cannot_exceed_budget "
            "的断言，已扫描行数是多少？减去所有已输出段的 count 之和后还差几行？只返回 JSON 对象，"
            "字段为 growth_bytes、scanned 和 omitted_lines，均为整数。"
        ),
        {"growth_bytes": 1, "scanned": 100, "omitted_lines": 1},
        {
            "src/compact.rs": {
                44: "let next = last.count + 1",
                47: "next.ilog10() - last.count.ilog10()",
                109: "assert_eq!(r.runs.len(), 1)",
                110: "assert_eq!(r.runs[0].count, 99)",
                111: "assert_eq!(r.lines_scanned, 100)",
            }
        },
    ),
    (
        "inspect-markdown",
        (
            "For a Markdown compatibility note, inspect Scanner::scan and the "
            "closing_hashes_are_syntactic_only test in src/document_markdown.rs. "
            "Outside a fence, what is the maximum leading space count for a heading, "
            'and what exact title does the test expect from "# title # #"? '
            "Return only a JSON object with max_indent (integer) and title (string)."
        ),
        {"max_indent": 3, "title": "title #"},
        {
            "src/document_markdown.rs": {
                21: "line.bytes().take_while(|b| *b == b' ').count()",
                23: "if indent > 3",
                24: "return None;",
                97: '("# title # #", "title #")',
            }
        },
    ),
    (
        "cross-stats-window",
        (
            "核对 docs/RUN_STATS.md 的 Historical windows 示例和 tests/stats_cli.rs "
            "中 24h 的统计测试。文档示例的 --as-of-unix-ms 是多少？测试用于筛选时间戳的区间"
            "在端点是否计入这一点上与文档一致吗？该 24h 报告断言排除了几条记录？"
            "只返回 JSON 对象，字段为 example_end_ms（整数）、bounds_agree（布尔值）和 excluded（整数）。"
        ),
        {"example_end_ms": 1728000000000, "bounds_agree": True, "excluded": 2},
        {
            "docs/RUN_STATS.md": {
                30: "--as-of-unix-ms 1728000000000",
                32: "Both endpoints are included.",
            },
            "tests/stats_cli.rs": {
                191: 'let day = ["--window", "24h"',
                192: "let report = input.stats(&day, 0)",
                195: ".filter(|(ts, _)| (start..=end).contains(ts))",
                202: '"outside_window_receipts":2',
            },
        },
    ),
    (
        "cross-spill",
        (
            "Check the MCP stdio run example in docs/OUTPUT_SPILL.md against "
            "TransportArtifacts::run in src/spill.rs. What max_spill_bytes does the "
            "example request, what per-stream byte ceiling does the implementation "
            "enforce, and does that ceiling match the documented upper bound? "
            "Return only a JSON object with example_bytes (integer), ceiling_bytes "
            "(integer) and ceilings_agree (boolean)."
        ),
        {"example_bytes": 32, "ceiling_bytes": 262144, "ceilings_agree": True},
        {
            "docs/OUTPUT_SPILL.md": {
                28: "1–262,144 per stream",
                30: '"max_spill_bytes":32',
            },
            "src/spill.rs": {
                69: "TRANSPORT_MAX_BYTES: usize = 256 * 1024",
                114: "if !(1..=TRANSPORT_MAX_BYTES).contains(&max_spill_bytes)",
            },
        },
    ),
    (
        "cross-batch",
        (
            "为批处理客户端核对 docs/BATCH_INPUTS.md 和 src/batch.rs 的预检规则。"
            "文档规定每个作业最多可以有多少个输入绑定？代码里 job.inputs.len() 的判断"
            "是否会拒绝恰好达到这个上限的作业？只因绑定数量过多被拒时的原始错误文本是什么？"
            "只返回 JSON 对象，字段为 documented_max（整数）、rejects_exact_max（布尔值）和 message（字符串）。"
        ),
        {"documented_max": 64, "rejects_exact_max": False, "message": "at most 64 inputs per job"},
        {
            "docs/BATCH_INPUTS.md": {61: "There are at most 64 bindings per job."},
            "src/batch.rs": {
                117: "if job.inputs.len() > 64",
                118: 'Err("at most 64 inputs per job".into())',
            },
        },
    ),
    (
        "cross-text-search",
        (
            r'Compare the output budget in docs/TEXT_SEARCH.md with the "x\nx next\n" '
            "fixture in tests/text_search_cli.rs. What is the documented minimum "
            "for --max-output-bytes? What output cap does that fixture set, and "
            "does its lines_scanned assertion contradict the documented rule for a "
            "matching line omitted at the output limit? Return only a JSON object "
            "with minimum_bytes (integer), fixture_bytes (integer) and contradicts (boolean)."
        ),
        {"minimum_bytes": 512, "fixture_bytes": 540, "contradicts": False},
        {
            "docs/TEXT_SEARCH.md": {
                11: "512 bytes–16 MiB",
                13: "a matching line omitted due to the output limit counts as scanned",
            },
            "tests/text_search_cli.rs": {
                66: r'fixture(b"x\nx next\n"',
                77: 'run(&["--literal=x", "--max-output-bytes=540"])',
                79: '"output_limit"',
                82: r'assert_eq!(r["matches"], json!([{"line":1,"text":"x\n"}]))',
                83: 'assert_eq!(r["lines_scanned"], 2)',
            },
        },
    ),
)

BANK = SourceBank(_CASES, _SOURCE_HASH)
