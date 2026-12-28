"""Independent receipt tasks. Python 3.11+, standard library, no network or model.

All inputs are original deterministic examples held in this module. Only the
source document is supplied to the executable. Position and value bindings,
including rejection witnesses, are for the evaluator and never enter a prompt.
"""

import argparse
import hashlib
import json
import re
import subprocess
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

TABLES = {"digest": "headings", "outline": "symbols", "compact": "runs", "slice": "lines"}
TEXT = {"title", "text", "name", "kind", "language", "stop_reason"}


def _require(test, what):
    if not test:
        raise ValueError(what)


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _lines(*lines):
    return "\n".join(lines) + "\n"


def _md(*sections):
    return "\n\n".join(sections) + "\n"


def _repeat(*segments):
    return "".join((text + "\n") * n for text, n in segments)


def _ask(topic, spec):
    zh = bool(re.search("[\u4e00-\u9fff]", topic))
    shape = []
    for alias, field, _ in spec:
        kind = ("字符串" if zh else "string") if field in TEXT else ("整数" if zh else "integer")
        shape.append('"' + alias + '":' + kind)
    obj = "{" + ",".join(shape) + "}"
    return topic + ("只返回 " + obj + "。" if zh else " Return only " + obj + ".")


def _q(name, block, op, text, topic, *spec):
    return name, block, op, text, _ask(topic, spec), spec, None


def _negative(name, op, text, topic, alias, field, select):
    return name, 0, op, text, _ask(topic, [(alias, field, None)]), (), select


