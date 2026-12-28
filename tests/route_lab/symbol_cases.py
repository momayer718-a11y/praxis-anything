"""Eight single-file symbol questions about a fixed public source tree."""

from snapshot_bank import SourceBank

# SHA-256 of each unmodified Git blob, plus the sorted path\0blob\0 stream.
_BLOBS = {
    "src/bin/praxis-next.rs": "a31ff1c6e14919277660d0ad6f470f40b1c4b7ca21c45ea301af2d53490de94d",
    "src/mcp.rs": "cb91acc9c9be6d9e63a17bcf2465cd3fcf6d3c47016614abde2c125a7d304b60",
    "tests/benchmark_mcp.py": "87f204e9be70e0f08a1eb3970f2135c736f3b8902eaa9e3db080f02ed2fb8881",
    "tests/paired_workflows.py": "c62a5df0215d26799233ddc94b791d5de94786a7ef6b5943b15dbc738c9b80d5",
    "tests/route_lab/artifacts.py": "b5f03349812919b46382cedc894daccedf5452f7af1301f425303f675c00aeff",
    "tests/route_lab/fixtures.py": "eb966a357c768702290f501bbddcb540c1ac7fc8d474f5d08682124732f7ab45",
    "tests/route_lab/transcript.py": "76b494afb60242f1fc134a0d0e54daaacbfef643bee1d342040bb7496c6525fc",
    "tests/shell_hook_cli.rs": "29fb1f4b5b1167a75b25a52d9a11174d6a98639d7693acb8cd84743213279b8b",
}
_SOURCE_HASH = "887391360d69122c022c2e6fdc208a049ac53367d687985442f9c3e6b2300fef"

