"""Public engineering fixtures for the standalone repository (Python 3.11+).

Three eight-question blocks cover the manifest/lockfile, a Rust implementation
and a Rust test file. All indexes are deterministic views of source bytes, not
observed build, test or model results. The .log inputs are numbered source
listings, using that extension for the router's first-match operation.

Prefer the checked-out files so an unchanged source archive works without Git.
If any file has changed, read its pinned public blob from local history instead.
Nothing is fetched or built. This corpus does not reproduce earlier measurements.
"""

import hashlib
import os
import re
import subprocess
import tomllib
from pathlib import Path

from fixtures import compact

SOURCE = "462cc70153482dd7ee61dd8d10b2525166189c6a"
DIGESTS = {
    "Cargo.toml": "0cefec98d6d5c4f559631ac4fa61dea53d96c438c9073f4ae7036ddb1c13c6f5",
    "Cargo.lock": "b0da781f89cfe5d21e7a3026f1f100691aa0592acb3d43c1cfd2479fcd26c862",
    "src/contract.rs": "5bec8fb6d2c1276331da98abe239045dcaf54ad835871557daf996a8a3b4d1b3",
    "tests/compact_cli.rs": "47f1fbb725dc92a943daa44d7a5a7c4be687eef5fe40aea6ae747adc2fef8bc0",
}


def source_text(base, name):
    expected = DIGESTS[name]
    path = base / name
    raw = path.read_bytes().replace(b"\r\n", b"\n") if path.is_file() else b""
    if hashlib.sha256(raw).hexdigest() != expected:
        try:
            raw = subprocess.check_output(
                ["git", "-C", str(base), "cat-file", "blob", SOURCE + ":" + name],
                stderr=subprocess.PIPE,
                env=dict(os.environ, GIT_NO_LAZY_FETCH="1"),
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            raise ValueError(f"Need original {name} or local Git history for {SOURCE}") from exc
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"Source digest mismatch for {name} at {SOURCE}")
    return raw.decode("utf-8")


def question(block, kind, ext, raw, prompt, expected, proof):
    # Include only the output keys and types in the user prompt.
    labels = {str: "字符串", int: "整数", bool: "布尔"}
    shape = ",".join(f'"{key}":{labels[type(value)]}' for key, value in expected.items())
    return dict(
        block=block,
        kind=kind,
        ext=ext,
        raw=raw,
        goal=prompt + "。返回 {" + shape + "}。",
        expected=expected,
        proof=proof,
    )


def first(block, name, source, literal, pattern):
    numbered = list(enumerate(source.splitlines(), 1))
    listing = "".join(f"{i}  {text}\n" for i, text in numbered)
    row, line = next((i, line) for i, line in numbered if literal in line)
    found = re.search(pattern, line)
    if not found:
        raise ValueError(f"Unexpected first match in {name} on line {row}")
    return question(
        block, name, "log", listing,
        f"带行号的文件清单中，首次出现 `{literal}` 的那一行，给出行号和名称",
        {"row": row, "name": found[1]}, {"first": literal},
    )


def count(block, name, rows, field, value):
    return question(
        block, name, "jsonl", "".join(compact(row) + "\n" for row in rows),
        f"统计索引中 `/{field} == {compact(value)}` 的记录数",
        {"n": sum(type(r[field]) is type(value) and r[field] == value for r in rows)},
        {"eq": ["/" + field, value]},
    )


def combined(block, name, doc, array, field, value, other):
    return question(
        block, name, "json", compact(doc),
        f"统计 `/{array}/*/{field} == {compact(value)}` 的记录数，另取 `/metadata/{other}`",
        {
            "n": sum(type(r[field]) is type(value) and r[field] == value for r in doc[array]),
            other: doc["metadata"][other],
        },
        {"eq": ["/" + array, "/" + field, value], "fields": ["/metadata/" + other]},
    )


def cargo_tasks(cargo, lock):
    manifest = tomllib.loads(cargo)
    packages = tomllib.loads(lock)
    rows = [
        {
            "name": p["name"],
            "version": p["version"],
            "dependency_count": len(p.get("dependencies", [])),
            "has_checksum": "checksum" in p,
        }
        for p in packages["package"]
    ]
    meta = {"lock_version": packages["version"], "package_count": len(rows)}
    index = {"metadata": meta, "packages": rows}
    yield question(
        1, "cargo-binary", "json", compact(manifest),
        "读取清单中的 `/bin/0/name` 和 `/bin/0/path`",
        {"name": manifest["bin"][0]["name"], "path": manifest["bin"][0]["path"]},
        ["/bin/0/name", "/bin/0/path"],
    )
    yield question(
        1, "locked-package", "json", compact(index),
        "从锁文件索引提取 `/packages/17/name` 和 `/packages/17/version`",
        {"name": rows[17]["name"], "version": rows[17]["version"]},
        ["/packages/17/name", "/packages/17/version"],
    )
    yield first(1, "lock-first-name", lock, "name =", r'^name = "([^"]+)"')
    yield count(1, "lock-one-dependency", rows, "dependency_count", 1)
    pkg = manifest["package"]
    yield question(
        1, "cargo-package", "toml", cargo,
        "给出 package 段声明的包名和版本",
        {"name": pkg["name"], "version": pkg["version"]}, ["*"],
    )
    excerpt = lock.split("[[package]]", 2)[1].strip() + "\n"
    first_package = tomllib.loads(excerpt)
    yield question(
        1, "lock-excerpt", "txt", excerpt,
        "给出这条锁文件记录的版本字符串和 dependencies 列表的第一个名称",
        {"version": first_package["version"], "dependency": first_package["dependencies"][0]},
        ["*"],
    )
    yield question(
        1, "lock-summary", "json", compact(meta),
        "读取 lock_version 和 package_count",
        {"format": meta["lock_version"], "total": meta["package_count"]},
        ["/lock_version", "/package_count"],
    )
    yield combined(1, "lock-checksums", index, "packages", "has_checksum", True, "lock_version")