def _cases():
    # Positions in this private answer key are one-based, -1 for the last,
    # 0 for the unique middle, and None for document-level scalars.
    yield _q(
        "riverwalk",
        1,
        "digest",
        _md(
            "# 河岸自然课",
            "集合时请把纸质地图发给各组。",
            "## 下到浅滩前",
            "留一名领队在台阶上等候。",
            "### 水鸟观察",
            "把看到的鸟画进记录卡，不用追近。",
            "## 离开步道",
            "按颜色清点借用物品。",
            "### 望远镜归还",
            "把镜头盖一起放回布袋。",
        ),
        "自然课手册的目录在什么标题处结束？我需要标题原文和它的层级。",
        ("caption", "title", -1),
        ("depth", "level", -1),
    )

    yield _q(
        "greenway",
        1,
        "digest",
        _md(
            "# Crescent Greenway steward handbook",
            "Follow the route from east to west. Report damage to the volunteer desk.",
            *[
                f"## Reach {n:02d} — {place}\n\nWalk the {side} edge and record any loose boards."
                for n in range(1, 11)
                for place, side in (
                    ("East stile", "north"),
                    ("Marsh bridge", "outside"),
                    ("Old lime kiln", "lower"),
                    ("Willow steps", "west"),
                    ("Gatehouse", "upper"),
                    ("Towpath", "inside"),
                    ("Boat store", "south"),
                    ("Mill lane", "east"),
                )
            ],
            "## Winter diversion notes",
            "The ranger keeps spare detour signs by the pump.",
        ),
        "Which heading closes this handbook, and on which source line does it appear?",
        ("caption", "title", -1),
        ("row", "line", -1),
    )

    yield _q(
        "kilnbook",
        1,
        "outline",
        _lines(
            "//! Dry weights for a pottery kiln load.",
            "pub type Grams = u32;",
            "",
            "pub struct Load { pub clay: Grams, pub shelf: Grams }",
            "pub const EMPTY: Grams = 0;",
            "",
            "pub fn gross(load: &Load) -> Grams { load.clay + load.shelf }",
            "pub fn shelf_only(load: &Load) -> bool { load.clay == EMPTY }",
        ),
        "I need the identifier of the final declaration listed in the pottery module's outline.",
        ("identifier", "name", -1),
    )

    yield _q(
        "lanterns",
        1,
        "outline",
        _lines(
            "//! Labels engraved on the lantern controller terminals.",
            "pub type Contact = u16;",
            "",
            *[
                f"pub const PANEL_{panel}_LAMP_{i:02d}: Contact = {base + i};"
                for panel, base in zip("ABCDEFGH", range(0, 128, 16))
                for i in range(1, 13)
            ],
            "",
            "pub fn circuit_number(pin: Contact) -> Contact { (pin - 1) / 16 + 1 }",
        ),
        "按程序大纲里的排列，排到最后的是哪个声明？抄出标识符，附上定义所在行号。",
        ("id", "name", -1),
        ("row", "line", -1),
    )

    yield _q(
        "printshop",
        1,
        "slice",
        _lines("油墨刮刀一把", "棉布两条", "试版纸一叠", "网框固定夹四只", "浅灰色吸水毡一张"),
        "印刷室的领料清单以哪一行收尾？整行原样抄录。",
        ("entry", "text", -1),
    )

    yield _q(
        "glaze",
        1,
        "compact",
        _repeat(
            ("weigh frit", 3),
            ("screen powder", 4),
            ("rinse bucket", 2),
            ("rest", 1),
            ("mix", 8),
            ("check density", 3),
            ("stir", 6),
            ("dip tile", 5),
            ("drain", 4),
            ("mark rack", 2),
            ("dry rack", 9),
        ),
        "Adjacent identical workshop notes have been collapsed. How many original rows does the final group represent?",
        ("copies", "count", -1),
    )

    yield _q(
        "backstage",
        2,
        "digest",
        _md(
            "# Backstage call sheet",
            "Pin a copy to the wardrobe door.",
            "## Sound check",
            "Only the stage manager calls cues.",
            "## Prop table",
            "Lay out the brass bell and paper map.",
            "### Changeover",
            "Keep the middle aisle clear.",
            "## Company bows",
            "Raise the house lights on the last bell.",
        ),
        "For the programme insert, copy the opening and closing headings of the full outline in that order.",
        ("opening", "title", 1),
        ("closing", "title", -1),
    )

    yield _q(
        "ticketroll",
        2,
        "outline",
        _lines(
            "//! Box office roll counters.",
            "pub type StubNumber = u32;",
            "pub struct Roll { pub first: StubNumber, pub used: u32 }",
            "",
            "pub fn next_stub(r: &Roll) -> StubNumber { r.first + r.used }",
            "pub const CAPACITY: u32 = 250;",
            "pub fn tickets_left(r: &Roll) -> u32 { CAPACITY.saturating_sub(r.used) }",
        ),
        "从票卷模块的声明清单两端各取一个标识符，第一个和最后一个分别是什么？",
        ("begin", "name", 1),
        ("end", "name", -1),
    )

    yield _q(
        "studioboard",
        2,
        "slice",
        _lines(
            *[
                f"{hour:02d}:{minute:02d}  Studio {room}  {lesson}"
                for hour in range(8, 18)
                for minute, lesson in (
                    (0, "Hand building"),
                    (20, "Wheel practice"),
                    (40, "Glazing"),
                )
                for room in ("Dune", "Lake", "Pine")
            ]
        ),
        "Please transcribe both ends of the timetable, the first line and the last line. Preserve the spacing.",
        ("opening", "text", 1),
        ("closing", "text", -1),
    )

    yield _q(
        "skybox",
        2,
        "slice",
        _lines(
            "顶光区 A 组", "追光位 C 组", "侧幕区 B 组", "背景区 E 组", "过道灯 F 组", "台口灯 D 组"
        ),
        "灯光师需要核对这份清单的首尾两条记录。请按原文分别写出。",
        ("top", "text", 1),
        ("bottom", "text", -1),
    )

    yield _q(
        "conveyor",
        2,
        "compact",
        _repeat(("等待空箱", 3), ("进料", 5), ("定位", 2), ("合盖", 4), ("下线", 7)),
        "传送带日志把连续相同的状态合为一段。最开始的一段和最后一段各持续了几条记录？",
        ("start", "count", 1),
        ("finish", "count", -1),
    )

    yield _q(
        "weaving",
        2,
        "compact",
        _repeat(
            ("plain blue", 4),
            ("basket white", 6),
            ("plain blue", 2),
            ("ribbed navy", 10),
            ("basket white", 7),
            ("plain blue", 6),
            ("twill red", 5),
            ("hem grey", 3),
        ),
        "In this run-length summary of loom settings, how many original rows make up the first run and where does the last run start in the original file?",
        ("openingSize", "count", 1),
        ("closingRow", "line", -1),
    )

    yield _q(
        "porcelain",
        3,
        "digest",
        _md(
            "巡展现场用，布展后收回。",
            "# 窑火与海风",
            "## 序厅",
            "从航线图开始参观。",
            "## 青釉器物",
            "请保留底座标签。",
            "## 贸易印记",
            "请勿遮挡背面的题记。",
        ),
        "布展册的目录起首是什么标题？给出标题文字和它在原稿中的行号。",
        ("caption", "title", 1),
        ("row", "line", 1),
    )

    yield _q(
        "beacon",
        3,
        "outline",
        _lines(
            "//! Landing-strip lighting inventory.",
            "",
            "pub struct BeaconBank { pub lamps: u8, pub volts: u16 }",
            "pub type LampCount = u8;",
            "pub fn twin(bank: &BeaconBank) -> bool { bank.lamps == 2 }",
        ),
        "What is the first declaration in the lighting outline? Give its identifier and the declaration category exactly as recorded.",
        ("id", "name", 1),
        ("category", "kind", 1),
    )

    yield _q(
        "stationers",
        3,
        "slice",
        _lines(
            "Cover stock, warm white",
            "Body stock, pale blue",
            "Foil seal, silver",
            "Endpaper, charcoal",
            "Bookmark ribbon, indigo",
            "Box board, natural",
        ),
        "Copy the top line of this stationery list, including punctuation.",
        ("entry", "text", 1),
    )

    yield _q(
        "kennel",
        3,
        "compact",
        _repeat(("清扫", 6), ("换水", 2), ("喂食", 4), ("放风", 7), ("整理床垫", 3), ("锁门", 2)),
        "值班记录按相邻相同内容合并了。第一组由几条原始记录合成？",
        ("copies", "count", 1),
    )

    yield _q(
        "shuttle",
        4,
        "digest",
        _md(
            "# Weaving workshop",
            "## Setting up",
            "### The frame",
            "### The warp",
            "## Threading the shuttle",
            "Keep a short tail free.",
            "## Selvedges",
            "### Even tension",
            "## Removing the cloth",
        ),
        "Counting the document title as heading one, what is the fifth heading in reading order?",
        ("caption", "title", 5),
    )

    yield _q(
        "garden",
        4,
        "digest",
        _md(
            "# 社区花园值班簿",
            "## 交班",
            "## 钥匙保管",
            "## 工具房",
            "### 清洁方法",
            "## 北侧苗圃",
            "### 补水",
            "### 遮阳",
            "## 种子交换柜",
            "周末补齐纸袋。",
            "## 厨余收集桶",
            "## 公告栏",
            "## 闭园",
        ),
        "把总标题也算进去，从文首往下数第九个标题，原文和对应的源文件行号是什么？",
        ("label", "title", 9),
        ("row", "line", 9),
    )

    yield _q(
        "wardrobe",
        4,
        "outline",
        _lines(
            "//! Costume store checkout.",
            "pub type Rack = u8;",
            "pub struct Label { pub rack: Rack, pub tag: u16 }",
            "pub const FITTING_ROOM: Rack = 0;",
            "pub fn at_fitting(x: &Label) -> bool { x.rack == FITTING_ROOM }",
            "pub fn new_label(rack: Rack, tag: u16) -> Label { Label { rack, tag } }",
            "pub fn rack_number(x: &Label) -> Rack { x.rack }",
            "pub fn tag_number(x: &Label) -> u16 { x.tag }",
            "pub const ALTERATIONS: Rack = 12;",
        ),
        "服装库代码的声明按出现顺序编号，从一开始。第六项的标识符怎么写？",
        ("id", "name", 6),
    )

    yield _q(
        "recital",
        4,
        "slice",
        _lines(
            "Opening remarks",
            "Wind suite",
            "Piano solo",
            "Brass interlude",
            "Intermission",
            "Folk trio",
            "Puppet dance",
            "Closing chorus",
            "Credits",
            "Reception",
        ),
        "What does the fourth line of this recital programme say? Copy it verbatim.",
        ("entry", "text", 4),
    )

    yield _q(
        "parcelmap",
        4,
        "slice",
        _lines(
            *[
                f"{area}区第{rack:02d}架 · {bin_name} · {color}色标签"
                for area in ("南", "东", "北", "西")
                for rack in range(1, 9)
                for bin_name, color in (("文件袋", "蓝"), ("纸筒", "绿"), ("防潮袋", "黄"))
            ]
        ),
        "按货架指引的原始顺序，从第一条起数，请原样抄录第十四条。",
        ("entry", "text", 14),
    )

    yield _q(
        "rainshed",
        4,
        "compact",
        _repeat(
            ("stone", 2),
            ("cedar", 4),
            ("birch", 5),
            ("cedar", 6),
            ("linen", 2),
            ("bamboo", 3),
            ("cork", 11),
            ("slate", 1),
            ("cedar", 3),
            ("felt", 5),
        ),
        "Treat each consecutive group of matching material labels as one run. For the seventh run from the start, give its starting line and number of labels.",
        ("start", "line", 7),
        ("copies", "count", 7),
    )

    yield _q(
        "tidechart",
        5,
        "digest",
        _md(
            "# A day on the tidal flats",
            "## Old pier",
            "## Sand spit",
            "### Shell ridge",
            "## The turning tide",
            "Keep the channel in sight.",
            "### Mud tracks",
            "## Salt meadow",
            "## Footbridge",
            "## Back at the harbour",
        ),
        "There is one heading exactly halfway through the complete list of headings. What does it say?",
        ("caption", "title", 0),
    )

    yield _q(
        "brewlog",
        5,
        "outline",
        _lines(
            "//! Brewing times are measured in seconds.",
            "pub type Seconds = u16;",
            "pub struct Steep { pub hot: Seconds, pub cool: Seconds }",
            "pub const SHORT: Seconds = 45;",
            "",
            "pub fn steep_time(s: &Steep) -> Seconds { s.hot + s.cool }",
            "pub fn hot_time(s: &Steep) -> Seconds { s.hot }",
            "pub fn cool_time(s: &Steep) -> Seconds { s.cool }",
            "pub const LONG: Seconds = 240;",
        ),
        "在这份奇数项的声明列表里，正中间那一项的标识符和声明类型分别是什么？",
        ("id", "name", 0),
        ("category", "kind", 0),
    )

    yield _q(
        "paintcards",
        5,
        "slice",
        _lines(
            "鸦青",
            "雾白",
            "芦灰",
            "松烟",
            "淡金",
            "赤陶",
            "藕荷",
            "月光蓝",
            "茶绿",
            "藏青",
            "梅红",
            "银灰",
            "水碧",
            "苔黄",
            "墨紫",
        ),
        "色卡名称每行一个，总数是奇数。位于正中央的那行写的是什么？",
        ("entry", "text", 0),
    )

    yield _q(
        "telescopes",
        5,
        "compact",
        _repeat(
            ("open", 3),
            ("park", 4),
            ("align", 7),
            ("track", 8),
            ("wait", 3),
            ("expose", 12),
            ("save", 2),
            ("calibrate", 8),
            ("close", 2),
            ("cap", 3),
            ("log", 5),
        ),
        "After adjacent duplicate status lines are merged, one group sits exactly in the middle. How many status lines make up that group?",
        ("copies", "count", 0),
    )

    yield _q(
        "kitecare",
        6,
        "digest",
        _md(
            "# 风筝修补指南",
            "适用于周末工坊的竹骨风筝。",
            *[
                f"## {step}\n\n{detail}"
                for step, detail in [
                    ("检查骨架", "有明显折痕就换新竹条。"),
                    ("清理残胶", "先把碎纸挑干净。"),
                    ("裁纸", "边缘多留一指宽。"),
                    ("上浆", "从中部慢慢向外推。"),
                    ("静置", "放到阴凉通风处。"),
                    ("装尾穗", "把线头藏在纸内。"),
                    ("收纳", "把风筝平放进纸盒。"),
                ]
            ],
        ),
        "我只要目录生成作业的总体读数。它一共扫描了多少行原文？",
        ("rows", "lines_scanned", None),
    )

    yield _q(
        "freight",
        6,
        "outline",
        _lines(
            "//! Rail freight wagon identifiers.",
            "pub type WagonId = u32;",
            "pub const YARD_LIMIT: usize = 240;",
            "pub enum Deck { Flat, Covered, Hopper }",
            "pub struct Wagon { pub id: WagonId, pub deck: Deck }",
            "pub fn wagon_id(w: &Wagon) -> WagonId { w.id }",
        ),
        "For my import log, report the programming language recorded by the outline tool and how many source bytes it scanned.",
        ("lang", "language", None),
        ("inputSize", "bytes_scanned", None),
    )

    yield _q(
        "quay",
        6,
        "outline",
        _lines(
            "//! Quay service timetable in minutes after midnight.",
            "pub type Minute = u16;",
            *[
                f"pub const DEPARTURE_{i:02d}: Minute = {start};"
                for i, start in enumerate(range(360, 1260, 25), 1)
            ],
            "pub fn weekday_only(t: Minute) -> bool { t < 420 }",
        ),
        "代码索引工具给出的整份回执本身占多少字节？请用它报告的输出大小。",
        ("reportSize", "output_bytes", None),
    )

    yield _q(
        "locationboard",
        6,
        "slice",
        _lines(
            "Wardrobe in Room C",
            "Sound desk on the upper landing",
            "Props beside the scenery store",
            "Lighting console in the gallery",
            "Carpenters in the loading bay",
            "House management by the ticket booth",
            "Wardens at the main doors",
        ),
        "What reason did the file reader record for stopping, and how many input bytes did it scan in total?",
        ("why", "stop_reason", None),
        ("size", "bytes_scanned", None),
    )

    yield _q(
        "fabricmill",
        6,
        "compact",
        _repeat(
            *[
                (f"织机 {n:03d} 号，{shade}色纬线，交班点检", 2 + n % 7)
                for n, shade in enumerate(("米白", "临江蓝", "青灰", "草绿", "浅棕") * 15, 1)
            ]
        ),
        "核对织机日志的压缩统计。原始输入总共扫描了多少行、多少字节？",
        ("rows", "lines_scanned", None),
        ("size", "bytes_scanned", None),
    )

    yield _q(
        "porters",
        6,
        "compact",
        _repeat(("cart 2 ready", 2), ("cart 1 moving", 4), ("cart 3 ready", 3), ("floor clear", 6)),
        "I am recording the compressor's report format. Which schema version is reported, and how many bytes does the output occupy?",
        ("revision", "schema_version", None),
        ("reportSize", "output_bytes", None),
    )

    # Each callback selects a concrete witness from source-derived records.
    # It never supplies evidence, an answer key, or an argument to the CLI.
    yield _negative(
        "orchard",
        "digest",
        _md(
            "# 果园开放日",
            "## 集合",
            "## 采摘",
            "### 领取竹篮",
            "### 挑选果实",
            "## 称重",
            "### 交还工具",
            "## 离场",
            "## 雨天预案",
        ),
        "目录里第一个三级标题的原文是什么？",
        "caption",
        "title",
        lambda a: next(x for x in a if x["level"] == 3),
    )

    yield _negative(
        "moorings",
        "digest",
        _md(
            "# Mooring checklist",
            "## Bay North",
            "### Piles",
            "## Bay Central",
            "### Bollards",
            "## Bay West",
            "### Steps",
            "## Closing notes",
            "## Tide tables",
            "## Contacts",
        ),
        "Give the last heading that starts with the word “Bay”.",
        "caption",
        "title",
        lambda a: [x for x in a if x["title"].startswith("Bay ")][-1],
    )

    yield _negative(
        "costumes",
        "digest",
        _md(
            "# Wardrobe notes",
            "## Aprons",
            "### Fasteners",
            "### Dye lots",
            "## Jackets",
            "### Trims",
            "## Capes",
            "### Repairs",
            "### Hangers",
            "## Hats",
            "## Storage",
        ),
        "Counting only level-two headings, what is the second heading called?",
        "caption",
        "title",
        lambda a: [x for x in a if x["level"] == 2][1],
    )

    yield _negative(
        "pavilion",
        "digest",
        _md(
            "# 凉亭",
            "## 前廊",
            "## 雨水槽和屋檐拐角的检查办法",
            "### 更换",
            "## 石桌",
            "## 后门",
            "## 开放时间",
            "## 留言处",
            "## 附图",
        ),
        "按标题正文的字符数比较，最长的那一个标题位于原稿第几行？",
        "row",
        "line",
        lambda a: max(a, key=lambda x: len(x["title"])),
    )

    yield _negative(
        "wirework",
        "outline",
        _lines(
            "pub type Gauge = u16;",
            "pub const THICK: Gauge = 18;",
            "pub const THIN: Gauge = 26;",
            "pub fn is_fine(n: Gauge) -> bool { n > 22 }",
            "pub struct Spool { pub g: Gauge }",
            "pub fn gauge(s: &Spool) -> Gauge { s.g }",
            "pub const PLATED: Gauge = 20;",
            "pub type Millimetres = f32;",
            "pub struct Reel { pub length: Millimetres }",
            "pub fn is_empty(r: Reel) -> bool { r.length == 0.0 }",
        ),
        "Which function appears first, ignoring constants and type declarations?",
        "id",
        "name",
        lambda a: next(x for x in a if x["kind"] == "fn"),
    )

    yield _negative(
        "intervals",
        "outline",
        _lines(
            "pub type Beat = u16;",
            "pub struct Bar { pub start: Beat }",
            "pub fn start(bar: Bar) -> Beat { bar.start }",
            "pub const INTRO: Beat = 8;",
            "pub enum Style { Legato, Pizzicato }",
            "pub struct Rest { pub duration: Beat }",
            "pub fn silent(rest: Rest) -> Beat { rest.duration }",
            "pub type Tempo = u8;",
            "pub const MODERATO: Tempo = 104;",
        ),
        "只看结构体声明，排在最后的那个结构体叫什么？",
        "id",
        "name",
        lambda a: [x for x in a if x["kind"] == "struct"][-1],
    )

    yield _negative(
        "controls",
        "outline",
        _lines(
            "pub type Control = u8;",
            "pub fn set_low() -> Control { 1 }",
            "pub const PAUSE: Control = 0;",
            "pub fn current() -> Control { PAUSE }",
            "pub fn set_high() -> Control { 3 }",
            "pub fn set_auto() -> Control { 4 }",
            "pub const MAXIMUM: Control = 8;",
            "pub fn stopped(n: Control) -> bool { n == 0 }",
            "pub const MINIMUM: Control = 1;",
            "pub fn set_mid() -> Control { 2 }",
            "pub type Label = u16;",
            "pub const BANK_ID: Label = 12;",
        ),
        "只将名称以 set_ 开头的声明列在一起，按源码顺序，第二个的标识符是什么？",
        "id",
        "name",
        lambda a: [x for x in a if x["name"].startswith("set_")][1],
    )

    yield _negative(
        "harvest",
        "outline",
        _lines(
            "pub type CrateId = u32;",
            "pub const EMPTY_CRATE: CrateId = 0;",
            "pub const LOT_PLUM: CrateId = 701;",
            "pub const LOT_PEAR: CrateId = 702;",
            "pub struct Shelf { pub crate_id: CrateId }",
            "pub fn lot(s: Shelf) -> CrateId { s.crate_id }",
            "pub const LOT_APPLE: CrateId = 710;",
            "pub type BinId = u16;",
            "pub const FRONT: BinId = 5;",
        ),
        "Which source line contains the first constant with an identifier beginning LOT_?",
        "row",
        "line",
        lambda a: next(x for x in a if x["kind"] == "const" and x["name"].startswith("LOT_")),
    )

    yield _negative(
        "loanboard",
        "slice",
        _lines(
            "07:45 交班",
            "08:15 入库 螺丝刀",
            "08:24 归还 接线板",
            "08:40 借出 铜尺",
            "08:59 入库 棉线",
            "09:16 借出 锤子",
            "10:03 归还 铜尺",
            "10:27 盘点",
            *[
                f"{11 + i // 12:02d}:{i % 12 * 5:02d} 盘点 第{i + 1:02d}号工具抽屉"
                for i in range(72)
            ],
        ),
        "请抄录借用登记里第一条带有“借出”字样的记录，保留整行。",
        "entry",
        "text",
        lambda a: next(x for x in a if "借出" in x["text"]),
    )

    yield _negative(
        "visitors",
        "slice",
        _lines(
            "West gate | 07:00 | clear",
            "South gate | 07:05 | ready",
            "North gate | 07:12 | closed",
            "East gate | 07:30 | open",
            "North gate | 07:45 | ready",
            "South gate | 08:01 | open",
            "West gate | 08:20 | open",
            "East gate | 08:24 | clear",
            "North gate | 08:35 | open",
            "West gate | 08:51 | clear",
        ),
        "Please copy the last log line for the South gate, with its separators intact.",
        "entry",
        "text",
        lambda a: [x for x in a if x["text"].startswith("South gate |")][-1],
    )

    yield _negative(
        "freelibrary",
        "slice",
        _lines(
            "atlas : shelved",
            "textiles : checked",
            "gardening : awaiting review",
            "illustration : shelved",
            "sailing : checked",
            "printmaking : shelved",
            "pottery : checked",
        ),
        "Which is the second line marked “checked” in this catalogue? Give the full line.",
        "entry",
        "text",
        lambda a: [x for x in a if x["text"].endswith(": checked")][1],
    )

    yield _negative(
        "shuttles",
        "slice",
        _lines(
            "09:45 西门",
            "09:25 水塔",
            "08:30 车棚",
            "11:00 槐树下",
            "10:10 操场",
            "12:20 北桥",
            "09:00 石碑",
            "11:30 码头",
            "10:40 礼堂",
        ),
        "班车时刻表并未排序。请把同一天里最早发车的那条记录整行抄出。",
        "entry",
        "text",
        lambda a: min(a, key=lambda x: x["text"][:5]),
    )

    yield _negative(
        "crates",
        "compact",
        _repeat(
            ("装箱", 6),
            ("捆扎", 4),
            ("贴签", 3),
            ("退回", 1),
            ("换箱", 2),
            ("复核", 5),
            ("补印", 1),
            ("出库", 8),
        ),
        "合并相邻相同的记录后，找出第一个仅含一条记录的片段。它从原文件第几行开始？",
        "start",
        "line",
        lambda a: next(x for x in a if x["count"] == 1),
    )

    yield _negative(
        "paddle",
        "compact",
        _repeat(
            ("dock", 2),
            ("paddle", 7),
            ("drift", 3),
            ("turn", 1),
            ("paddle", 6),
            ("drift", 2),
            ("brake", 3),
            ("dock", 4),
            ("unload", 1),
            ("tie up", 2),
        ),
        "Where does the last consecutive group of at least five matching records begin? Give its source line.",
        "start",
        "line",
        lambda a: [x for x in a if x["count"] >= 5][-1],
    )

    yield _negative(
        "marbling",
        "compact",
        _repeat(
            ("浸纸", 2),
            ("滴色", 5),
            ("梳纹", 14),
            ("覆纸", 7),
            ("揭纸", 1),
            ("冲洗", 8),
            ("吸水", 3),
            ("晾干", 11),
            *[(f"第{i:02d}张色卡复核", 2 + i % 5) for i in range(1, 69)],
        ),
        "按连续相同记录合成的片段比较，重复次数最多的片段起始于原文件第几行？",
        "start",
        "line",
        lambda a: max(a, key=lambda x: x["count"]),
    )

    yield _negative(
        "rehearsal",
        "compact",
        _repeat(
            ("tune", 2),
            ("verse", 3),
            ("bridge", 6),
            ("chorus", 2),
            ("pause", 1),
            ("verse", 3),
            ("chorus", 3),
            ("rest", 4),
            ("bow", 2),
        ),
        "Consider only runs that combine exactly three identical lines. What is the starting line of the second such run?",
        "start",
        "line",
        lambda a: [x for x in a if x["count"] == 3][1],
    )


