"""Independent source-reading cases pinned to a public Git commit."""

from snapshot_bank import SourceBank

# SHA-256 of sorted paths and original blobs, each followed by a NUL.
_SOURCE_HASH = "962b756a08531e992d3fa4cc00e1c749321ab90d31c892b60254024bfbabf534"

# Each quotation maps to its one-based physical line in the fixed blob.
_CASES = (
    (
        "lookup-crlf",
        (
            "准备移植 tests/first_match.py 中含汉字和 CRLF 的固定输入断言。"
            "请从直接写明 byte_offset 的那条期望记录中读出命中行号、字节偏移和完整的行文本，"
            "保留行尾字符。只返回 JSON 对象，字段为 line、byte_offset（整数）和 text（字符串）。"
        ),
        {"line": 2, "byte_offset": 6, "text": "中err[x]\r\n"},
        {
            "tests/first_match.py": {
                32: r'assert check("a\r\n中err[x]\r\nerr[y]".encode()',
                33: r'line=2, byte_offset=6, text="中err[x]\r\n"',
            }
        },
    ),
    (
        "lookup-streams",
        (
            "I need a fixture for a process result adapter. In src/process.rs, what "
            "does separates_streams_and_preserves_exit assert for the exit code, "
            "the success() boolean and the exact stderr text? Return only a JSON "
            "object with exit_code (integer), success (boolean) and stderr (string)."
        ),
        {"exit_code": 7, "success": False, "stderr": "problem"},
        {
            "src/process.rs": {
                667: "fn separates_streams_and_preserves_exit()",
                672: "assert_eq!(r.exit_code, Some(7))",
                673: "assert!(!r.success())",
                675: 'assert_eq!(r.stderr.text, "problem")',
            }
        },
    ),
    (
        "lookup-config-diagnostics",
        (
            "核对 tests/client_config_stage_cli.rs 里 "
            "codex_refuses_conflict_invalid_toml_sealed_tables_and_size_overflow 的诊断断言。"
            "输入为 mcp_servers = {} 时和使用 &max 时，分别要求诊断包含哪段英文原文？"
            "只返回 JSON 对象，字段为 sealed 和 oversized，均为字符串。"
        ),
        {"sealed": "cannot append", "oversized": "staged config exceeds"},
        {
            "tests/client_config_stage_cli.rs": {
                100: '("mcp_servers = {}", "cannot append")',
                109: '(&max, "staged config exceeds")',
                116: "diagnostic.contains(reason)",
            }
        },
    ),
    (
        "lookup-selector-race",
        (
            "For a concurrency regression, inspect the ThreadPoolExecutor block "
            "in tests/select_macos_lifecycle.py. How many workers are configured, "
            "which literal expectation is passed to the competing select calls, "
            "and which substring must appear in stale.stderr? Return only a JSON "
            "object with workers (integer), expectation (string) and diagnostic (string)."
        ),
        {"workers": 2, "expectation": "none", "diagnostic": "selector changed"},
        {
            "tests/select_macos_lifecycle.py": {
                36: "ThreadPoolExecutor(max_workers=2)",
                37: 'pool.submit(select, index, "none", False)',
                42: 'assert "selector changed" in stale.stderr',
            }
        },
    ),
    (
        "inspect-digest-read",
        (
            "审查 src/content_digest.rs 中 digest_inner 的读取边界。常规循环内一次读取最多请求"
            "多少字节？达到 max_bytes 后用于探测文件结尾的缓冲区有多少字节？如果探测又读到数据，"
            "返回的错误原文是什么？只返回 JSON 对象，字段为 chunk_bytes、probe_bytes（整数）和 "
            "message（字符串）。"
        ),
        {"chunk_bytes": 65536, "probe_bytes": 1, "message": "file exceeds scan budget"},
        {
            "src/content_digest.rs": {
                16: "BUFFER_BYTES: usize = 64 * 1024",
                64: "(max_bytes - bytes_hashed).min(BUFFER_BYTES as u64)",
                65: "file.read(&mut buffer[..limit])",
                75: "if bytes_hashed == max_bytes",
                76: "let mut probe = [0u8; 1]",
                78: "match file.read(&mut probe)",
                81: 'Ok(_) => return Err(invalid("file exceeds scan budget"))',
            }
        },
    ),
    (
        "inspect-compact-boundary",
        (
            "In tests/compact_cli.rs, follow the report helper and the final "
            "prefix-only input of the scan_cap_preserves_complete_lines_without_assuming_eof_or_validating_a_cut_line "
            "test. What is the prefix length in bytes, what stop_reason is expected "
            "for exact, and what complete boolean is asserted for past? Return only "
            "a JSON object with prefix_bytes (integer), exact_reason (string) and "
            "past_complete (boolean)."
        ),
        {"prefix_bytes": 8, "exact_reason": "scan_limit", "past_complete": True},
        {
            "tests/compact_cli.rs": {
                78: 'assert_eq!(value["complete"], reason == "eof")',
                79: 'assert_eq!(value["stop_reason"], reason)',
                166: r'let prefix = "ok\r\nok\r\n"',
                180: "f.input(prefix)",
                181: 'let exact = report(&f.compact(prefix.len(), 64, 1024), 3, "scan_limit", 1024)',
                185: 'let past = report(&f.compact(prefix.len() + 1, 64, 1024), 0, "eof", 1024)',
            }
        },
    ),
    (
        "inspect-fanout",
        (
            "准备复现 tests/fanout_workflows.py 的输入生成流程。请静态核对初始化 random.Random "
            "的种子、每轮生成的 pad 数组长度，以及全部循环成功完成时每台服务器会向 report "
            "贡献多少条记录。合计所有字段数量的配置，只统计实际追加的记录。只返回 JSON 对象，"
            "字段为 rng_seed、pad_length 和 rows_per_server，均为整数。"
        ),
        {"rng_seed": 77501, "pad_length": 35000, "rows_per_server": 90},
        {
            "tests/fanout_workflows.py": {
                41: "rng = random.Random(77501)",
                54: "for seed in range(-1, 30)",
                56: 'data["pad"] = [rng.randrange(100000) for _ in range(35000)]',
                60: "for k in [1, 2, 4]",
                61: "order = list(range(len(servers)))",
                64: "for i in order",
                66: "if seed >= 0",
                67: "report.append(dict(seed=seed, fields=k, arm=i, ms=t))",
            }
        },
    ),
    (
        "inspect-literal-search",
        (
            "Audit the request and response contract for src/text_search.rs. "
            "What is the maximum pattern length in bytes? Would read_file accept "
            "an otherwise valid pattern containing an LF? Which schema_version does "
            "scan put in its Report? Return only a JSON object with max_bytes "
            "(integer), accepts_lf (boolean) and schema_version (integer)."
        ),
        {"max_bytes": 4096, "accepts_lf": False, "schema_version": 1},
        {
            "src/text_search.rs": {
                7: "MAX_PATTERN_BYTES: usize = 4096",
                28: r"pattern.len() > MAX_PATTERN_BYTES || pattern.contains(['\r', '\n'])",
                29: 'return Err("text-search pattern must be 1..4096 UTF-8 bytes without CR or LF"',
                65: "schema_version: 1",
            }
        },
    ),
    (
        "cross-package-destination",
        (
            "Review the dangling destination symlink case in tests/package_macos.py "
            "against the destination check in scripts/package-macos.py. What is the "
            "test symlink's basename? Which os.path predicate checks the output, and "
            "does the exception type raised by that check match the test? Return only "
            "a JSON object with basename (string), predicate (string, bare function "
            "name) and exception_matches (boolean)."
        ),
        {"basename": "link.tar.gz", "predicate": "lexists", "exception_matches": True},
        {
            "tests/package_macos.py": {
                66: 'link = self.root / "link.tar.gz"',
                67: 'link.symlink_to(self.root / "not-created")',
                68: "with self.assertRaises(FileExistsError)",
                69: 'packager.package(link, "arm64")',
            },
            "scripts/package-macos.py": {
                65: "if os.path.lexists(output)",
                66: 'raise FileExistsError(f"output already exists: {output}")',
            },
        },
    ),
    (
        "cross-receipt-key",
        (
            "请把 tests/select_macos.py 中 test_receipt_boundaries 的重复键样例代入 "
            "scripts/select-macos.py 里解析构建回执的 JSON 逻辑。哪个函数被传给 object_pairs_hook？"
            "这个样例触发的完整错误文本是什么？测试里用于匹配这次异常的正则字符串是否包含了"
            "实际重复的键名？只返回 JSON 对象，字段为 hook（函数名字符串）、message（字符串）"
            "和 regex_names_key（布尔值）。"
        ),
        {
            "hook": "unique_object",
            "message": "duplicate receipt key: package",
            "regex_names_key": False,
        },
        {
            "tests/select_macos.py": {
                65: '{"package":"a","package":"b"}',
                66: 'self.assertRaisesRegex(ValueError, "duplicate receipt key")',
            },
            "scripts/select-macos.py": {
                50: "def unique_object(pairs)",
                53: "if key in result",
                54: 'raise ValueError(f"duplicate receipt key: {key}")',
                86: 'json.loads(files["praxis-agent/BUILD-RECEIPT.json"], object_pairs_hook=unique_object)',
            },
        },
    ),
    (
        "cross-lifecycle",
        (
            "Plan CI capacity for the sustained descriptor audit in docs/MACOS_PACKAGE.md "
            "using tests/mcp_lifecycle_stress.py. How many rounds per connection does "
            "the script default to? With the documented audit flags instead, how many "
            "total_cycles should it report across all peers and how many descriptor "
            "snapshots should each peer take? Count a cycle only once even if several "
            "sampling conditions apply. Return only a JSON object with default_rounds, "
            "total_cycles and snapshots_per_peer, all integers."
        ),
        {"default_rounds": 12, "total_cycles": 1024, "snapshots_per_peer": 33},
        {
            "docs/MACOS_PACKAGE.md": {34: "--audit-fds --rounds 256"},
            "tests/mcp_lifecycle_stress.py": {
                19: "PEERS = 4",
                20: "ROUNDS = 12",
                70: "checks = 0",
                71: "for cycle in range(rounds)",
                95: "if audit_fds",
                97: "if cycle == 0 or (cycle + 1) % 8 == 0 or cycle == rounds - 1",
                104: "checks += 1",
                121: "descriptor_snapshots=checks",
                130: "'--rounds', type=int, default=ROUNDS",
                146: "'total_cycles': PEERS * args.rounds",
            },
        },
    ),
    (
        "cross-mcp-initialize",
        (
            "要合并两套 MCP 测试的握手逻辑，请对照 tests/mcp_stdio.py 中 initialize() "
            "发出的主客户端请求和 tests/projection_edges.py 中 start(binary) 发出的请求。"
            "主客户端的 clientInfo.name 是什么？后一个请求用的是哪个 protocolVersion？两边请求的协议版本是否不同？"
            "只返回 JSON 对象，字段为 main_name、projection_version（字符串）和 versions_differ（布尔值）。"
        ),
        {
            "main_name": "praxis-v2-blackbox",
            "projection_version": "2024-11-05",
            "versions_differ": False,
        },
        {
            "tests/mcp_stdio.py": {
                177: "def initialize()",
                178: '"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "praxis-v2-blackbox"',
            },
            "tests/projection_edges.py": {
                125: "def start(binary)",
                131: 'protocolVersion="2024-11-05"',
            },
        },
    ),
)

BANK = SourceBank(_CASES, _SOURCE_HASH)
