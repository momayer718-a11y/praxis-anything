"""Transfer questions with pinned source, command range and raw receipt evidence."""

from snapshot_bank import Case, ReceiptBank

MANIFEST_SHA256 = "3cd1bc0d03f4ad235dfd7d328f022075a45ca4dd231003666aaa5b0d32dfcd7e"

CASES = (
    # Final entry
    Case(
        "batch-review",
        "tests/mcp_stdio.py",
        "381:412",
        "zh",
        "我准备在这段批处理测试收尾的地方加一条评审意见。请把切片末行的源码行号填进 anchor，原文连同缩进填进 quote。",
        "anchor:line quote:text",
    ),
    Case(
        "hash-footer",
        "docs/FILE_HASH.md",
        "compact",
        "en",
        "The preview of the hashing guide looks cut off. What exact text closes the list of runs? Keep its line ending in footer.",
        "footer:text",
    ),
    Case(
        "direct-deps",
        "Cargo.lock",
        "553:562",
        "zh",
        "项目直接依赖列表的结尾需要校对。把这段清单最下面那条记录按原样给我，前导空格和标点都要保留，再附上锁文件中的行号。",
        "literal:text at:line",
    ),
    # Both endpoints
    Case(
        "ignore-rules",
        ".gitignore",
        "1:5",
        "en",
        "I'm checking the edges of our ignore list. Which pattern opens this preview and which closes it? Preserve the slashes.",
        "opening_rule:text closing_rule:text",
    ),
    Case(
        "macos-checks",
        "scripts/check-macos.sh",
        "12:23",
        "zh",
        "验收日志里缺了两条命令。请从返回的命令块中补出开头和结尾各一行，依次写到 before 和 after，变量、引号都照抄。",
        "before:text after:text",
    ),
    Case(
        "session-args",
        "src/mcp.rs",
        "77:87",
        "en",
        "For the session argument review, put the source number of the top line in begins_at and copy the bottom line verbatim into closing_field, indentation included.",
        "begins_at:line closing_field:text",
    ),
    # First entry
    Case(
        "log-title",
        "docs/FIRST_MATCH.md",
        "1:9",
        "zh",
        "帮我填日志检索文档的导航卡片。标题就用这次预览最上面一行的原文，Markdown 标记也带上。",
        "title_md:text",
    ),
    Case(
        "doctor-link",
        "src/doctor.rs",
        "outline",
        "en",
        "Where does the executable discovery outline begin? For an IDE link, take the first declaration's exact name as target and its source line as location.",
        "target:name location:line",
    ),
    Case(
        "transport-opening",
        "tests/mcp_stdio.py",
        "177:234",
        "zh",
        "我要给传输测试加一个可折叠区域，从当前片段的起始行折叠。请给出那行的完整文本和原文件行号，左边的空格也保留。",
        "caption:text fold_from:line",
    ),
    # One-based ordinal in the receipt
    Case(
        "migration-export",
        "docs/MIGRATION_STATUS.md",
        "compact",
        "en",
        "I'm proofreading a migration guide export. Copy the text of run number 37, counting from one and including blank runs. Leave the markup and final newline intact.",
        "render_input:text",
        37,
    ),
    Case(
        "artifact-errors",
        "src/mcp.rs",
        "231:259",
        "zh",
        "报错信息要对照源码检查。我标记了这段预览里的第十五行，从第一行算起，空白行也占一行。请给出它的源码行号和逐字原文，保留缩进。",
        "origin:line snippet:text",
        15,
    ),
    Case(
        "lockfile-diff",
        "Cargo.lock",
        "5:18",
        "en",
        "A lockfile diff flags the eighth line shown here. Count the top line as one. What exact text should I search for, including whitespace and punctuation, and where is it in the source?",
        "needle:text source_row:line",
        8,
    ),
    # Unique midpoint
    Case(
        "discovery-sample",
        "src/doctor.rs",
        "compact",
        "zh",
        "抽查环境诊断源码的压缩结果。请选左右段数相同的那个压缩段，按段计数，别展开。把它的起始行号和原文给我，保留缩进与行尾换行。",
        "starts_on:line sample:text",
    ),
    Case(
        "notice-layout",
        "LICENSE",
        "189:201",
        "en",
        "For a layout check on the notice template, copy the line with just as many displayed lines above as below. Count blank lines too. Preserve all leading spaces and include the source line number.",
        "verbatim:text original_line:line",
    ),
    Case(
        "cancel-breakpoint",
        "tests/mcp_stdio.py",
        "472:500",
        "zh",
        "取消请求的测试要分两人检查，两边都从这段切片的正中行开始。断点应该打在原文件第几行？把断点处的代码也原样贴出来，保留缩进。",
        "breakpoint:line statement:text",
    ),
    # Top-level metadata
    Case(
        "hash-accounting",
        "docs/FILE_HASH.md",
        "1:9",
        "en",
        "I'm tracking the cost of previewing the file hash instructions. From this command's own counters, put output bytes in sent and scanned input bytes in read.",
        "sent:output_bytes read:bytes_scanned",
    ),
    Case(
        "transport-scan",
        "src/mcp.rs",
        "608:685",
        "zh",
        "服务关闭流程的源码只截了一段。我想在读取日志中补上本次已扫描的总行数和停止原因。请按顶层记录填写，原因保持原值。",
        "progress:lines_scanned stopped_by:stop_reason",
    ),
    Case(
        "license-meter",
        "LICENSE",
        "1:176",
        "en",
        "For the notice preview's usage log, how many bytes did the reader scan and how many physical lines did it scan? Use the recorded totals.",
        "input_size:bytes_scanned physical_lines:lines_scanned",
    ),
)

BANK = ReceiptBank("transfer", CASES, MANIFEST_SHA256)
