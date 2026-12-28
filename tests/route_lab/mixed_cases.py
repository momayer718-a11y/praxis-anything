"""Independent maintenance questions on the fixed public source snapshot."""

from snapshot_bank import SourceBank

_SOURCE_HASH = "0591c23dfc9ddc5a00971943ff24053c86096270f6239fa6de13a85cf263857a"

_CASES = (
    (
        "lookup-macos-audit",
        (
            "要把 macOS 验收拆成单独的 CI 步骤。请查 scripts/check-macos.sh，"
            "构建出的可执行文件相对 CARGO_TARGET_DIR 的路径是什么？lipo 用哪个选项核对架构？"
            "哪个 Python 脚本接收 --audit-fds？只返回严格 JSON 对象，恰含三个字符串字段 "
            "binary、arch_flag、audit_script。脚本路径按文件中相对仓库根目录的写法填写。"
        ),
        {
            "binary": "release/praxis-next",
            "arch_flag": "-verify_arch",
            "audit_script": "tests/mcp_lifecycle_stress.py",
        },
        {
            "scripts/check-macos.sh": {
                18: 'binary="$CARGO_TARGET_DIR/release/praxis-next"',
                19: 'lipo "$binary" -verify_arch "$(uname -m)"',
                21: 'tests/mcp_lifecycle_stress.py --binary "$binary" --audit-fds',
            }
        },
    ),
    (
        "lookup-loader",
        (
            "I am writing a test double for LocalModel in tests/route_lab/local_model.py. "
            "What value does __init__ pass for trust_remote_code, which function builds "
            "the sampler, and what limit does run default to? Return only a strict JSON "
            "object with exactly three fields, trust_remote_code (boolean), sampler "
            "(bare function name as a string) and limit (integer)."
        ),
        {"trust_remote_code": False, "sampler": "make_sampler", "limit": 128},
        {
            "tests/route_lab/local_model.py": {
                20: 'load(str(folder), tokenizer_config={"trust_remote_code": False})',
                23: "self.sampler = make_sampler(temp=0.0)",
                25: "def run(self, messages, limit=128)",
            }
        },
    ),
    (
        "lookup-role-mutation",
        (
            "准备迁移 tests/route_lab/test_prompt_order.py 里的 test_role_change_is_rejected。"
            "这个测试用哪个 arm 创建比较对象，把最后一条消息的角色改成什么，并期待抛出哪种异常？"
            "只返回严格 JSON 对象，恰含 arm、new_role、exception 三个字符串字段，异常只写类名。"
        ),
        {"arm": "auto", "new_role": "system", "exception": "ValueError"},
        {
            "tests/route_lab/test_prompt_order.py": {
                58: "def test_role_change_is_rejected(self)",
                60: 'h = suite.Comparison("auto")',
                62: 'data[-1]["role"] = "system"',
                63: "with self.assertRaises(ValueError)",
                64: "h.start(data, True)",
            }
        },
    ),
    (
        "lookup-escaped-input",
        (
            "I need to reproduce the final escaped-input regression in tests/route_lab/test_stages.py. "
            "For the case whose raw file is asserted to be smaller than 4096 bytes, how many "
            "double quotes form the noise value, how many actions are asserted for the full arm, "
            "and what reason is expected on its first result? Return only a strict JSON object "
            "with exactly quotes and actions (integers) and reason (string)."
        ),
        {"quotes": 1550, "actions": 3, "reason": "output_limit"},
        {
            "tests/route_lab/test_stages.py": {
                37: """noise='"' * 1550""",
                38: "assert path.stat().st_size < 4096",
                43: 'row = episode(binary, path, q, "full", full, host)',
                44: 'assert len(row["actions"]) == 3',
                45: 'assert row["actions"][0]["result"]["reason"] == "output_limit"',
            }
        },
    ),
    (
        "inspect-legacy-metrics",
        (
            "检查 tests/route_lab/summary.py 中 stats 对缺失字段的处理。20 条有效记录的 "
            "wall_ms 分别是整数 1 到 20。其中 12 条通过，proof 都为 true。另有 3 条 proof "
            "为 false，5 条省略 proof。仅两条通过的记录显式写了 strict_passed，值均为 false，"
            "其余记录都省略这个字段。只返回严格 JSON 对象，恰含统计结果中的 p95_ms、"
            "no_evidence、strict_passed 三个整数。"
        ),
        {"p95_ms": 19, "no_evidence": 3, "strict_passed": 10},
        {
            "tests/route_lab/summary.py": {
                63: "n = len(rows)",
                70: 'durations = sorted(r["wall_ms"] for r in rows)',
                83: 'strict_passed=sum(r.get("strict_passed", r["passed"]) for r in rows)',
                93: 'no_evidence=sum(r.get("proof") is False for r in rows)',
                103: "p95_ms=round(durations[math.ceil(0.95 * n) - 1], 2)",
            }
        },
    ),
    (
        "inspect-select-fixture",
        (
            "Port the JSONL select fixture in tests/route_lab/scale.py to another test runner. "
            "At the largest configured size, how many characters are in the first record's value, "
            "which zero-based record has a false flag, and how many records should match the "
            "filter? Return only a strict JSON object with exactly three integers, first_length, "
            "excluded_index and matches."
        ),
        {"first_length": 12500, "excluded_index": 1, "matches": 3},
        {
            "tests/route_lab/scale.py": {
                48: "SIZES = (12, 1550, 12500)",
                53: 'pad = ("stage ready region alpha 2025 absent summary " * (size // 32 + 2))[:size]',
                60: 'elif command == "select"',
                63: r'dict(flag=i != 1, value=pad if i == 0 else str(i))) + "\n" for i in range(4)',
                70: '"--match-pointer"',
                71: '"/flag"',
                72: '"--match-json"',
                73: '"true"',
                108: "for block, size in enumerate(SIZES, 1)",
                110: "raw = capture(binary, cwd, command, size)",
            }
        },
    ),
    (
        "inspect-timing-tolerances",
        (
            "排查 tests/route_lab/replay.py 中时间校验失败的原因。某条记录的 wall_ms 为 100，"
            "model_ms 为 90，tool_ms 为 10.015。各轮 model_ms 之和为 90.005，各次调用的 ms "
            "之和为 10.027。分别独立判断总耗时、模型耗时、工具耗时三条断言能否通过。"
            "只返回严格 JSON 对象，恰含 wall_ok、model_ok、tool_ok 三个布尔字段。"
        ),
        {"wall_ok": True, "model_ok": True, "tool_ok": False},
        {
            "tests/route_lab/replay.py": {
                67: 'assert r["wall_ms"] + 0.02 >= r["model_ms"] + r["tool_ms"]',
                68: 'abs(sum(t["model_ms"] for t in r["turns"]) - r["model_ms"]) < 0.01',
                69: 'abs(sum(t["ms"] for t in calls) - r["tool_ms"]) < 0.01',
            }
        },
    ),
    (
        "inspect-sealed-table",
        (
            "Our installer sees a valid Codex config containing only the inline table "
            "mcp_servers = {}. According to docs/CLIENT_CONFIG.md, what status should "
            "client-config-check report, can client-config-stage append the requested server, "
            "and what is the documented size cap for a staged file in MiB? Assume valid paths and "
            "options. Return only a strict JSON object with exactly status (string), "
            "can_append (boolean) and max_mib (integer)."
        ),
        {"status": "available", "can_append": False, "max_mib": 1},
        {
            "docs/CLIENT_CONFIG.md": {
                106: "`available` | 0 | No `praxis-next` entry in the inspected server map",
                162: "refuses layouts where the new table cannot be",
                163: "appended, such as a sealed `mcp_servers = {}` inline table",
                165: "same create-only, 1 MiB, private mode, and JSON receipt rules apply",
            }
        },
    ),
    (
        "cross-cache-isolation",
        (
            "对照 tests/route_lab/cache_check.py 和 tests/route_lab/prefix.py，检查第三次调用能否"
            "隔离前一次的缓存。假设第三次套用聊天模板后恰有 95 个输入 token，模型正常返回，"
            "所有断言通过。这次调用传入的生成上限是多少？实际的 reused 和 prefilled 各是多少？"
            "测试是否要求第三次与第二次的回复文本相同？只返回严格 JSON 对象，恰含 limit、"
            "reused、prefilled 三个整数和 same_reply 一个布尔值。"
        ),
        {"limit": 24, "reused": 0, "prefilled": 95, "same_reply": True},
        {
            "tests/route_lab/cache_check.py": {
                15: "second, b = model.run(h, 24)",
                17: "third, c = model.run(list(h), 24)",
                20: 'assert b["input"] == c["input"] and second == third',
            },
            "tests/route_lab/prefix.py": {
                22: "if messages is not self.history",
                23: "self.history = messages",
                24: "self.prefix = []",
                26: "common = 0",
                27: "for old, new in zip(self.prefix, ids[:-1])",
                35: "delta = ids[common:]",
                51: "step.prompt_tokens == len(delta)",
                58: "reused=common",
                59: "prefilled=step.prompt_tokens",
            },
        },
    ),
    (
        "cross-strict-turn",
        (
            "Extend the first test_grading example in tests/route_lab/test_mixed_grade.py "
            "to catch an integer used as a boolean. Which turn key does score populate from "
            "wrapped? Set wrapped=False and add the integer field object=1 to the only turn "
            "before calling grade in tests/route_lab/mixed_grade.py. Keep the original answer "
            "and evidence. Return only a strict JSON object with exactly turn_key (string), "
            "passed and strict_passed (the two resulting booleans)."
        ),
        {"turn_key": "unwrapped", "passed": True, "strict_passed": False},
        {
            "tests/route_lab/test_mixed_grade.py": {
                39: "turns=[dict(unwrapped=wrapped)]",
                41: "return grade(question, row)",
                166: "def test_grading(self)",
                168: "score([FIRST], HEAD, wrapped=True)",
                169: "dict(proof=True, correct=True, passed=True, strict_passed=False)",
            },
            "tests/route_lab/mixed_grade.py": {
                210: 'proof = evidence(item, row["actions"])',
                211: 'correct = type(row["answer"]) is dict and _same(row["answer"], item["expected"])',
                212: "passed = correct and proof",
                213: 'bare = bool(row["turns"]) and all(',
                214: 't.get("unwrapped") is False and t.get("object", True) is True',
                216: "strict_passed=passed and bare",
            },
        },
    ),
    (
        "cross-rotation",
        (
            "排查 tests/route_lab/test_measurement.py 里有标记的轮次为何被拒绝。"
            "用该测试的 first 和故障样本 second[::-1] 依次组成两个组，直接交给 "
            "tests/route_lab/replicates.py 的 check_orders，arms 为 manual、auto。"
            "只返回严格 JSON 对象，恰含四键。leading 是第一个组中题目 a 最先出现的 arm "
            "字符串，slots 是该 arm 在题目 a 的两组记录中共占过的不同位置数整数，"
            "orders_ok 和 positions_ok 分别表示函数末尾的轮次集合断言和位置覆盖断言能否通过。"
        ),
        {"leading": "manual", "slots": 1, "orders_ok": True, "positions_ok": False},
        {
            "tests/route_lab/test_measurement.py": {
                116: 'row("a", "manual", True, 60, 10)',
                117: 'row("a", "auto", True, 20, 5)',
                168: 'first = [dict(r, suite="study", order=1, mirror=False) for r in self.entries]',
                169: "second = [dict(r, order=2) for r in first[::-1]]",
                180: "second[::-1]",
            },
            "tests/route_lab/replicates.py": {
                21: "n = len(arms)",
                27: 'order = rows[0]["order"]',
                29: "orders.add(order)",
                30: "for j, r in enumerate(rows)",
                36: 'key = r["seed"], r["kind"]',
                38: 'positions[key, r["arm"]].add(j % n)',
                39: "assert orders == set(range(1, n + 1))",
                40: "assert all(len(seen) == n for seen in positions.values())",
            },
        },
    ),
    (
        "cross-manifest-bytes",
        (
            "I am reimplementing the receipts batch checksum in tests/route_lab/prepare.py "
            "using the files produced by tests/route_lab/receipts.py. On a successful freeze, "
            "what file does the batches entry for receipts hash, how many individual JSON "
            "receipts does that file index, and does its final newline enter the digest? "
            "Return only a strict JSON object with exactly path (POSIX path relative to the "
            "output directory as a string), count (integer) and includes_newline (boolean)."
        ),
        {"path": "receipts/hashes", "count": 24, "includes_newline": True},
        {
            "tests/route_lab/prepare.py": {
                26: 'with path.open("rb") as stream',
                27: 'hashlib.file_digest(stream, "sha256")',
                35: 'receipts=output / "receipts"',
                43: "(receipts, opts.receipts)",
                49: "module.freeze(binary, destination)",
                72: "batches={",
                73: 'd.name: digest(d / "hashes")',
                74: "for d in (opts.receipts, opts.folder, opts.heldout, edge, sizes)",
            },
            "tests/route_lab/receipts.py": {
                219: "assert len(CASES) == len({c[0] for c in CASES}) == 24",
                242: 'f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(dest.glob("*.json"))',
                244: "assert len(manifest) == len(set(manifest.values())) == len(CASES)",
                245: r'(dest / "hashes").write_text(compact(manifest) + "\n")',
            },
        },
    ),
)

BANK = SourceBank(_CASES, _SOURCE_HASH)