def _command(op, source):
    argv = [op, "input"]
    if op == "outline":
        argv += ["--language", "rust"]
    elif op == "slice":
        argv += ["--lines", "1:" + str(len(source.splitlines()) + 1)]
    return argv


def _reference(op, source):
    """Independent source oracle for the deliberately restricted example syntax."""
    rows = []
    if op == "compact":
        n = 1
        for text, seq in groupby(source.splitlines(keepends=True)):
            count = sum(1 for _ in seq)
            rows.append(dict(line=n, text=text, count=count))
            n += count
        return rows
    for n, line in enumerate(source.splitlines(), 1):
        if op == "slice":
            rows.append(dict(line=n, text=line))
        elif op == "digest":
            m = re.fullmatch(r"(#{1,6}) (.+)", line)
            if m:
                rows.append(dict(line=n, level=len(m[1]), title=m[2]))
        elif op == "outline":
            m = re.match(r"pub (struct|enum|fn|type|const) ([A-Za-z_]\w*)", line)
            if m:
                rows.append(dict(line=n, kind=m[1], name=m[2]))
    return rows


def _check_receipt(op, source, raw):
    doc = json.loads(raw)
    _require(
        doc["schema_version"] == 2
        and doc["complete"] is True
        and doc.get("partial", False) is False
        and doc["stop_reason"] == "eof"
        and doc.get("error") is None
        and doc.get("error_line") is None,
        "incomplete receipt",
    )
    _require(
        doc["bytes_scanned"] == len(source.encode()) and doc["output_bytes"] == len(raw),
        "byte accounting",
    )
    if op == "outline":
        _require(doc["language"] == "rust" and not doc["diagnostics"], "outline diagnostic")
    else:
        _require(doc["lines_scanned"] == len(source.splitlines()), "line accounting")
    if op == "digest":
        _require(doc["format"] == "markdown", "unexpected document format")
    oracle = _reference(op, source)
    _require(
        oracle
        and json.dumps(oracle, sort_keys=True) == json.dumps(doc[TABLES[op]], sort_keys=True),
        "row mismatch",
    )
    return doc


