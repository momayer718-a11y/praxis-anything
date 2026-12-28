"""Find a bounded first read from a symptom report and its public reproducer.

The caller supplies trusted, already authorized source snapshots. The selector
does not open paths, import code or change the files. Its estimates guide a
first read. Further inspection and testing remain the developer's responsibility.
"""

import ast
from pathlib import PurePosixPath
import re

TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9]+")
RUST = re.compile(
    r"^( *)(?:pub(?:\([^()]*\))?\s+)?(?:(?:async|const|unsafe)\s+)*fn\s+([A-Za-z_]\w*)\b",
    re.ASCII,
)
GENERIC = frozenset(
    """
and the with from into have has for that this when such were returns return type other
keep these should must first after before using issue test assert error class none false true
some main file files line lines code following examples example result results get set input
""".split()
)


def words(text):
    return {
        w.lower().removesuffix("s")
        for w in TOKEN.findall(text)
        if len(w) >= 3 and w.lower() not in GENERIC
    }


def imports(reproducer):
    try:
        tree = ast.parse(reproducer)
    except (SyntaxError, ValueError, RecursionError):
        return set()
    result = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            result.update(a.name.split(".")[-1] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            result.add(node.module.split(".")[-1])
    return result


def functions(path, source):
    """Yield (name, start, end) in physical LF lines."""
    if path.endswith(".py"):
        try:
            nodes = ast.parse(source).body
        except (SyntaxError, ValueError, RecursionError):
            return
        for node in nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                yield (
                    node.name,
                    min([node.lineno] + [d.lineno for d in node.decorator_list]),
                    node.end_lineno,
                )
    elif path.endswith(".rs"):
        lines = source.split("\n")
        for n, line in enumerate(lines):
            if (
                line.strip() == "#[cfg(test)]"
                and n + 1 < len(lines)
                and lines[n + 1].startswith("mod ")
            ):
                return
            match = RUST.match(line)
            if not match:
                continue
            if line.rstrip().endswith("}"):
                yield match[2], n + 1, n + 1
                continue
            end = next(
                (
                    j
                    for j in range(n + 1, min(len(lines), n + 170))
                    if lines[j].rstrip() == match[1] + "}"
                ),
                None,
            )
            if end is not None:
                yield match[2], n + 1, end + 1


def candidates(issue, reproducer, sources):
    wanted = words(issue)
    literals = set(re.findall(r"[a-zA-Z][a-zA-Z0-9]*[_-][a-zA-Z0-9_-]+", issue))
    names = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", reproducer))
    packages = imports(reproducer)
    entries = []
    for path, text in sorted(sources.items()):
        module = PurePosixPath(path).stem
        direct = module in packages
        rows = text.split("\n")
        for name, start, end in functions(path, text):
            body = "\n".join(rows[start - 1 : end])
            if end < len(rows):
                body += "\n"
            terms = words(body)
            score = 6 * int(direct) + 4 * int(bool(words(module) & wanted))
            score += 6 * int(name in names) + 5 * len(words(name) & wanted)
            score += 2 * len(terms & wanted) + 5 * sum(literal in body for literal in literals)
            if name == "main" and name not in names:
                score //= 2
            entries.append((score, dict(path=path, first=start, last=end, text=body), name, terms))
    return sorted(entries, key=lambda v: -v[0])


def select(issue, reproducer, sources, budget=6400):
    """Prefer a matching module. Include a very similar sibling when unambiguous."""
    if type(budget) is not int or not 0 < budget <= 65536:
        raise ValueError("invalid UTF-8 source budget")
    fallback = {"route": "discover", "blocks": []}
    if not issue or not reproducer or not sources or len(sources) > 128:
        return fallback
    if len(issue) > 16384 or len(reproducer) > 32768 or sum(map(len, sources.values())) > 2_000_000:
        return fallback
    if any("\r" in s.replace("\r\n", "") for s in sources.values()):
        return fallback
    items = candidates(issue, reproducer, sources)
    if not items or items[0][0] < 9:
        return fallback
    premier, first, name, terms = items[0]
    if len(items) > 1 and items[1][0] == premier and items[1][1]["path"] != first["path"]:
        return fallback
    shared = set(re.findall(r"[a-zA-Z][a-zA-Z0-9]*[_-][a-zA-Z0-9_-]+", issue))
    shared = {token for token in shared if token in first["text"]}
    siblings = []
    related = []
    for score, item, symbol, other in items[1:]:
        if item["path"] != first["path"]:
            if symbol == name and len(terms) >= 10 and all(s in item["text"] for s in shared):
                overlap = len(terms & other) / len(terms | other)
                if overlap >= 0.45:
                    siblings.append((overlap, item))
        elif score >= max(6, premier // 3):
            related.append(item)
    siblings.sort(key=lambda p: -p[0])
    companion = []
    if siblings and (len(siblings) == 1 or siblings[0][0] - siblings[1][0] >= 0.05):
        companion = [siblings[0][1]]
    blocks = []
    for block in [first, *companion, *related]:
        size = len(block["text"].encode())
        if size <= budget:
            blocks.append(block)
            budget -= size
        if len(blocks) >= 3:
            break
    if not blocks or blocks[0] != first:
        return fallback
    route = "linked" if len({b["path"] for b in blocks}) > 1 else "symbol"
    return {"route": route, "blocks": blocks}
