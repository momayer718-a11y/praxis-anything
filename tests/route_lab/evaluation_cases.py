"""Held-out read-only maintenance questions on a pinned public source tree."""

from snapshot_bank import SourceBank

# SHA-256 of sorted relative paths and byte-exact blobs, each NUL-terminated.
_SOURCE_HASH = "6ce45f4dd68927c16ccb5acb286b1f92a2a0d581ded6631b39a2eb5d76a3bf58"

# The evidence identifies the relevant branches, operands and assertions.
# All line numbers are one-based. Only the goal is for the answering session.
_CASES = (
    (
        "lookup-discovery",
        (
            "整理环境诊断面板时，请在 src/doctor.rs 的 inspect 函数中核对 let tools = [ "
            "定义的工具清单。单列的 shell 不算在内。清单中一共几项，第一项和最后一项各是什么？"
            "只返回 JSON 对象，字段为 count（整数）、first 和 last（字符串）。"
        ),
        {"count": 10, "first": "rg", "last": "rustc"},
        {
            "src/doctor.rs": {
                81: "let tools = [",
                82: '"rg", "fd", "jq", "python3", "git", "curl", "node", "npm", "cargo", "rustc"',
            }
        },
    ),
    (
        "lookup-forward",
        (
            "I'm updating a batch CLI regression fixture. In tests/batch_cli.rs, use the "
            "assertions in mixed_input_uses_defaults_overrides_and_forward_dependencies. "
            "What stdout text is expected for the first result, what outcome for the "
            "second and what ID for the third? Return only a JSON object with "
            "first_stdout, second_outcome and third_id, all strings."
        ),
        {"first_stdout": "docs", "second_outcome": "timed_out", "third_id": "job-3"},
        {
            "tests/batch_cli.rs": {
                64: "fn mixed_input_uses_defaults_overrides_and_forward_dependencies()",
                76: 'assert_eq!(r[0]["result"]["stdout"]["text"], "docs")',
                77: 'assert_eq!(r[1]["result"]["outcome"], "timed_out")',
                78: 'assert_eq!(r[2]["id"], "job-3")',
            }
        },
    ),
    (
        "lookup-run-bytes",
        (
            "核对 tests/run_bytes_cli.rs 中 zero_cap_and_timeout_do_not_change_retention_rules "
            "的超时用例。该次调用传入的超时毫秒数、断言的退出码和保留的 stdout 字节是什么？"
            "只返回 JSON 对象，字段为 timeout_ms、exit_code（整数）和 stdout_hex"
            "（字符串，每字节两位小写十六进制，连续书写，不带前缀）。"
        ),
        {"timeout_ms": 1000, "exit_code": 124, "stdout_hex": "ff00"},
        {
            "tests/run_bytes_cli.rs": {
                62: '"--timeout-ms", "1000"',
                65: "assert_eq!(out.status.code(), Some(124))",
                66: r'assert_eq!(out.stdout, b"\xff\0")',
            }
        },
    ),
    (
        "lookup-prefix",
        (
            "Port the overlap_and_prefix_fallback fixture from src/readiness.rs "
            "to a byte-stream matcher test. Which ASCII pattern is passed to the "
            "constructor, and which match offset is expected on the final feed? "
            "Return only a JSON object with pattern (string) and offset (integer)."
        ),
        {"pattern": "ababac", "offset": 2},
        {
            "src/readiness.rs": {
                116: "fn overlap_and_prefix_fallback()",
                117: 'Matcher::new(b"ababac")',
                119: 'assert_eq!(m.feed(b"ac"), Ok(Some(2)))',
            }
        },
    ),
    (
        "inspect-timeout",
        (
            "排查执行请求的超时配置。请按 src/contract.rs 中 Workspace::validate "
            "使用的常量计算，省略 timeout_ms 时默认是多少毫秒，允许的最长时间是默认时长的多少倍？"
            "对于其他字段都合法、仅超时配置超过上限的请求，返回的完整错误原文是什么？"
            "只返回 JSON 对象，字段为 default_ms、factor（整数）和 message（字符串）。"
        ),
        {"default_ms": 30000, "factor": 120, "message": "timeout exceeds one hour"},
        {
            "src/contract.rs": {
                4: "DEFAULT_TIMEOUT_MS: u64 = 30_000",
                5: "MAX_TIMEOUT_MS: u64 = 3_600_000",
                48: "request.timeout_ms.unwrap_or(DEFAULT_TIMEOUT_MS)",
                49: "if timeout_ms > MAX_TIMEOUT_MS",
                50: 'Err("timeout exceeds one hour".into())',
            }
        },
    ),
    (
        "inspect-stats-schema",
        (
            "Trace a receipt compatibility failure in src/stats.rs. A row deserializes "
            "as a Receipt but uses an unsupported schema version. Which input version "
            "does scan require, what stop_reason is produced, and what exact status "
            "sentence does to_html select before adding the error line? Return only "
            "a JSON object with input_version (integer), stop_reason (string) and "
            "html_status (string, no markup)."
        ),
        {
            "input_version": 2,
            "stop_reason": "unsupported_schema",
            "html_status": "Partial: unsupported receipt schema.",
        },
        {
            "src/stats.rs": {
                122: '"unsupported_schema" => "Partial: unsupported receipt schema."',
                226: "if row.schema_version != 2",
                227: 'break ("unsupported_schema", Some(line))',
            }
        },
    ),
    (
        "inspect-reader",
        (
            "为物理行读取器补边界测试。请在 src/bounded_text.rs 中区分 Options 默认的总扫描字节上限"
            "和 Lines::new 给 BufReader 设置的缓冲容量。bytes_scanned 恰好等于扫描上限时，"
            "下次调用 Lines::next 会返回哪个 StopReason 变体？只返回 JSON 对象，字段为 "
            "scan_bytes、buffer_bytes（整数字节数）和 reason（字符串，保留 Rust 大小写，不带类型前缀）。"
        ),
        {"scan_bytes": 16777216, "buffer_bytes": 8192, "reason": "ScanLimit"},
        {
            "src/bounded_text.rs": {
                8: "const MIB: usize = 1024 * 1024",
                23: "max_scan_bytes: 16 * MIB",
                76: "BufReader::with_capacity(8192, input.take(options.max_scan_bytes as u64))",
                88: "if self.bytes_scanned == self.options.max_scan_bytes",
                89: "return Err(StopReason::ScanLimit)",
            }
        },
    ),
    (
        "inspect-native",
        (
            "Review tests/native_exec_cli.rs before moving the exec tests into CI. "
            "How many seconds does the streaming test allow for the initial PID "
            "message, and what text must the child echo after the parent sends input? "
            "Separately, what exit code does the supervisor flag rejection test "
            "assert for --json? Return only a JSON object with pid_timeout_s (integer), "
            "echo (string, omit the final newline) and flag_exit (integer)."
        ),
        {"pid_timeout_s": 5, "echo": "from stdin", "flag_exit": 2},
        {
            "tests/native_exec_cli.rs": {
                33: "receive.recv_timeout(std::time::Duration::from_secs(5))",
                45: r'assert_eq!(response, "from stdin\n")',
                78: 'args(["exec", "--json", "true"])',
                79: "assert_eq!(out.status.code(), Some(2))",
            }
        },
    ),
    (
        "cross-first-match",
        (
            "排查 first-match 命中后却没返回记录的情况。请核对 docs/FIRST_MATCH.md 和 "
            "src/first_match.rs。文档规定序列化 JSON 的默认输出上限是多少 KiB？若首个匹配行"
            "本身没超限，但完整报告序列化后超过上限，代码返回的状态码是多少？这个状态码是否与文档冲突？"
            "只返回 JSON 对象，字段为 default_kib、status（整数）和 conflicts（布尔值）。"
        ),
        {"default_kib": 64, "status": 3, "conflicts": False},
        {
            "docs/FIRST_MATCH.md": {
                7: (
                    "Exit 3 with scan_limit or output_limit is inconclusive.",
                    "64 KiB of serialized JSON.",
                ),
            },
            "src/first_match.rs": {
                24: "if json_len(&report)? <= options.max_output_bytes",
                25: "return Ok((report, 0))",
                27: "break (StopReason::OutputLimit, 3)",
            },
        },
    ),
    (
        "cross-wait",
        (
            "Compare docs/SESSION_READINESS.md with the wait_ready implementation "
            "in src/sessions.rs. What wait_ms does the documented request example "
            "use? For a valid wait on a registered session that matched before exit, "
            "which bare Rust status variant wins if cancellation is also set? "
            "Does that outcome preserve the documented behavior of a match after "
            "exit? Return only a JSON object with example_ms (integer), variant "
            "(string, original case) and preserves_match (boolean)."
        ),
        {"example_ms": 1000, "variant": "Ready", "preserves_match": True},
        {
            "docs/SESSION_READINESS.md": {
                12: '"action":"wait_ready","id":1,"wait_ms":1000',
                19: "A sticky match remains ready after process exit.",
            },
            "src/sessions.rs": {
                316: "let status = if readiness.matched_offset.is_some()",
                317: "Some(ReadyStatus::Ready)",
                318: "else if cancel.is_cancelled()",
                322: "else if shared.info.state == State::Exited",
            },
        },
    ),
    (
        "cross-digest",
        (
            "核查文档索引器遇到无效 UTF-8 时如何保留前缀。请对照 src/document.rs 里的 "
            "prefix_survives_invalid_text_or_line_limit 和 tests/preview_cli.rs 里 digest 的 bad.md 用例。"
            "前者的无效编码分支断言了哪个 StopReason 变体？两边断言的错误行号是否一致？"
            "CLI 测试断言保留下来的第一个标题原文是什么？只返回 JSON 对象，字段为 "
            "variant（字符串，保留 Rust 大小写，不带类型前缀）、same_line（布尔值）和 cli_title（字符串）。"
        ),
        {"variant": "InvalidUtf8", "same_line": True, "cli_title": "Good"},
        {
            "src/document.rs": {
                121: r'&b"# ok\n\xff\n"[..]',
                122: "assert_eq!(r.stop_reason, StopReason::InvalidUtf8)",
                123: "assert_eq!(r.error_line, Some(2))",
            },
            "tests/preview_cli.rs": {
                217: r'f.0.join("bad.md"), b"# Good\n\xff\n"',
                218: 'let bad = f.cli(&["digest", "bad.md"])',
                220: 'assert_eq!(json(&bad)["error_line"], 2)',
                221: 'assert_eq!(json(&bad)["headings"][0]["title"], "Good")',
            },
        },
    ),
    (
        "cross-client-config",
        (
            "Check Codex configuration compatibility across src/client_config.rs "
            "and tests/client_config_cli.rs. Which helper does the Client::Codex "
            "render arm call directly? What exact TOML table header does it emit "
            "after substituting SERVER_NAME, including brackets? Does that header "
            "differ from the one asserted by emits_standalone_toml_with_default_root? "
            "Return only a JSON object with helper (string, bare function name), "
            "header (string, no newline) and differs (boolean)."
        ),
        {"helper": "render_codex", "header": "[mcp_servers.praxis-next]", "differs": False},
        {
            "src/client_config.rs": {
                598: 'SERVER_NAME: &str = "praxis-next"',
                645: "Client::Codex => return render_codex(command, &args)",
                674: r"[mcp_servers.{SERVER_NAME}]\ncommand = {command}",
            },
            "tests/client_config_cli.rs": {
                330: "fn emits_standalone_toml_with_default_root()",
                336: r'b"[mcp_servers.praxis-next]\ncommand = ',
            },
        },
    ),
)

BANK = SourceBank(_CASES, _SOURCE_HASH)