def _bind(case, raw):
    name, block, op, source, goal, specs, witness = case
    doc = _check_receipt(op, source, raw)
    array = TABLES[op]
    rows = doc[array]
    n = len(rows)
    proof, answer = [], {}
    if block == 0:
        chosen = witness(rows)
        index = rows.index(chosen)
        _require(1 < index < n - 1 and 2 * index != n - 1, "weak rejection witness")
    else:
        _require(1 <= len(specs) <= 2 and n >= 3, "task shape")
        slots = {position for _, _, position in specs}
        if block == 4:
            _require(len(slots) == 1 and 2 < next(iter(slots)) < n, "ordinal bounds")
        else:
            _require(
                slots == {1: {-1}, 2: {1, -1}, 3: {1}, 5: {0}, 6: {None}}[block],
                "question class mismatch",
            )
        if block == 5:
            _require(n % 2 == 1, "non-unique midpoint")
        for alias, field, pos in specs:
            if pos is None:
                ptr, v = "/" + field, doc[field]
            else:
                index = n - 1 if pos == -1 else n // 2 if pos == 0 else pos - 1
                ptr, v = f"/{array}/{index}/{field}", rows[index][field]
            _require(type(v) is (str if field in TEXT else int) and v != "", "bad scalar")
            proof.append(ptr)
            answer[alias] = v
        _require(len(set(proof)) == len(answer) == len(specs), "duplicate answer bindings")
    return dict(
        kind=name,
        block=block,
        goal=goal,
        proof=proof,
        expected=answer,
        raw=raw.decode("utf-8"),
        sha256=_sha(raw),
        requires_last=block in (1, 2),
    )


