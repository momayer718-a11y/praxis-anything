"""Black-box route tests. Run with the path to a built praxis-next; no model."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path


def trial(
    source,
    q,
    rc,
    *,
    extension="json",
    inline=False,
    cap=4096,
    names=False,
    small=False,
    overview=False,
    sample=False,
):
    path = root / ("data." + extension)
    path.write_bytes(source if isinstance(source, bytes) else source.encode())
    cmd = [str(BINARY), "route", str(path), "--max-output-bytes", str(cap)]
    cmd += ["--query", json.dumps(q)] if isinstance(q, dict) else ["--hint", q]
    if overview:
        cmd.append("--allow-overview")
    if sample:
        cmd.append("--allow-sample")
    if small:
        cmd.append("--allow-small-json")
    if names:
        cmd.append("--allow-names")
    if inline:
        cmd.append("--allow-inline")
    proc = subprocess.run(cmd, check=False, capture_output=True, timeout=15)
    assert proc.returncode == rc, (cmd, proc.returncode, proc.stderr[:120], proc.stdout[:160])
    if rc == 2:
        assert not proc.stdout
        return {}
    assert len(proc.stdout) <= cap
    result = json.loads(proc.stdout)
    if rc == 0:
        assert result["complete"] is True
    elif rc == 1:
        assert result["terminal"] is True and "error" in result and "complete" not in result
    elif rc == 3:
        assert result["complete"] is False and "reason" in result
    if rc != 0:
        assert not ({"text", "count", "fields", "match"} & result.keys())
    return result


def main():
    global BINARY, root
    BINARY = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="route-lab-") as tmp:
        root = Path(tmp)
        doc = '{"items":[{"v":1},{"v":"1"},{"other":2}],"a/b":{"~":null}}'
        assert (
            trial(
                doc,
                {
                    "op": "json",
                    "fields": ["/a~1b/~0"],
                    "count": {"array": "/items", "pointer": "/v", "equals": 1},
                },
                0,
            )["count"]
            == 1
        )
        assert trial(
            doc,
            "统计 "
            + chr(96)
            + '/items/*/v == "1"'
            + chr(96)
            + "，并取 "
            + chr(96)
            + "/a~1b/~0"
            + chr(96),
            0,
        ) == {"complete": True, "route": "fused", "count": 1, "fields": {"/a~1b/~0": None}}

        def mark(s):
            return chr(96) + s + chr(96)

        assert trial(doc, "取 " + mark("/items/1/v"), 0)["fields"] == {"/items/1/v": "1"}
        assert trial("100% 中文", "读文件", 0, extension="txt", inline=True)["text"] == "100% 中文"
        assert trial("foo", "读文件", 3, extension="txt")["reason"] == "needs_query"
        assert trial("x" * 513, "读文件", 3, extension="md", inline=True)["reason"] == "needs_query"
        for hint in (
            "只看当前值",
            "统计 " + mark("/items"),
            "负例：不是 " + mark("/items/0"),
            mark("/a~2b"),
            mark("/x") + mark("/x"),
            mark("/x")[:-1],
            "统计 " + mark("/x == 1") + " " + mark("/v == 2"),
        ):
            assert trial(doc, hint, 3)["reason"] == "needs_query"

        data = '{"rate":12,"enabled":false,"info":{"size":25,"version":"v1"},"q":null,"a":[]}'

        def named(task, status=0, raw=data):
            return trial(raw, task, status, names=True)

        assert trial(data, "读取 rate", 3)["reason"] == "needs_query"
        for task in (
            '读取 rate 和 enabled。返回 {"n":整数,"active":布尔}',
            "Get rate and enabled.",
            "rate、enabled 分别是什么？",
        ):
            assert named(task)["fields"] == {"/rate": 12, "/enabled": False}
        assert named("查看 info 对象中的 size 和 version")["fields"] == {
            "/info/size": 25,
            "/info/version": "v1",
        }
        assert named("请提取 q")["fields"] == {"/q": None}
        for task in (
            "请统计 rate",
            "读取 rate 并排除空值",
            "请不要读取 rate",
            "读取 info",
            "读取 a",
            "获取 rate 和 missing",
            "提取 info.size",
            "读取 rate, rate",
            "读取 RATE",
            '求最大值，返回 {"rate":整数}',
            '读取 rate，返回 {"enabled":布尔} 然后读取 info',
            "读取 ../../rate",
            "读取 /rate",
            "rate",
            "Get rate if enabled",
            "读取 rate 或 enabled",
            "读取 a,b,c,d,e,f,g",
            "读取 enabled 不是 false 的行",
            "读取 info 对象里的 missing",
            '返回 {"rate":整数}',
            "Read rate, not enabled",
            "Read rate\nand enabled",
        ):
            assert named(task, 3)["reason"] == "needs_query", task
        assert named("读取 rate", 3, '{"rate":1')["reason"] == "needs_query"
        assert named("读取 rate", 3, '{"rate":"' + "a" * 6000 + '"}')["reason"] == "needs_query"
        assert trial(data, "读取 rate", 3, extension="txt", names=True)["reason"] == "needs_query"
        assert trial(data, "读取 " + mark("/info/size"), 0, names=True)["fields"] == {
            "/info/size": 25
        }
        for raw in (data, "[1,2,3]"):
            assert trial(raw, "原始数据是什么", 0, small=True)["text"] == raw
        assert trial(data, "读取 rate", 0, names=True, small=True)["fields"] == {"/rate": 12}
        assert trial(data, "读取 absent", 3, names=True, small=True)["reason"] == "needs_query"
        for raw in (
            "{",
            '"value"',
            "null",
            '{"long":"' + "*" * 500 + '"}',
            '{"x":"' + ("~" * 700) + '"}',
            b"\xff",
        ):
            assert trial(raw, "简述", 3, small=True)["reason"] == "needs_query"
        assert trial(data, "列出 " + mark("/missing"), 1, small=True)["error"] == "missing_field"
        assert (
            trial(data, "除了 " + mark("/missing") + " 还要 " + mark("注意"), 3, small=True)[
                "reason"
            ]
            == "needs_query"
        )
        assert trial(data, "简述", 3, inline=True)["reason"] == "needs_query"
        assert trial(data, "简述", 3, small=True, extension="txt")["reason"] == "needs_query"
        opaque = {
            "nested": {"password": "do-not-display", "note": "z" * 500},
            "list": [1, 2, 3],
            "a/b": 42,
            "c~d": False,
            "none": None,
        }
        large = json.dumps(opaque)
        hint = "进程的结果如何"
        got = trial(large, hint, 0, overview=True)
        assert got == {
            "route": "overview",
            "scope": "top_level_scalars",
            "complete": True,
            "fields": {"/a~1b": 42, "/c~0d": False, "/none": None},
            "containers": ["/list", "/nested"],
        }
        assert "do-not-display" not in json.dumps(got)
        assert trial(large, hint, 3, small=True)["reason"] == "needs_query"
        assert trial(large, "读取 unknown", 3, names=True, overview=True)["reason"] == "needs_query"
        assert trial(large, "读取 none", 0, names=True, overview=True)["route"] == "project"
        assert trial(large, "读取 " + mark("/none"), 0, overview=True)["route"] == "project"
        assert (
            trial(large, "读取 " + mark("/missing"), 1, overview=True)["error"] == "missing_field"
        )
        assert trial(large, hint, 3, extension="txt", overview=True)["reason"] == "needs_query"
        assert trial("{}", hint, 3, overview=True)["reason"] == "needs_query"
        assert trial('{"x":42}'.ljust(512), hint, 3, overview=True)["reason"] == "needs_query"
        assert trial('{"x":42}'.ljust(513), hint, 0, overview=True)["fields"] == {"/x": 42}
        for raw in (
            large + "trailing",
            json.dumps([opaque]),
            json.dumps({"empty": opaque}),
            json.dumps({"x" * 129: 7, "nested": opaque}),
            json.dumps({"x": "y" * 129, "nested": opaque}),
            json.dumps({"a\nx": 3, "nested": opaque}),
            json.dumps({**{str(i): i for i in range(16)}, "rest": opaque}),
            json.dumps({**{str(i): "a" * 100 for i in range(5)}, "rest": opaque}),
            '{"x":1}'.ljust(4 * 1024 * 1024 + 1),
        ):
            assert trial(raw, hint, 3, overview=True)["reason"] == "needs_query"
        nested = {
            "a/b": {"x~y": False},
            "data": [{"id": 12, "long": "z" * 600}, {"id": 44}, {"id": 983254}],
            "object": {"deeper": {"more": {"stop": "unread"}}},
            "items": None,
        }
        raw = json.dumps(nested)
        view = trial(raw, hint, 0, sample=True)
        assert view == {
            "route": "sample",
            "scope": "sampled_scalars",
            "complete": True,
            "fields": {"/a~1b/x~0y": False, "/data/0/id": 12, "/data/1/id": 44, "/items": None},
            "skipped": ["/data/0/long", "/object/deeper/more"],
            "partial_arrays": ["/data"],
        }
        assert not any(v in json.dumps(view) for v in ["983254", "unread", "zzz"])
        assert trial(raw, "读取 missing", 3, names=True, sample=True)["reason"] == "needs_query"
        assert trial(raw, "读取 data", 3, names=True, sample=True)["reason"] == "needs_query"
        assert trial(raw, "读取 items", 0, names=True, sample=True)["route"] == "project"
        assert trial(raw, "取 " + mark("/data/2/id"), 0, sample=True)["fields"] == {
            "/data/2/id": 983254
        }
        assert trial(raw, "取 " + mark("/absent"), 1, sample=True)["error"] == "missing_field"
        trial(raw, hint, 2, sample=True, overview=True)
        for key in ("sample", "overview", "small", "inline", "names"):
            trial(raw, {"op": "read"}, 2, **{key: True})
        assert trial('{"k":true}', hint, 3, sample=True)["reason"] == "needs_query"
        assert trial('{"k":true}', hint, 0, sample=True, small=True)["route"] == "inline"
        assert trial(raw, hint, 3, sample=True, extension="txt")["reason"] == "needs_query"
        huge = json.dumps({"root": "x" * 700, "other": {str(i): "r" * 100 for i in range(5)}})
        assert trial(huge, hint, 3, cap=512, sample=True)["reason"] == "needs_query"
        assert trial(huge, hint, 0, cap=1024, sample=True)["skipped"] == ["/root"]
        for bad in (
            raw + "!",
            "[" + raw + "]",
            json.dumps({"deep": {str(i): i for i in range(17)}, "f": "z" * 550}),
            json.dumps({"a": {"x\nz": 17}, "b": "a" * 600}),
            json.dumps({"a": {"k" * 129: 17}, "b": "a" * 600}),
            json.dumps({"a": "b" * 530}),
            json.dumps({str(k): "x" * 90 for k in range(13)}),
            json.dumps({str(k): {str(j): j for j in range(12)} for k in range(5)}).ljust(560),
            raw.ljust(4 * 1024 * 1024 + 1),
        ):
            assert trial(bad, hint, 3, sample=True)["reason"] == "needs_query"
        lines = '{"v":1}\n{"v":2}\n{"v":1}\n'
        assert trial(lines, "count " + mark("/v == 1"), 0, extension="jsonl")["count"] == 2
        q = {"op": "jsonl_count", "pointer": "/v", "equals": 1}
        assert trial(lines + "{", q, 1)["error"] == "invalid_json"
        assert trial(lines.encode() + b"\xff", q, 1)["error"] == "invalid_utf8"
        assert trial('{"v":1}\n' * 100000, q, 3)["reason"] == "record_limit"
        assert (
            trial("head\nBAD 1\nBAD 2", "first " + mark("BAD"), 0, extension="log")["match"]["line"]
            == 2
        )
        assert trial("head", "第一条 " + mark("BAD"), 0, extension="log")["match"] is None
        assert (
            trial("head", "最后一条 " + mark("BAD"), 3, extension="log")["reason"] == "needs_query"
        )
        assert (
            trial("x" * 800, {"op": "first", "literal": "x"}, 3, cap=512)["reason"]
            == "output_limit"
        )
        assert (
            trial('{"x":1}', {"op": "json", "fields": ["/missing"]}, 1)["error"] == "missing_field"
        )
        assert (
            trial(
                doc,
                {"op": "json", "count": {"array": "/missing", "pointer": "/x", "equals": True}},
                1,
            )["error"]
            == "expected_array"
        )
        assert (
            trial('{"a":2}garbage', {"op": "json", "fields": ["/a"]}, 1)["error"] == "invalid_json"
        )
        assert (
            trial('{"a":2}' + " " * (4 * 1024 * 1024), {"op": "json", "fields": ["/a"]}, 3)[
                "reason"
            ]
            == "scan_limit"
        )
        assert trial('{"x":"' + "z" * 1500000 + '","a":11}', {"op": "json", "fields": ["/a"]}, 0)[
            "fields"
        ] == {"/a": 11}
        assert (
            trial('{"x":"' + "z" * 600 + '"}', {"op": "json", "fields": ["/x"]}, 3, cap=512)[
                "reason"
            ]
            == "output_limit"
        )
        assert trial("\0" * 200, {"op": "read"}, 3, cap=512)["reason"] == "output_limit"
        assert trial(b"\xff", {"op": "read"}, 1)["error"] == "invalid_utf8"
        for q in [
            {"op": "read", "other": True},
            {"op": "json"},
            {"op": "json", "fields": ["x"]},
            {"op": "json", "fields": ["/x", "/x"]},
            {"op": "first", "literal": ""},
            {"op": "json", "fields": ["/v"] * 17},
            {"op": "unknown"},
        ]:
            trial("x", q, 2)
    print("Bounded routing, error typing, hint inference and fallback checks passed.")


if __name__ == "__main__":
    main()
