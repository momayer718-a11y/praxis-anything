"""Argument and evidence checks for the optional ordinal follow-up."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from route_focus import position, prefetch, select_pointer
from route_host import Host, compact


def main(binary):
    for phrase, n in [
        ("第十项", 10),
        ("第 十二 项", 12),
        ("第 77 段", 77),
        ("第三的标题", 3),
        ("第九十九个", 99),
        ("the 31st item", 31),
        ("11th declaration", 11),
        ("Ninth record", 9),
        ("Read the third entry from the end-date.", 3),
    ]:
        assert position(phrase) == n, (phrase, position(phrase))
    for phrase in [
        "第几行",
        "第三行",
        "第0项",
        "第001项",
        "第六十十条",
        "第三和第四个",
        "第2项和第3项",
        "不要第三个",
        "倒数第三项",
        "第10000项",
        "2nd line",
        "1th symbol",
        "11st symbol",
        "third and fourth heading",
        "not the third entry",
        "Read the third entry from the end.",
        "Read the third entry FROM   THE END of rows.",
        "Read the third entry from the end-of-list.",
        "Read the third entry from the end-of-list array.",
        "Read the third entry from the end-of-year.",
        "Read the third entry from the end- please include its ID.",
        "Read the third entry from the end-of-year field from the end.",
        "Read the third entry from the end-of-year field or from the end-of-day array.",
        "第三项" + chr(96) + "/path" + chr(96),
    ]:
        assert position(phrase) is None, phrase
    sample = dict(route="inline", complete=True, text=compact({"rows": [1, 2, 3, 4]}))
    assert select_pointer("Read the third entry from the end.", sample) is None
    assert select_pointer("Read the third entry from the start.", sample) == "/rows/2"
    # Count all arrays before checking whether the ordinal is in range.
    conflict = dict(route="inline", complete=True, text=compact({"end-of-year": list(range(7))}))
    sample = dict(route="sample", complete=True, scope="sampled_scalars", partial_arrays=["/end-of-year"])
    for query in (
        "Read the third entry from the end-of-year array, counting backwards from the last item.",
        "Counting backwards, read the third entry from the end-of-year array.",
        "Read the third entry from the rows array and compare it with the data from the end-of-year array.",
        "Read the third entry from the end-of-year array or the end-of-day array.",
    ):
        assert position(query) is None
        assert select_pointer(query, conflict) is None
        assert select_pointer(query, sample) is None
    for name, label in [("end-of-year", "field"), ("end-of-list-markers", "array")]:
        query = f"Read the third entry from the {name} {label}."
        assert position(query) == 3
        proof = dict(route="inline", complete=True, text=compact({name: [1, 2, 3, 4]}))
        assert select_pointer(query, proof) == f"/{name}/2"
        assert select_pointer(query, dict(proof, text=compact({"other": [1, 2, 3]}))) is None
        sample = dict(route="sample", scope="sampled_scalars", complete=True, partial_arrays=["/" + name])
        assert select_pointer(query, sample) == f"/{name}/2"
        assert select_pointer(query, dict(sample, partial_arrays=["/other"])) is None
        assert select_pointer(query, dict(sample, complete=False)) is None
    for shorter in ([], [1], [1, 2]):
        receipt = dict(route="inline", complete=True, text=compact({"a": shorter, "b": [1, 2, 3]}))
        assert select_pointer("取 a 的第三项", receipt) is None
    with TemporaryDirectory() as tmp:
        path = Path(tmp).resolve() / "report.json"
        host = Host(allow_sample=True, allow_names=True, allow_small_json=True)
        path.write_text(compact({"a/b~c": [{"k": 1}, {"k": 2}, {"k": 3}], "pad": "x" * 600}))
        plain = host.invoke(binary, path, "--hint", "第三项内容")
        assert select_pointer("第三项", plain) == "/a~1b~0c/2"
        assert select_pointer("第一项", plain) is None
        assert select_pointer("第五项", dict(plain, complete=False)) is None
        result, trace = prefetch(host, binary, path, "第三项")
        assert result["fields"] == {"/a~1b~0c/2": {"k": 3}} and trace["status"] == "project"
        assert trace["initial"] == "sample"
        result, trace = prefetch(host, binary, path, "第四项")
        assert result.get("reason") == "needs_query" and trace["status"] == "missing_field"
        assert not result.get("complete") and "fields" not in result
        assert prefetch(Host(), binary, path, "第三项")[1] is None
        assert prefetch(Host(allow_overview=True), binary, path, "第三项")[1] is None
        for data in [
            {"a": [1, 2, 3], "b": [3, 4, 5]},
            {"a": [1, 2, 3], "b": [3, 4, 5], "pad": "x" * 700},
            {"a": {"b": [1, 2, 3]}, "pad": "x" * 700},
            {"a": [1, 2]},
        ]:
            path.write_text(compact(data))
            assert prefetch(host, binary, path, "第三项")[1] is None
        path.write_text(compact({"a": [1, 2, "x" * 800]}))
        result, trace = prefetch(host, binary, path, "第三项")
        assert result.get("reason") == "needs_query" and "fields" not in result
        assert trace["status"] == "output_limit", trace
        path.write_text(compact({"a": [], "b": [1, 2, 3]}))
        result, trace = prefetch(host, binary, path, "取 a 的第三项")
        assert trace is None and result["route"] == "inline"
        path.write_text(compact({"items": [{"n": 0}, {"n": 3}]}))
        result, trace = prefetch(host, binary, path, "第二条记录")
        assert result["fields"] == {"/items/1": {"n": 3}} and trace["initial"] == "inline"
        text = path.with_suffix(".txt")
        text.write_text(path.read_text())
        assert prefetch(Host(allow_inline=True), binary, text, "第二条记录")[1] is None
        for bad in (True, 1, 1048577, "512"):
            try:
                host.invoke(
                    binary, path, "--query", json.dumps({"op": "read"}), max_output_bytes=bad
                )
            except ValueError:
                pass
            else:
                raise AssertionError(bad)
    print("Ordinal guards, escaping, conflicting arrays and bounded item reads passed.")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