def _all_cases():
    cases = list(_cases())
    _require(len(cases) == 48 and sum(c[1] == 0 for c in cases) == 16, "inventory")
    for column in (0, 3, 4):
        _require(len({c[column] for c in cases}) == len(cases), "duplicate case material")
    _require(all(re.fullmatch(r"[a-z][a-z0-9-]*", c[0]) for c in cases), "unsafe label")
    _require({c[1] for c in cases} == set(range(7)), "missing task class")
    return cases


def freeze(old, folder):
    """Capture complete public v2 command receipts into a new directory."""
    exe = Path(old).resolve(strict=True)
    folder = Path(folder).resolve()
    cases = _all_cases()
    folder.mkdir()
    manifest = {}
    with TemporaryDirectory(dir=folder) as tmp:
        for case in cases:
            name, _, op, source, *_ = case
            data = source.encode("utf-8")
            (Path(tmp) / "input").write_bytes(data)
            raw = subprocess.check_output([str(exe), *_command(op, source)], cwd=tmp, timeout=10)
            _bind(case, raw)
            (folder / (name + ".json")).write_bytes(raw)
            manifest[name] = {"input": _sha(data), "output": _sha(raw)}
    _require(len({v["output"] for v in manifest.values()}) == len(cases), "receipt collision")
    (folder / "hashes").write_text(_json(manifest) + "\n", encoding="utf-8")
    _load(folder)


def _load(folder):
    folder = Path(folder)
    manifest = json.loads((folder / "hashes").read_bytes())
    cases = _all_cases()
    _require(set(manifest) == {c[0] for c in cases}, "manifest keys")
    batch = []
    for case in cases:
        name, _, _, source, *_ = case
        data = (folder / (name + ".json")).read_bytes()
        _require(
            manifest[name] == {"input": _sha(source.encode()), "output": _sha(data)},
            "source or receipt checksum",
        )
        batch.append(_bind(case, data))
    _require(len({t["sha256"] for t in batch}) == len(batch), "receipt reuse")
    _require(
        len({_json(list(t["expected"].values())) for t in batch if t["block"]}) == 32,
        "ambiguous answer signature",
    )
    return batch


def tasks(folder):
    """Yield answerable items without sharing grader bindings with the tool."""
    yield from (item for item in _load(folder) if item["block"])


def extra(folder):
    """Yield rejection-only cases. These have no graded answer."""
    yield from (item for item in _load(folder) if not item["block"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("folder", type=Path, help="new output directory")
    opts = parser.parse_args()
    freeze(opts.binary, opts.folder)
    print("Frozen receipts verified.")
