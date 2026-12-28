PAIRS = {
    "extra_history": (
        "cb191093ba62bf4bc844d1126d499ae0f4a44cbe",
        "462cc70153482dd7ee61dd8d10b2525166189c6a",
    ),
    "extra_archive": (
        "462cc70153482dd7ee61dd8d10b2525166189c6a",
        "9435f7f829a995e09938c206b34640d4d2cacf4e",
    ),
    "extra_parser": (
        "9435f7f829a995e09938c206b34640d4d2cacf4e",
        "a102b9bbbdc461db6d6d6a50ed3846caffdd91b2",
    ),
    "extra_cache": (
        "a102b9bbbdc461db6d6d6a50ed3846caffdd91b2",
        "a8baa96a19b7bb58329f931492867830a43778f5",
    ),
    "extra_timing": (
        "9ac95a8fed53f44d75dbdaa777b08473bac83c9d",
        "bc8f71c074073f5cad4511f8f787ef16879879e5",
    ),
    "extra_callback": (
        "b8476f520aae244be33e10272ac09dc872799e7a",
        "230865e81a9967d2f1869778066809f5b911e929",
    ),
}


def append(add):
    add(
        "extra_formatter",
        "extra_history",
        "docs/DOCUMENT_MIGRATION.md",
        "审查迁移指南中旧输出格式化器的来源与适用范围。只返回严格 JSON 对象，恰含四键。"
        "same_revision 为布尔值，表示旧版 PRAXIS_MAX_OUTPUT_BYTES 所在句的 formatter 链接"
        "是否指向新版开头指定的历史修订。dependency 和 production 均为按旧版、新版排列的"
        "布尔数组，分别表示文档是否将该修订列为构建依赖、是否在末段将旧格式化器称为"
        "仍在生产使用的实现。budgets 为新版所列旧格式化器单次运行、批处理的默认渲染字节数"
        "组成的有序整数数组。",
        {
            "same_revision": True,
            "dependency": [False, False],
            "production": [True, False],
            "budgets": [16384, 8800],
        },
        (10, 11, 100, 101, 127, 128, 129),
        (10, 11, 12, 101, 102, 128, 129, 130),
    )
    add(
        "extra_inventory",
        "extra_archive",
        "scripts/package-macos.py",
        "Review whether an old Cargo dep-info file still passes source_inventory after this change. "
        "Assume observed equals the old SOURCES set exactly and all path, parsing and hashing steps "
        "succeed. Return only a strict JSON object with exactly three keys. added is the sorted array "
        "of new paths in SOURCES after expansion, relative to the project root. stale is an array of "
        "two strings, before then after, giving the exception class from source_inventory or an empty "
        "string on success. receipt_key is the exact top-level key holding the source_inventory result "
        "in a successful new build receipt.",
        {
            "added": ["src/first_match.rs", "src/route.rs"],
            "stale": ["", "ValueError"],
            "receipt_key": "local_dep_info_sha256",
        },
        (18, 19, 20, 21, 36, 47, 48, 50),
        (18, 19, 20, 21, 36, 47, 48, 49, 50, 79, 121, 125),
    )
    add(
        "extra_reply",
        "extra_parser",
        "tests/route_lab/bench.py",
        "核对 parse 对边界回复的兼容性。用 CPython 标准库，依次传入五个 JSON 文本。"
        '前三个均为只含一个键的对象，分别是 "op" 对应 16375 个 ASCII x，'
        '"op" 对应 8188 个字符 é（每个均为 U+00E9），"answer" 对应 20000 个 ASCII x，'
        '各值均为字符串。最后两个文本分别是 {"n":1e400} 和 {"a":{"n":1,"n":2}}。'
        "只返回严格 JSON 对象，恰含 before 和 after 两键，分别为旧版和新版按上述顺序"
        "是否返回字典的五个布尔值组成的数组。",
        {
            "before": [True, True, True, True, False],
            "after": [True, False, True, False, False],
        },
        (22, 23, 24, 25, 26, 27, 30, 31, 32, 33),
        (22, 23, 24, 25, 26, 27, 30, 31, 35, 36, 37, 38, 39, 40),
    )
    add(
        "extra_reuse",
        "extra_cache",
        "tests/route_lab/summary.py",
        "启用断言，审查 read_rows 能否继续汇总两轮记录。四个文件各只有一条记录，"
        "第一轮 input、output 分别为 10、2，第二轮为 15、3。其余字段有效且总量一致。"
        "按 (prefilled, reused) 表示缓存字段，缺失表示两字段都不存在。前三个文件首轮均为 "
        "(10, 0)，次轮依次为 (3, 12)、(2, 13)、缺失。第四个文件两轮都缺失。"
        "只返回严格 JSON 对象，恰含 before 和 after 两键。每键为对应版本按文件顺序"
        "返回的四个 fresh 整数值组成的数组，触发断言的位置填 JSON null。",
        {"before": [18, 17, 30, 30], "after": [18, None, None, 30]},
        (11, 29, 30, 31, 32, 33, 34),
        (11, 17, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56),
    )
    add(
        "extra_outlier",
        "extra_timing",
        "tests/route_lab/replicates.py",
        "Audit the timing comparison from combine on one valid run with 20 distinct questions and "
        "two arms. For 18 questions the (baseline, target) wall_ms pair is (100, 75). The other "
        "two pairs are (800, 470) and (400, 1480). Only the target attempt at 1480 failed. "
        "Return only a strict JSON object with exactly four keys and integer values. old_drop is the "
        "old median_wall_drop for the baseline under vs. median, omitted and remaining are the new "
        "timing_sensitivity values for median_question_saved_pct, slow_questions_omitted and "
        "remaining_time_saved_pct respectively. Express percentages as signed numbers without a "
        "percent sign.",
        {"old_drop": -10, "median": 25, "omitted": 1, "remaining": 30},
        (99, 117, 139, 141, 142, 144, 146, 152, 153),
        (
            99,
            104,
            106,
            107,
            108,
            109,
            110,
            111,
            122,
            123,
            124,
            127,
            130,
            131,
            133,
            134,
            135,
            159,
            193,
        ),
    )
    add(
        "extra_withheld",
        "extra_callback",
        "tests/route_lab/candidate_host.py",
        "Review how Comparison._locate handles metadata from a fetch adapter. In two independent "
        'calls with empty meter.calls, a stub returns ({"reason":"miss"}, "q"). If it receives '
        'on_withheld, it calls that callback once before returning, with {"bytes":17} in the first '
        'test and {"route":"other"} in the second. Assume all other state is valid. Return only a '
        "strict JSON object with exactly three keys, each a two-element array ordered before then "
        "after. stored gives the first test's recorded bytes value or null if absent. collision gives "
        "the second test's exception class name or an empty string on success. writes gives the "
        "integer length of meter.calls after the second test, even on exception.",
        {"stored": [None, 17], "collision": ["", "TypeError"], "writes": [1, 0]},
        (44, 45, 46, 47, 48, 49, 50, 51, 52),
        (44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54),
    )
