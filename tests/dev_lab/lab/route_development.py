"""Bounded source selection for development requests with named code symbols.

Only the issue and an authorized path -> UTF-8 text mapping are inputs. The
return value carries source excerpts and their 1-based inclusive line ranges.
No repositories, tests, labels or model APIs are inspected by this module.
"""

import ast
import re
from pathlib import PurePosixPath

WORD = re.compile(r"[a-zA-Z_][a-zA-Z_0-9]*")
QUALIFIED = re.compile(r"([a-zA-Z_]\w*?)(?:\.|::)([a-zA-Z_]\w*)", re.ASCII)
RUST_ITEM = re.compile(
    r"^( *)(?:pub(?:\([^()]*\))?\s+)?(?:async\s+|const\s+|unsafe\s+)*"
    r"(fn|struct|impl|enum)\s+([a-zA-Z_]\w*)\b",
    re.ASCII,
)
FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def _python(text, symbols):
    try:
        nodes = ast.parse(text).body
    except (SyntaxError, ValueError, RecursionError):
        return [], set()
    chosen = [n for n in nodes if isinstance(n, FUNCTION) and n.name in symbols]
    if not chosen:
        return [], set()
    names = {n.id for node in chosen for n in ast.walk(node) if isinstance(n, ast.Name)}
    include = []
    for n in nodes:
        if isinstance(n, FUNCTION):
            if n in chosen:
                include.append(n)
            continue
        bound = set()
        for child in ast.walk(n):
            if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
                bound.add(child.id)
            if isinstance(child, ast.alias):
                bound.add(child.asname or child.name.split(".")[0])
        if bound & names and n.end_lineno - n.lineno <= 36:
            include.append(n)
    spans = []
    for n in include:
        start = min([n.lineno] + [d.lineno for d in getattr(n, "decorator_list", ())])
        spans.append((start, n.end_lineno))
    return spans, {n.name for n in chosen}


def _rust(text, symbols):
    lines = text.splitlines()
    spans = []
    found = set()
    for i, line in enumerate(lines):
        match = RUST_ITEM.match(line)
        if not match or match[3] not in symbols or match[2] == "impl":
            continue
        start = i
        while start and lines[start - 1].lstrip().startswith(("#[", "///")):
            start -= 1
        if line.rstrip().endswith(("}", ";")):
            end = i
        else:
            end = next(
                (
                    j
                    for j in range(i + 1, min(len(lines), i + 180))
                    if lines[j].rstrip() == match[1] + "}"
                ),
                None,
            )
        if end is not None:
            spans.append((start + 1, end + 1))
            found.add(match[3])
    return spans, found


def excerpts(path, source, symbols):
    """Resolve a set of names to exact line slices. Rust ranges are heuristic."""
    if path.endswith(".rs"):
        spans, names = _rust(source, symbols)
    elif path.endswith(".py"):
        spans, names = _python(source, symbols)
    else:
        return [], set()
    lines = source.splitlines(keepends=True)
    merged = []
    for left, right in sorted(spans):
        if merged and left <= merged[-1][1] + 2:
            merged[-1][1] = max(merged[-1][1], right)
        else:
            merged.append([left, right])
    return [
        dict(path=path, first=left, last=right, text="".join(lines[left - 1 : right]))
        for left, right in merged
    ], names


def select(issue, sources, budget=6400):
    """Prefetch small, unambiguous named edits. All other requests use discovery."""
    if type(budget) is not int or not 0 < budget <= 65536:
        raise ValueError("invalid UTF-8 source budget")
    fallback = {"route": "discover", "blocks": []}
    words = set(WORD.findall(issue))
    qualified = set(QUALIFIED.findall(issue))
    wanted = {}
    for path in sorted(sources):
        source = sources[path]
        module = PurePosixPath(path).stem
        if path.endswith(".py") and module in words:
            explicit = {symbol for prefix, symbol in qualified if prefix == module}
            wanted[path] = explicit or {w for w in words if "_" in w or len(w) >= 6}
        if path.endswith(".rs"):
            for prefix, symbol in qualified:
                if re.search(r"\bimpl\s+" + re.escape(prefix) + r"\s*\{", source):
                    wanted.setdefault(path, set()).update((prefix, symbol))
    if not 1 <= len(wanted) <= 2:
        return fallback
    blocks = []
    for path, symbols in wanted.items():
        parts, names = excerpts(path, sources[path], symbols)
        explicit = {n for p, n in qualified if p == PurePosixPath(path).stem or p in symbols}
        if not names or not explicit <= names:
            return fallback
        blocks.extend(parts)
    if sum(len(s["text"].encode("utf8")) for s in blocks) > budget:
        return fallback
    route = "linked" if len(wanted) > 1 else "symbol"
    return {"route": route, "blocks": blocks}