def rust_tasks(block, path, source, cargo):
    implementation = block == 2
    tag = "contract" if implementation else "compact-test"
    lines = source.splitlines()
    rows, declarations = [], []
    for number, text in enumerate(lines, 1):
        indent = len(text) - len(text.lstrip(" "))
        rows.append({"line": number, "text": text, "indent": indent, "blank": not text.strip()})
        # A lexical index, intentionally limited to these single-line prefixes.
        match = re.match(r"^\s*(pub )?(fn|struct|enum) ([A-Za-z_][A-Za-z_0-9]*)", text)
        if match:
            declarations.append(
                {"line": number, "name": match[3], "kind": match[2], "public": bool(match[1])}
            )
    meta = {"file": path, "line_count": len(lines), "source_bytes": len(source.encode())}
    index = {"metadata": meta, "lines": rows}
    j = 3 if implementation else 6
    entry = declarations[j]
    yield question(
        block, tag + "-declaration", "json", compact({"declarations": declarations}),
        f"读取声明索引中的 `/declarations/{j}/name` 和 `/declarations/{j}/line`",
        {"id": entry["name"], "row": entry["line"]},
        [f"/declarations/{j}/name", f"/declarations/{j}/line"],
    )
    j = 87 if implementation else 13
    yield question(
        block, tag + "-line", "json", compact(index),
        f"逐字读取源码索引里的 `/lines/{j}/text`",
        {"text": rows[j]["text"]}, [f"/lines/{j}/text"],
    )
    if implementation:
        yield first(block, tag + "-first-struct", source, "pub struct", r"pub struct (\w+)")
        yield count(block, tag + "-functions", declarations, "kind", "fn")
        constants = [line for line in lines if line.startswith("pub const ")]
        names = [line.split()[2].removesuffix(":") for line in constants]
        yield question(
            block, tag + "-constants", "txt", "\n".join(constants) + "\n",
            "按源码顺序给出第二个和最后一个常量的标识符",
            {"second": names[1], "last": names[-1]}, ["*"],
        )
        enum = re.search(r"pub enum Outcome \{\n([^}]+)\}", source)
        variants = [s.strip() for s in enum[1].split(",") if s.strip()]
        yield question(
            block, tag + "-outcomes", "txt", enum[0] + "\n",
            "这个枚举共有多少个变体，最后一个变体叫什么",
            {"total": len(variants), "last": variants[-1]}, ["*"],
        )
    else:
        yield first(block, tag + "-first-fn", source, "fn ", r"fn (\w+)\(")
        yield count(block, tag + "-nonblank", rows, "blank", False)
        release = tomllib.loads(cargo)["profile"]["release"]
        yield question(
            block, tag + "-release", "toml", cargo,
            "读取 profile.release 段中的 lto 字符串和 codegen-units 整数",
            {"lto": release["lto"], "units": release["codegen-units"]}, ["*"],
        )
        methods = [d for d in declarations if d["kind"] == "fn"][:4]
        signatures = "".join(lines[d["line"] - 1] + "\n" for d in methods)
        yield question(
            block, tag + "-methods", "txt", signatures,
            "按这份测试源码节选的顺序，给出第二个和第四个函数名",
            {"second": methods[1]["name"], "fourth": methods[3]["name"]}, ["*"],
        )
    yield question(
        block, tag + "-summary", "json", compact(meta),
        "读取 file 和 line_count",
        {"path": path, "lines": len(lines)}, ["/file", "/line_count"],
    )
    if implementation:
        yield combined(block, tag + "-blank", index, "lines", "blank", True, "source_bytes")
    else:
        yield combined(block, tag + "-indent", index, "lines", "indent", 8, "source_bytes")


def tasks(base):
    files = {name: source_text(Path(base), name) for name in DIGESTS}
    cargo = files["Cargo.toml"]
    yield from cargo_tasks(cargo, files["Cargo.lock"])
    for block, path in enumerate(("src/contract.rs", "tests/compact_cli.rs"), 2):
        yield from rust_tasks(block, path, files[path], cargo)
