"""Confirmation questions on held-out public files, derived from transfer_inputs.py."""

from snapshot_bank import Case, ReceiptBank

MANIFEST_SHA256 = "1939267cc3b1bb1922167c14e32b31006a207d558cc7773680d1d99194531d07"

CASES = (
    # Last entry
    Case(
        "hook-helper",
        "src/shell_hook.rs",
        "outline",
        "zh",
        "给 Shell Hook 的代码索引补上最后一条跳转链接。请按符号表的顺序，取末项的原名和源码行号。",
        "label:name row:line",
    ),
    Case(
        "hook-footer",
        "docs/SHELL_HOOK.md",
        "compact",
        "en",
        "The exported hook guide may be missing its closing note. Copy the text of the final run exactly, including its line ending.",
        "copy:text",
    ),
    Case(
        "batch-defaults",
        "src/bin/praxis-next.rs",
        "955:991",
        "zh",
        "核对批处理默认参数的处理顺序。我想在这个片段的最后一行留评审意见，请给出该行在原文件里的行号和完整代码，保留缩进。",
        "row:line code:text",
    ),
    # Both endpoints
    Case(
        "hook-test-links",
        "tests/shell_hook_cli.rs",
        "outline",
        "en",
        "I need two bookmarks for reviewing the hook tests. What source lines do the first and last entries in the symbol index point to, respectively?",
        "start:line end:line",
    ),
    Case(
        "library-edges",
        "src/lib.rs",
        "compact",
        "zh",
        "检查库入口文件压缩后有没有丢掉开头的注释或末尾的声明。请按顺序抄出第一段和最后一段的原文，保留行尾换行。",
        "first:text last:text",
    ),
    Case(
        "hook-example",
        "docs/SHELL_HOOK.md",
        "9:10",
        "en",
        "I'm restoring the shell example in the hook guide. Copy the top and bottom lines of this excerpt in order. Keep all spaces, quotes and backslashes.",
        "begin:text end:text",
    ),
    # First entry
    Case(
        "writer-link",
        "src/bin/praxis-next.rs",
        "341:383",
        "zh",
        "给命令行输出函数加一个折叠标记。请把片段第一行在源文件中的行号和那一行的完整原文给我。",
        "row:line code:text",
    ),
    Case(
        "fixture-header",
        "tests/shell_hook_cli.rs",
        "compact",
        "en",
        "For the test file's documentation header, quote the opening run verbatim, including the comment marker and trailing newline.",
        "header:text",
    ),
    Case(
        "payload-limit",
        "src/shell_hook.rs",
        "12:16",
        "zh",
        "我想把输入大小上限的声明贴进接口说明。请复制这段摘录最上面一行的原文，并标明源码行号。",
        "code:text row:line",
    ),
    # One-based ordinal
    Case(
        "cli-index",
        "src/bin/praxis-next.rs",
        "outline",
        "en",
        "An IDE bookmark refers to item 8 in the CLI symbol index. Counting from one in the order shown, what is its exact name and source line?",
        "entry:name row:line",
        8,
    ),
    Case(
        "boundary-fixture",
        "tests/shell_hook_cli.rs",
        "58:77",
        "zh",
        "排查超长输入的边界测试时，我在这段摘录的第 14 行做了标记。第一行算 1，空行也算。请核对标记处的源码行号和原文，保留缩进。",
        "row:line code:text",
        14,
    ),
    Case(
        "module-list",
        "src/lib.rs",
        "24:42",
        "en",
        "My review note points to the 11th line of this module list excerpt. Count the first line as one and include attribute lines. Copy the line exactly and give its original line number.",
        "code:text row:line",
        11,
    ),
    # Unique midpoint
    Case(
        "hook-sample",
        "src/shell_hook.rs",
        "compact",
        "zh",
        "抽查 Shell Hook 源码压缩后的缩进。按段计数，不展开重复段。取前后段数相同的那一段，给出起始行号和完整原文，保留行首空格和行尾换行。",
        "row:line copy:text",
    ),
    Case(
        "guide-wrap",
        "docs/SHELL_HOOK.md",
        "25:29",
        "en",
        "For a line wrapping check on the deployment notes, copy the line with equally many lines above and below it in this excerpt. Include the original line number.",
        "copy:text row:line",
    ),
    Case(
        "range-validation",
        "src/bin/praxis-next.rs",
        "1005:1013",
        "zh",
        "两人从这段范围解析代码的正中行开始向两边审阅。空行也计入行数。请给出正中行的源码行号和逐字原文，保留缩进。",
        "row:line code:text",
    ),
    # Top-level metadata
    Case(
        "library-budget",
        "src/lib.rs",
        "outline",
        "en",
        "For the library indexing budget, how many input bytes were scanned and how many bytes were emitted? Use the totals recorded by the command.",
        "scanned:bytes_scanned emitted:output_bytes",
    ),
    Case(
        "runtime-scan",
        "src/bin/praxis-next.rs",
        "1019:1164",
        "zh",
        "想核对读取命令行程序末段时的扫描开销。请从本次回执的顶层记录中提取已扫描的物理行数和停止原因原值。",
        "rows:lines_scanned reason:stop_reason",
    ),
    Case(
        "test-preview",
        "tests/shell_hook_cli.rs",
        "19:27",
        "en",
        "I'm entering the cost of previewing the hook test helper in our usage log. Copy the scanned byte count and physical line count from the receipt's top-level scan totals.",
        "bytes:bytes_scanned rows:lines_scanned",
    ),
)

BANK = ReceiptBank("confirmation", CASES, MANIFEST_SHA256)
