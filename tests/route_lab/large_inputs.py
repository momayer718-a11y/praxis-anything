"""Twenty-four synthetic, independently generated JSON documents.

Python 3.11+, standard library only. Import tasks() to obtain the input bank.
Use --binary PATH to check the original native hint and a direct projection.
No model, client configuration, source checkout or external data is needed.

Numbers in source bindings are one-based positions in the original sequence.
All conditions used to identify a unique row are checked before yielding it.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory


def check(ok, message):
    if not ok:
        raise ValueError(message)


def encode(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def unique(rows, test):
    matches = [i for i, row in enumerate(rows, 1) if test(row)]
    check(len(matches) == 1, "A condition must identify exactly one record")
    return matches[0]


def pointer(parts):
    def escape(part):
        return str(part - 1 if type(part) is int else part).replace("~", "~0").replace("/", "~1")
    return "/" + "/".join(escape(p) for p in parts)


def read_pointer(doc, ptr):
    for token in ptr.split("/")[1:]:
        key = token.replace("~1", "/").replace("~0", "~")
        doc = doc[int(key)] if type(doc) is list else doc[key]
    return doc


def request(block, name, data, text, **bindings):
    raw = encode(data)
    document = json.loads(raw)
    expected, proof = {}, []
    for key, parts in bindings.items():
        obj = data
        for component in parts:
            if type(component) is int:
                check(type(obj) is list and 1 <= component <= len(obj), name)
                obj = obj[component - 1]
            else:
                check(type(obj) is dict and component in obj, name)
                if block == 8:
                    check(component in text, name)
                obj = obj[component]
        check(type(obj) in (int, str, bool), name)
        if isinstance(obj, str):
            check(0 < len(obj.encode()) <= 72 and obj.casefold() not in text.casefold(), name)
        ptr = pointer(parts)
        check(encode(read_pointer(document, ptr)) == encode(obj), name)
        expected[key] = obj
        proof.append(ptr)
    check(len(set(proof)) == len(expected) in (1, 2), name)
    zh = bool(re.search(r"[\u4e00-\u9fff]", text))
    typ = ({int: "整数", str: "字符串", bool: "布尔"} if zh
           else {int: "integer", str: "string", bool: "boolean"})
    fmt = ",".join(f'"{key}":{typ[type(val)]}' for key, val in expected.items())
    goal = text.replace("|", chr(96)) + (" 只返回 JSON " if zh else " Return only JSON ")
    return dict(kind="large-" + name, block=block, ext="json", raw=raw,
                sha256=sha256(raw.encode()).hexdigest(), goal=goal + "{" + fmt + "}",
                proof=proof, expected=expected)


def literal_requests():
    doc = {
        "profiles": {
            "press": {"paper": {"bleed_mm": 4, "width_mm": 216}, "copies": 700},
            "proof": {"paper": {"bleed_mm": 2, "width_mm": 214}, "copies": 6},
            "web": {"paper": {"bleed_mm": 0, "width_mm": 210}, "copies": 1},
        },
        "sheets": [{"sheet_no": i, "paper_stock": "silk" if i % 8 else "matte",
                    "front_page": 2*i-1, "back_page": 2*i} for i in range(1, 83)],
    }
    yield request(8, "trim", doc,
                  "印前校样要留多少毫米出血？从 |profiles| 的 |proof| 配置里，读取 |paper| 下的 |bleed_mm|。",
                  margin=("profiles", "proof", "paper", "bleed_mm"))

    doc = {
        "channels": {
            "primary": {"retry": {"max_attempts": 3, "delay_ms": 180}},
            "standby": {"retry": {"max_attempts": 6, "delay_ms": 425}},
        },
        "subscriptions": [{"topic": f"sync.region.{i:03d}", "channel": "standby" if i % 5 == 0
                           else "primary", "acknowledge": i % 7 != 0} for i in range(1, 169)],
    }
    yield request(8, "subscriber", doc,
                  "Inside |channels|, open |standby| and look under |retry|. "
                  "What are its |max_attempts| and |delay_ms| settings?",
                  attempts=("channels", "standby", "retry", "max_attempts"),
                  delay=("channels", "standby", "retry", "delay_ms"))

    doc = {
        "capture": {"network": {"audio": {"sample_hz": 48000, "depth": 24}},
                    "local": {"audio": {"sample_hz": 96000, "depth": 32}}},
        "playback": {"local": {"audio": {"sample_hz": 44100, "depth": 16}}},
        "takes": [{"track": f"ambience_{i:04d}", "input": "local" if i % 2 else "network",
                   "length_ms": (i*2891) % 85900 + 1000} for i in range(1, 208)],
    }
    yield request(8, "recorder", doc,
                  "For |capture|, what is the |sample_hz| of the |audio| section on the |local| input?",
                  rate=("capture", "local", "audio", "sample_hz"))

    doc = {
        "zones": {"east": {"dispatch": {"desk": "E-17", "open": True}},
                  "west": {"dispatch": {"desk": "W-52", "open": False}}},
        "reserve": {"west": {"dispatch": {"desk": "B-21", "open": True}}},
        "dockets": [{"slip": f"单据-{i:04d}", "zone": "west" if i % 3 else "east",
                     "cartons": 1 + i * 11 % 46} for i in range(1, 123)],
    }
    yield request(8, "depots", doc,
                  "查看 |zones| 下面 |west| 的 |dispatch| 记录，把 |desk| 的编号和 |open| 的布尔状态告诉我。",
                  counter=("zones", "west", "dispatch", "desk"),
                  staffed=("zones", "west", "dispatch", "open"))

    doc = {
        "books": {"domestic": {"rounding": {"mode": "nearest", "digits": 2}},
                  "foreign": {"rounding": {"mode": "toward_zero", "digits": 4}}},
        "rollups": {f"ledger_{i:03d}": {"currency": ("MXN", "JPY", "GBP")[i % 3],
                    "posted": 31 * i % 209, "draft": i % 6} for i in range(1, 107)},
    }
    yield request(8, "rounding", doc,
                  "For the foreign section of books, copy the mode string under rounding verbatim.",
                  rounding_rule=("books", "foreign", "rounding", "mode"))

    doc = {
        "meter": {"weekday": {"peak": {"unit_cents": 83}, "base": {"unit_cents": 37}},
                  "holiday": {"peak": {"unit_cents": 62}, "base": {"unit_cents": 28}}},
        "hourly": [{"offset": i, "watt_hours": 150 + (i * 793) % 741,
                    "estimated": i % 31 == 0} for i in range(24 * 30)],
    }
    yield request(8, "tariff", doc,
                  "我要核对 |meter| 里的 |holiday| 费率。分别给出 |peak| 和 |base| 两栏的 |unit_cents|。",
                  high=("meter", "holiday", "peak", "unit_cents"),
                  low=("meter", "holiday", "base", "unit_cents"))

    doc = {
        "output": {"short": {"subtitles": {"embedded": True, "language": "en"}},
                   "full": {"subtitles": {"embedded": False, "language": "zh"}}},
        "input": {"full": {"subtitles": {"embedded": True, "language": "zh"}}},
        "segments": {f"seg_{i:04d}": {"start_ms": 1200*i, "duration_ms": 860+i % 271,
                     "speaker": f"voice_{i % 9}"} for i in range(1, 345)},
    }
    yield request(8, "captions", doc,
                  "请查看 output 对象的 full 版本，其中 subtitles 的 embedded 开关现在是开还是关？",
                  bundled=("output", "full", "subtitles", "embedded"))

    doc = {
        "source": {"canvas": {"width": 3400, "height": 2400}},
        "delivery": {"canvas": {"width": 1680, "height": 1050},
                     "thumbnail": {"width": 480, "height": 300}},
        "layers": [{"id": i + 1, "tag": f"detail-{i:03d}", "width": 61 + i % 55,
                    "height": 70 + i % 39, "visible": i % 71 != 0} for i in range(460)],
    }
    yield request(8, "canvas", doc,
                  "I need the actual |delivery| canvas dimensions. "
                  "Read |width| and |height| from its |canvas| object.",
                  x=("delivery", "canvas", "width"), y=("delivery", "canvas", "height"))



def positional_requests():
    doc = {
        "programme": [{"title": f"Session {i:02d}", "room": f"{'ABCD'[i%4]}{11+i*7%23}",
                       "minutes": (20, 35, 45, 55, 75)[i % 5], "remote": i % 9 == 5}
                      for i in range(1, 96)],
        "tracks": [{"name": k} for k in ("Systems", "Design", "Tools")],
    }
    yield request(9, "programme", doc,
                  "Check the fourteenth session in |programme|, counting from one. "
                  "Which room is assigned, and how many minutes are booked?",
                  space=("programme", 14, "room"), duration=("programme", 14, "minutes"))

    doc = {
        "车站索引": {f"站点-{i:02d}": {"站台数": 11 + i % 6, "开放": i % 17 != 0}
                     for i in range(1, 36)},
        "发车表": [{"车次": f"G{931+i*5}", "时刻": f"{6+i//12:02d}:{i*5%60:02d}",
                    "站台": f"{1+(i*7+4)%11}号站台", "终点": f"站点-{1+i%29:02d}"}
                   for i in range(119)],
    }
    yield request(9, "departure", doc,
                  "请按发车表里现有的顺序读出第七十三趟车的站台名称，保留原来的写法。",
                  platform=("发车表", 73, "站台"))

    doc = {
        "volumes": [{"mount": f"/srv/volume-{i:03d}", "filesystem": ("xfs", "ext4", "btrfs")[i%3],
                     "quota_gib": 32 * (1+i % 9), "read_only": i % 15 == 0}
                    for i in range(32, 237)],
    }
    yield request(9, "volumes", doc,
                  "What filesystem type is recorded for the very first entry of |volumes|?",
                  fs=("volumes", 1, "filesystem"))

    doc = {
        "submissions": [{"title": f"数字图书馆案例 {i}", "pages": 4 + i*7 % 19,
                         "review": ("初审", "复查", "终审")[i%3], "ref": f"稿-{i+421:04d}"}
                        for i in range(167)],
    }
    yield request(9, "proceedings", doc,
                  "按稿件列表 |submissions| 的排列次序，第三十一篇稿件的编号和总页数各是什么？",
                  manuscript=("submissions", 31, "ref"), length=("submissions", 31, "pages"))

    doc = {
        "act_list": [{"part": f"Act {a}", "cues": [
            {"operation": ("fade", "blackout", "sweep", "hold")[c % 4],
             "delay_ms": 20 + (119*a + 71*c) % 871, "channel": (a+c) % 13}
            for c in range(1, 36)]} for a in range(1, 8)],
    }
    yield request(9, "stage", doc,
                  "Open the third act in |act_list|, then the sixth cue in that act's cue list. "
                  "What delay in milliseconds is recorded there?",
                  delay=("act_list", 3, "cues", 6, "delay_ms"))

    doc = {
        "palettes": [{"collection": f"系列-{a:02d}", "samples": [
            {"code": f"C{a:02d}-{(7*j+a*11)%137:03d}", "rgb": f"#{(a*33473+j*71237)%16777216:06x}",
             "ink_pct": 18 + (a*27 + j*13) % 79} for j in range(1, 25)]}
                     for a in range(1, 18)],
    }
    yield request(9, "swatch", doc,
                  "在 |palettes| 里选第二张色板，再从它的色样列表中选第七个。"
                  "请原样抄录该色样的编号和 RGB 色值。",
                  sample_id=("palettes", 2, "samples", 7, "code"),
                  color=("palettes", 2, "samples", 7, "rgb"))

    doc = {
        "设备对照表": {f"仪器-{i:03d}": {"站号": 11+i % 5, "校准": i % 3 != 0}
                       for i in range(116)},
        "读数": [{"序列号": f"T{6020 + 3*i}", "仪器": f"仪器-{i*17%116:03d}",
                  "湿度百分比": 22 + (i*29+7) % 57, "温度摄氏度": 14 + i*5 % 23}
                 for i in range(611)],
    }
    yield request(9, "hygrometer", doc,
                  "从读数列表的开头算起，排在第 103 位的那条观测记录，湿度百分比是多少？只写整数值。",
                  humidity=("读数", 103, "湿度百分比"))

    doc = {
        "route": {"name": "Pine loop", "units": "m"},
        "waypoints": [{"point_id": f"P-{i*37%509:03d}", "elevation_m": 310 + (i*131+31) % 729,
                       "surface": ("rock", "sand", "boardwalk")[i%3]} for i in range(1, 391)],
    }
    yield request(9, "ascent", doc,
                  "Use the order of |waypoints| in the file. Report the elevations in metres of "
                  "the ninth and forty-eighth points, respectively.",
                  earlier=("waypoints", 9, "elevation_m"),
                  later=("waypoints", 48, "elevation_m"))



def contextual_requests():
    doc = {
        "投影屏": {"排练稿": {"标题": "潮汐与海岸"}, "正式稿": {"标题": "海岸线的四季"}},
        "入口导览屏": {"排练稿": {"标题": "沿海观察站"}, "正式稿": {"标题": "从潮间带出发"}},
        "解说词索引": {f"展品-{i:03d}": {"段落": i % 8 + 1, "音频": f"岸线-{i:03d}.ogg"}
                       for i in range(1, 96)},
    }
    yield request(10, "exhibition", doc,
                  "开展前核对一下，入口处的导览屏正式展示的标题文字是什么？",
                  heading=("入口导览屏", "正式稿", "标题"))

    bids = [{"estimate_usd": 1800 + 61*i, "invoice_usd": 1680 + 63*i,
             "vendor_code": f"V{120+i:03d}"} for i in range(12)]
    bids[7]["invoice_usd"] += 394
    doc = {
        "contracts": bids,
        "work_orders": {f"work-{n:04d}": {"vendor_code": bids[n % 12]["vendor_code"],
                         "hours": n*11 % 27+1, "materials": n*59 % 304}
                        for n in range(1, 161)},
    }
    over = unique(bids, lambda b: b["invoice_usd"] > b["estimate_usd"])
    yield request(10, "overrun", doc,
                  "Exactly one contract was invoiced above its estimate. "
                  "What were that contract's estimate and invoice amount, in whole US dollars?",
                  forecast=("contracts", over, "estimate_usd"),
                  actual=("contracts", over, "invoice_usd"))

    doc = {
        "http": {"cache": {"~ttl": 50, "ttl": 60}},
        "http/cache": {"~ttl": 275, "ttl": 300},
        "requests": [{"resource": f"/public/tiles/{i:04d}", "cache_hit": i % 9 != 0,
                      "latency_ms": 4 + 19*i % 93} for i in range(1, 276)],
    }
    yield request(10, "cache-override", doc,
                  "The top-level key |http/cache| includes a literal slash. "
                  "What integer is stored under its child key |~ttl|, including the tilde in the key?",
                  seconds=("http/cache", "~ttl"))

    doc = {
        "装配车间": {"白班": {"合格件数": 614, "返工件数": 7},
                     "夜班": {"合格件数": 503, "返工件数": 11}},
        "涂装车间": {"白班": {"合格件数": 429, "返工件数": 14},
                     "夜班": {"合格件数": 477, "返工件数": 9}},
        "工单清单": [{"工单": f"J{n:04d}", "工序": ("装配", "涂装")[n%2], "时长分钟": 3+n*5%43,
                     "材料编码": f"MT-{(7*n)%139:03d}"} for n in range(1, 184)],
    }
    yield request(10, "workshops", doc,
                  "交接时要并列展示两项数据。|装配车间| 白班通过检验的件数是多少？"
                  "|涂装车间| 夜班需要返工的件数又是多少？",
                  accepted=("装配车间", "白班", "合格件数"),
                  redo=("涂装车间", "夜班", "返工件数"))

    doc = {
        "observed": {"upstream": {"peak_cm": 284}, "downstream": {"peak_cm": 347}},
        "forecast": {"upstream": {"peak_cm": 295}, "downstream": {"peak_cm": 335}},
        "station_catalog": {f"post_{n:02d}": {"basin": f"zone-{n%9}", "calibrated": n%11 != 0}
                            for n in range(43)},
        "hourly": [{"hour": h, "upstream_cm": 284 - (h*19 % 99),
                    "downstream_cm": 347 - ((h+11)*31 % 147)} for h in range(216)],
    }
    yield request(10, "river", doc,
                  "The report compares predictions and measurements. "
                  "What peak water level did the downstream station actually record, in centimetres?",
                  measured=("observed", "downstream", "peak_cm"))

    departures = [{"班次编号": f"AC-{231+7*i}", "延误分钟": (i*13 + 8) % 39}
                  for i in range(15)]
    departures[10]["延误分钟"] = 54
    doc = {
        "班次汇总": departures,
        "调度记录": {f"调度-{i:04d}": {"班次编号": departures[i%15]["班次编号"],
                     "调度台": f"调度组-{i%13}", "已确认": i % 5 != 1} for i in range(394)},
    }
    delayed = unique(departures, lambda d: d["延误分钟"] > 45)
    yield request(10, "dispatch", doc,
                  "今天的班次汇总中，只有一趟车延误超过 45 分钟。请给出它的班次编号和实际延误分钟数。",
                  service=("班次汇总", delayed, "班次编号"), minutes=("班次汇总", delayed, "延误分钟"))

    doc = {
        "入库": {"复核": {"温度 (℃)": 12}},
        "入库/复核": {"温度 (℃)": 16, "温度上限 (℃)": 18},
        "温度计": [{"设备号": f"探头-{n:04d}", "最近温度": n*7 % 15 + 2,
                   "位置": f"{n%7+1}号库", "有线": n%5 == 1} for n in range(1, 583)],
    }
    yield request(10, "thermometer", doc,
                  "顶层有一个完整键名为 |入库/复核| 的栏目，斜线属于名称。请读出它下面 |温度 (℃)| 的数值。",
                  degrees=("入库/复核", "温度 (℃)"))

    doc = {
        "releases": {"north.1": {"approval": {"owner": "ops-lake", "status": "signed"}},
                     "south.1": {"approval": {"owner": "ops-fjord", "status": "pending"}},
                     "north": {"1": {"approval": {"owner": "ops-meadow", "status": "pending"}}}},
        "receipts": {f"R{i:05d}": {"variant": "north.1" if i%2 == 0 else "south.1",
                     "revision": i % 13 + 1, "digest_verified": i % 37 != 0}
                     for i in range(1, 935)},
    }
    yield request(10, "approval", doc,
                  "Under releases, the variant names |north.1| and |south.1| contain literal dots. "
                  "Give the approval owner for the northern variant and the approval status for the southern one.",
                  team=("releases", "north.1", "approval", "owner"),
                  state=("releases", "south.1", "approval", "status"))


def tasks():
    """Validate all invariants before yielding the first task."""
    batch = [*literal_requests(), *positional_requests(), *contextual_requests()]
    for attribute in ("kind", "sha256", "goal"):
        check(len({t[attribute] for t in batch}) == len(batch) == 24, attribute)
    tally = Counter()
    for item in batch:
        size = len(item["raw"].encode())
        check(4097 <= size <= 96 * 1024, (item["kind"], "size", size))
        check(size not in item["expected"].values(), "answer equals file size")
        zh = bool(re.search(r"[\u4e00-\u9fff]", item["goal"]))
        tally[item["block"], zh, len(item["expected"])] += 1
    check(tally == {(b, z, k): 2 for b in (8, 9, 10) for z in (True, False) for k in (1, 2)},
          "unbalanced strata")
    yield from batch



def verify(binary):
    """Use the native hint grants from the published auto-prefetch contract."""
    binary = Path(binary).resolve(strict=True)
    totals = Counter()
    with TemporaryDirectory(prefix="large-inputs-") as tmp:
        path = Path(tmp).resolve() / "input.json"

        def native(option, *flags):
            p = subprocess.run([str(binary), "route", str(path), option, *flags],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
            return p.returncode, json.loads(p.stdout)

        for item in tasks():
            name = item["kind"]
            path.write_bytes(item["raw"].encode())
            code, hint = native("--hint=" + item["goal"], "--allow-inline", "--allow-names",
                                "--allow-small-json", "--allow-sample")
            check(code == 3 and hint == {"complete": False, "reason": "needs_query"},
                  (name, "initial lookup did not defer"))
            q = {"op": "json", "fields": item["proof"]}
            code, ev = native("--query=" + encode(q))
            check(code == 0 and ev.get("complete") is True and ev.get("route") == "project",
                  (name, "incomplete projection"))
            check(set(ev["fields"]) == set(item["proof"]), (name, "field set"))
            observed = {key: ev["fields"][ptr]
                        for key, ptr in zip(item["expected"], item["proof"], strict=True)}
            check(encode(observed) == encode(item["expected"]), (name, "wrong value or JSON type"))
            check(sha256(path.read_bytes()).hexdigest() == item["sha256"], (name, "changed source"))
            totals[item["block"]] += 1
    return dict(blocks=dict(totals), verified=sum(totals.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    print(encode(verify(parser.parse_args().binary)))