# Physical line numbers are one-based. Evidence includes the named declaration.
_CASES = (
    (
        "symbol-admission-recovery",
        (
            "准备给并发回归测试补错误断言。请核对 src/mcp.rs 中的 "
            "execution_admission_is_bounded_and_recovers 和它调用的 Active::register。"
            "首次注册失败前，guards 收集了多少个句柄？释放 guards 后紧接着的注册是否成功？"
            "最后把 next 设为 u64::MAX 后，注册失败时传给 internal_error 的消息原文是什么？"
            "只返回 JSON 对象，字段为 guards_count（整数）、recovered（布尔值）和 overflow_message（字符串）。"
        ),
        {
            "guards_count": 8,
            "recovered": True,
            "overflow_message": "execution request ID exhausted",
        },
        {
            "src/mcp.rs": {
                90: "const MAX_ACTIVE_REQUESTS: usize = 8;",
                104: "impl Active {",
                105: "fn register(self: &Arc<Self>, cancel: Cancellation)",
                110: "if state.tasks.len() >= MAX_ACTIVE_REQUESTS {",
                116: "state.next = state",
                117: ".next",
                118: ".checked_add(1)",
                119: '.ok_or_else(|| McpError::internal_error("execution request ID exhausted", None))?',
                713: "fn execution_admission_is_bounded_and_recovers()",
                715: "let guards: Vec<_> = (0..MAX_ACTIVE_REQUESTS)",
                716: ".map(|_| active.register(Cancellation::default()).unwrap())",
                717: ".collect();",
                718: "assert!(active.register(Cancellation::default()).is_err());",
                719: "drop(guards);",
                720: "assert!(active.register(Cancellation::default()).is_ok());",
                721: "active.state.lock().unwrap().next = u64::MAX;",
                722: "assert!(active.register(Cancellation::default()).is_err());",
            }
        },
    ),
    (
        "symbol-slice-syntax",
        (
            "I'm adding range validation to a CLI wrapper. In src/bin/praxis-next.rs, "
            'what end line does parse_slice_range return for "007"? Does it accept '
            '"7:7"? For "7: 9" with a space after the colon, what exact error string '
            "does it return? Return only a JSON object with single_end (integer), "
            "accepts_equal (boolean) and space_error (string)."
        ),
        {
            "single_end": 7,
            "accepts_equal": True,
            "space_error": "expected N or START:END with positive, ordered decimal line numbers",
        },
        {
            "src/bin/praxis-next.rs": {
                1004: "fn parse_slice_range(value: &str)",
                1005: "fn line(value: &str) -> Option<usize>",
                1006: "if value.is_empty() || !value.bytes().all(|byte| byte.is_ascii_digit()) {",
                1007: "return None;",
                1009: "value.parse::<usize>().ok().filter(|line| *line != 0)",
                1012: "let (first, last) = value.split_once(':').unwrap_or((value, value));",
                1013: "match (line(first), line(last)) {",
                1014: "(Some(first), Some(last)) if first <= last => Ok((first, last)),",
                1015: '_ => Err("expected N or START:END with positive, ordered decimal line numbers".into()),',
            }
        },
    ),
    (
        "symbol-benchmark-sampling",
        (
            "我在复核基准测试的工作量和分位数口径。按 tests/benchmark_mcp.py 中 measure 的实现，"
            "一次完整运行只算 warm_mcp_batch_4 这一组，包含预热在内总共提交多少个 job？"
            "最终 samples_ms 保留多少个耗时样本？对这些样本排序后，p95_ms 取从零开始的哪个下标？"
            "只返回 JSON 对象，字段为 jobs_submitted、samples_kept 和 p95_index，均为整数。"
        ),
        {"jobs_submitted": 360, "samples_kept": 40, "p95_index": 37},
        {
            "tests/benchmark_mcp.py": {
                20: "JOBS = 8",
                21: "WARMUPS = 5",
                22: "SAMPLES = 40",
                25: "def measure(binary, root):",
                28: "for i in range(JOBS):",
                32: 'jobs.append((f"job-{i}", cmd, line, err))',
                73: "def batch(concurrency):",
                74: 'return call("run_batch", {"jobs": [{"id": ident, "cmd": cmd} for ident, cmd, _, _ in jobs],',
                87: '"warm_mcp_batch_4": (lambda: batch(4), check_batch),',
                91: "for iteration in range(WARMUPS + SAMPLES):",
                92: "order = list(variants)",
                94: "for name in order:",
                95: "invoke, check = variants[name]",
                97: "results = invoke()",
                100: "if iteration >= WARMUPS:",
                101: "timings[name].append(elapsed_ms)",
                110: '"p95_ms": sorted(values)[math.ceil(0.95 * len(values)) - 1], "samples_ms": values',
                111: "for name, values in timings.items()",
            }
        },
    ),
    (
        "symbol-lean-stdout",
        (
            'For a regression fixture using the "lean" arm of trial in tests/paired_workflows.py, '
            "follow request to find the one job ID placed in omit_stdout. Does trial require "
            'the first row’s stdout to contain a "text" key when expected is None? Does it '
            "require that key to be present when expected is a string? Return only a JSON "
            "object with omitted_job (string), text_on_failure (boolean) and text_on_success (boolean)."
        ),
        {"omitted_job": "source", "text_on_failure": True, "text_on_success": False},
        {
            "tests/paired_workflows.py": {
                18: "def request(arm, cap=524288,",
                39: 'if arm == "lean":',
                40: 'args["omit_stdout"] = ["source"]',
                41: 'return {"name": "run_batch", "arguments": args}',
                54: "def trial(arm, data, expected,",
                58: "request(arm, cap, source, mode)",
                62: "if expected is None:",
                64: 'if arm == "lean":',
                65: 'assert "text" in rows[0]["result"]["stdout"]',
                66: "else:",
                74: 'if arm == "lean":',
                75: 'out = rows[0]["result"]["stdout"]',
                76: 'assert out["omitted"] and "text" not in out and out["total_bytes"] == len(data)',
            }
        },
    ),
    (
        "symbol-hook-payload",
        (
            "移植 tests/shell_hook_cli.rs 里的 unrecognized_payloads_defer_and_oversize_errors_without_replaying_input "
            "时，需要区分 bounded 追加一个字节前后的输出。追加前，result 辅助函数要求标准输出恰好有几行？"
            "追加后，测试断言的退出码是多少，标准错误必须包含哪段表示大小的原文？"
            "只返回 JSON 对象，字段为 before_lines、after_code（整数）和 size_hint（字符串）。"
        ),
        {"before_lines": 1, "after_code": 2, "size_hint": "256 KiB"},
        {
            "tests/shell_hook_cli.rs": {
                19: "fn result(host: &str, route: bool, payload: &[u8]) -> Value {",
                23: "let line = std::str::from_utf8(&out.stdout).unwrap();",
                24: "assert_eq!(line.lines().count(), 1);",
                59: "fn unrecognized_payloads_defer_and_oversize_errors_without_replaying_input()",
                71: "let mut bounded = vec![b' '; praxis::shell_hook::MAX_PAYLOAD_BYTES];",
                72: 'assert_eq!(result("claude-code", true, &bounded), json!({}));',
                73: "bounded.push(b'x');",
                74: 'let out = invoke("claude-code", true, &bounded);',
                75: "assert_eq!(out.status.code(), Some(2));",
                77: 'assert!(String::from_utf8_lossy(&out.stderr).contains("256 KiB"));',
            }
        },
    ),
    (
        "symbol-oversize-fixture",
        (
            'I need to size a buffer for the "oversize" branch of case in tests/route_lab/fixtures.py. '
            "How many hex digits does tag produce, how many characters are in the history "
            "string alone before JSON encoding, and does compact insert a space after "
            "each key separator colon? Return only a JSON object with tag_digits (integer), "
            "history_chars (integer) and space_after_colon (boolean)."
        ),
        {"tag_digits": 8, "history_chars": 1430000, "space_after_colon": False},
        {
            "tests/route_lab/fixtures.py": {
                12: "def compact(o):",
                13: 'return json.dumps(o, ensure_ascii=False, separators=(",", ":"))',
                24: "def case(kind, seed):",
                27: "def tag():",
                28: 'return f"{r.getrandbits(32):08x}"',
                51: 'if kind in ("fields", "oversize", "small"):',
                53: 'if kind == "oversize":',
                54: 'obj["history"] = ("historical entry " + tag() + ";") * 55000',
                63: "compact(obj).encode(),",
            }
        },
    ),
    (
        "symbol-replay-order",
        (
            "我在写离线回放的单元测试。按 tests/route_lab/transcript.py 的 ReplayTurns.run，"
            "假设仅余一条有效记录，传入的 messages 和录制时唯一的区别是 JSON 对象的键顺序。"
            "在启用断言的情况下，提示内容校验能通过吗？返回元组的第一项取自记录的哪个键？"
            "本次调用后立即执行 exhausted() 会返回什么？只返回 JSON 对象，字段为 "
            "check_passes（布尔值）、reply_key（字符串）和 exhausted_after（布尔值）。"
        ),
        {"check_passes": True, "reply_key": "reply", "exhausted_after": True},
        {
            "tests/route_lab/transcript.py": {
                10: "def fingerprint(obj):",
                11: "canonical = json.dumps(",
                12: 'obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")',
                14: "return hashlib.sha256(canonical.encode()).hexdigest()",
                25: "return text, dict(metadata, reply=text, prompt_sha256=fingerprint(messages))",
                28: "class ReplayTurns:",
                32: "self.turns = iter(turns)",
                34: "def run(self, messages):",
                35: "turn = next(self.turns)",
                36: 'assert turn["prompt_sha256"] == fingerprint(messages)',
                37: 'return turn["reply"], dict(turn)',
                39: "def exhausted(self):",
                40: "return next(self.turns, None) is None",
            }
        },
    ),
    (
        "symbol-source-newlines",
        (
            "I'm checking newline handling in source_text in tests/route_lab/artifacts.py. "
            "Assume a known file whose expected digest covers LF text with several newlines. "
            "If the working copy differs only by conversion to CRLF, will the function invoke Git? "
            "If the working copy is absent and Git returns that same CRLF version, will the "
            "fallback pass validation? What string does the Git call set for GIT_NO_LAZY_FETCH? "
            "Return only a JSON object with invokes_git (boolean), fallback_passes (boolean) "
            "and no_lazy_fetch (string)."
        ),
        {"invokes_git": False, "fallback_passes": False, "no_lazy_fetch": "1"},
        {
            "tests/route_lab/artifacts.py": {
                31: "def source_text(base, name):",
                32: "expected = DIGESTS[name]",
                33: "path = base / name",
                34: r'raw = path.read_bytes().replace(b"\r\n", b"\n") if path.is_file() else b""',
                35: "if hashlib.sha256(raw).hexdigest() != expected:",
                37: "raw = subprocess.check_output(",
                38: '["git", "-C", str(base), "cat-file", "blob", SOURCE + ":" + name],',
                40: 'env=dict(os.environ, GIT_NO_LAZY_FETCH="1"),',
                44: "if hashlib.sha256(raw).hexdigest() != expected:",
                45: 'raise ValueError(f"Source digest mismatch for {name} at {SOURCE}")',
                46: 'return raw.decode("utf-8")',
            }
        },
    ),
)

BANK = SourceBank(_CASES, _SOURCE_HASH, _BLOBS)
