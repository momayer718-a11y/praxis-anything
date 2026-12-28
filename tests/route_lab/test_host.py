"""Run with a built praxis-next. No model, live service or outside input."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from route_host import Host, compact


def main(binary):
    for setting in Host.__dataclass_fields__:
        for value in ("false", "0", 1, [], None):
            try:
                Host(**{setting: value})
            except TypeError:
                pass
            else:
                raise AssertionError(f"{setting} accepted a non-boolean option")
    locked = Host()
    names = Host(allow_names=True)
    adaptive = Host(allow_names=True, allow_small_json=True)
    with TemporaryDirectory() as temporary:
        path = Path(temporary).resolve() / "--weird ' 中文.json"
        raw = compact({"price": 2, "other": "示例文字"})
        path.write_text(raw)
        assert locked.invoke(binary, path, "--hint", "读取 price")["reason"] == "needs_query"
        assert names.invoke(binary, path, "--hint", "读取 price")["fields"] == {"/price": 2}
        assert adaptive.invoke(binary, path, "--hint", "读取 missing")["reason"] == "needs_query"
        assert names.invoke(binary, path, "--hint", "意思是什么")["reason"] == "needs_query"
        assert adaptive.invoke(binary, path, "--hint", "意思是什么")["text"] == raw
        assert adaptive.invoke(
            binary, path, "--query", compact({"op": "read", "path": "other"})
        ) == {"error": "request_or_open_failed"}
        assert (
            locked.invoke(binary, path, "--hint", "--allow-small-json")["reason"] == "needs_query"
        )
        assert adaptive.invoke(binary, path, "--query", json.dumps({"op": "unknown"}))["error"]
        assert adaptive.present({"reason": "needs_query", "complete": False}) is None
        assert "12345" not in adaptive.present(
            {"complete": False, "count": 12345, "reason": "scan_limit"}
        )
        assert "jsonl_count" not in adaptive.menu(path, "读取 name")
        assert "count" in adaptive.menu(path, "统计数目")
        assert "jsonl_count" in adaptive.menu(path.with_suffix(".jsonl"), "匹配的行")
        for arg, value in [("--other", "x"), ("--hint", "x" * 16385), ("--query", "abc\0")]:
            try:
                locked.invoke(binary, path, arg, value)
            except ValueError:
                pass
            else:
                raise AssertionError("invalid request accepted")
        fence = chr(96) * 3
        wrapped = fence + "json\n" + raw + "\n" + fence
        assert adaptive.unwrap(wrapped) == raw
        assert adaptive.unwrap("extra " + wrapped) == "extra " + wrapped
        assert adaptive.unwrap(wrapped + "\n" + wrapped) == wrapped + "\n" + wrapped
        assert adaptive.unwrap(wrapped + " prose") == wrapped + " prose"
        active = Host(explicit_stages=True)
        messages = []
        active.start(messages, True)
        assert messages == []
        active.start(messages, False)
        assert len(messages) == 1 and "工具" in messages[0]["content"]
        assert "裸 JSON" in active.menu(path, "读取 name")
        aware = Host(explicit_stages=True, budget_aware=True)
        sample = []
        aware.start(sample, False, path)
        assert sample == messages
        large = path.with_name("large.jsonl")
        large.write_text('{"value":1}\n' * 500)
        sample = []
        aware.start(sample, True, large)
        assert sample == []
        aware.start(sample, False, large)
        assert (
            "jsonl_count" in sample[-1]["content"]
            and str(large.stat().st_size) in sample[-1]["content"]
        )
        preview = Host(allow_overview=True)
        big = path.with_name("report.json")
        big.write_text(compact({"top": 7, "inner": {"value": "q" * 580}}))
        check = preview.invoke(binary, big, "--hint", "报告是否正常")
        assert check["fields"] == {"/top": 7} and check["containers"] == ["/inner"]
        assert "顶层" in preview.present(check) and "qqq" not in preview.present(check)
        assert locked.invoke(binary, big, "--hint", "报告是否正常")["reason"] == "needs_query"
        detail = Host(allow_sample=True)
        doc = detail.invoke(binary, big, "--hint", "报告是否正常")
        assert doc["fields"] == {"/top": 7} and doc["skipped"] == ["/inner/value"]
        assert "部分数据" in detail.present(doc) and "qqq" not in detail.present(doc)
        try:
            detail.present(dict(doc, scope="wrong"))
        except ValueError:
            pass
        else:
            raise AssertionError("sample with invalid scope accepted")
        assert path.read_text() == raw
    print("Host permissions, display and read-only command checks passed.")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
