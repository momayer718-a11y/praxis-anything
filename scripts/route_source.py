"""Choose original lines for a first read of a host-approved source snapshot.

Pass a JSON object with goal and files on stdin. File values must be full text.
The optional adapter only returns evidence. It never opens the supplied labels.
"""

import ast
import re
from pathlib import PurePath

_WORD = re.compile(r"(?:--)?[a-zA-Z_][a-zA-Z_0-9]*(?:-[a-zA-Z_0-9]+)*")
_QUOTE = re.compile(r"""(?<![a-zA-Z])([`"'])([^\n]{1,96}?)\1""")
_RANGE = r"(\d{1,8})(?:\s*(?:-|–|—|至|到|\.\.|to)\s*[Ll]?(\d{1,8}))?"
_LINES = re.compile(r"(?<![A-Za-z0-9_])(?:L|lines?\s+)" + _RANGE, re.IGNORECASE)
_ZH_LINES = re.compile(r"第\s*" + _RANGE + r"\s*行")
_HEAD = re.compile(
    r'^(\s*)(?:(?:pub(?:\([^)]*\))?|unsafe|async|const(?=\s+fn)|extern "[^"]+")\s+)*'
    r"(?:(?:fn|struct|enum|type|trait|mod|impl(?:<[^>]+>)?|const|static(?: mut)?|macro_rules!)\s+"
    r"([A-Za-z_]\w*)|(?:function\s+)?([A-Za-z_]\w*)\s*\(\s*\)\s*\{"
    r"|(?:export\s+)?([A-Za-z_]\w*)=)"
)
_COMMON = {
    "the",
    "this",
    "that",
    "these",
    "those",
    "there",
    "their",
    "from",
    "with",
    "into",
    "using",
    "under",
    "when",
    "where",
    "what",
    "which",
    "then",
    "whether",
    "does",
    "have",
    "should",
    "would",
    "list",
    "each",
    "answer",
    "return",
    "only",
    "output",
    "json",
    "true",
    "false",
    "null",
    "file",
    "files",
    "line",
    "lines",
    "string",
    "given",
    "exactly",
    "code",
    "source",
    "function",
    "value",
    "values",
    "field",
    "fields",
    "default",
    "type",
    "name",
    "order",
    "first",
    "last",
}


def physical_lines(text: str, keepends: bool = False) -> list[str]:
    """Split on LF only, retaining any unterminated tail and no phantom final line.

    Git treats Unicode separators, form feeds and bare CR as data. Drop the
    CR of a CRLF terminator for matching, but preserve it when rendering.
    """
    parts = text.split("\n")
    tail = parts.pop()
    rows = [s + "\n" for s in parts] if keepends else [s.removesuffix("\r") for s in parts]
    if tail:
        rows.append(tail)
    return rows


def _words(s):
    return {w.lower().removeprefix("--").replace("-", "_") for w in _WORD.findall(s)}


def _anchors(goal, files):
    # File names and output schema keys are weak evidence on their own.
    for path in files:
        if "." in path or "/" in path:
            goal = goal.replace(path, " ").replace(PurePath(path).name, " ")
    goal = re.sub(r'\{\s*"[^"\n]*"\s*:[^{}]*\}', " ", goal)
    goal = goal.translate(str.maketrans("“”‘’", '""' + "''"))
    explicit = set()
    for _, value in _QUOTE.findall(goal):
        explicit.update(_words(value))
    for t in _WORD.findall(goal):
        if "_" in t or "-" in t or any(c.isupper() or c.isdigit() for c in t[1:]):
            explicit.update(_words(t))
    explicit.update(_words(" ".join(re.findall(r"([A-Za-z_]\w*)\s*\(", goal))))
    return explicit - {"json"}, {w for w in _words(goal) - _COMMON if len(w) >= 4}


def _blocks(path, rows):
    """Yield 1-based inclusive blocks, with a symbol name for code declarations."""
    ext = PurePath(path).suffix.lower()
    if ext in {".md", ".markdown", ".toml", ".ini"}:
        stack = []
        fence = ""
        for i, row in enumerate(rows, 1):
            if ext in {".toml", ".ini"}:
                m = re.match(r"^\s*\[\[?[^\]]+\]\]?\s*(?:#.*)?$", row)
            else:
                mark = re.match(r"^ {0,3}(`{3,}|~{3,})", row)
                if mark and not fence and mark[1].startswith("`"):
                    # A matching run on the same line delimits inline code.
                    rest = row[mark.end() :]
                    if any(run[0] == mark[1] for run in re.finditer(r"`+", rest)):
                        continue
                if mark and (
                    not fence
                    or (mark[1].startswith(fence) and not row[mark.end() :].strip(" \t"))
                ):
                    fence = "" if fence else mark[1]
                    continue
                m = not fence and re.match(r"^ {0,3}#{1,6}\s", row)
            if not m:
                continue
            level = m[0].count("#") if ext in {".md", ".markdown"} else 1
            while stack and stack[-1][0] >= level:
                yield stack.pop()[1], i - 1, ""
            stack.append((level, i))
        for _, start in stack:
            yield start, len(rows), ""
    elif ext == ".py":
        try:
            # Python otherwise interprets bare CR as an extra source line.
            tree = ast.parse("\n".join(rows).replace("\r", " "))
        except (SyntaxError, ValueError, RecursionError):
            return
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                yield min([n.lineno] + [d.lineno for d in n.decorator_list]), n.end_lineno, n.name
            elif isinstance(n, (ast.Assign, ast.AnnAssign)) and n.col_offset == 0:
                for target in n.targets if isinstance(n, ast.Assign) else [n.target]:
                    if isinstance(target, ast.Name):
                        yield n.lineno, n.end_lineno, target.id
    else:
        # Rust items and shell functions usually close at their opening indent.
        for i, row in enumerate(rows, 1):
            m = _HEAD.match(row)
            if not m:
                continue
            indent, rust, shell, assignment = m.groups()
            end = i
            header = row.split("//", 1)[0].rstrip()
            # A statement or an inline inner block may end on the opening line.
            # A quoted or commented closing brace is not a function terminator.
            # Keep scanning after a statement in a Rust or shell function head.
            is_function = shell or re.search(r"\bfn\s+\w+", header)
            unfinished = header.count("{") > header.count("}") or (
                is_function and "{" in header and header.endswith(";")
            )
            if not assignment and (unfinished or not header.endswith((";", "}"))):
                while end < len(rows):
                    line = rows[end]
                    other = _HEAD.match(line)
                    if other and len(other[1]) <= len(indent):
                        break
                    end += 1
                    if line.startswith(indent + "}") or (
                        "{" not in row and line.startswith(indent + ");")
                    ):
                        break
            while i > 1 and rows[i - 2].lstrip().startswith(("///", "#[", "//!")):
                i -= 1
            yield i, end, rust or shell or assignment


def _merge(spans, n):
    merged = []
    for lo, hi in sorted(spans):
        lo, hi = max(1, lo), min(n, hi)
        if lo > hi:
            continue
        if merged and lo <= merged[-1][1] + 2:
            merged[-1] = merged[-1][0], max(merged[-1][1], hi)
        else:
            merged.append((lo, hi))
    if sum(b - a + 1 for a, b in merged) >= n * 0.85 and n:
        return [(1, n)]
    return merged


def select(goal: str, files: dict[str, str]) -> dict[str, list[tuple[int, int]]]:
    """Select sorted inclusive ranges per authorized file. Empty files have no ranges."""
    strong, weak = _anchors(goal, files)
    requested = _LINES.findall(goal) + _ZH_LINES.findall(goal)
    lines = {p: physical_lines(src) for p, src in files.items()}
    blocks = {p: list(_blocks(p, rows)) for p, rows in lines.items()}
    result = {}
    for p, rows in lines.items():
        n = len(rows)
        words = [_words(row) for row in rows]
        available = set().union(*words)
        terms = strong & available
        hints = weak & available
        terms.update(name.lower() for _, _, name in blocks[p] if name.lower() in hints)
        if not terms and len(hints) >= 2:
            terms = hints
        exact = re.findall(re.escape(PurePath(p).name) + ":" + _RANGE, goal)
        bounds = [(int(a), int(b or a)) for a, b in requested + exact]
        spans = [(a - 3, b + 3) for a, b in bounds if 1 <= a <= b <= n]
        if len(files[p]) < 800 or not (terms or spans):
            result[p] = [(1, n)] if n else []
            continue
        owners = [None] * (n + 1)
        for a, b, name in sorted(blocks[p], key=lambda s: s[1] - s[0], reverse=True):
            owners[a : b + 1] = [(a, b, name)] * (b - a + 1)
        for i, tokens in enumerate(words, 1):
            if not terms & tokens:
                continue
            if not owners[i]:
                spans.append((i - 6, i + 8))
                continue
            a, b, name = owners[i]
            if b - a <= 100 or name.lower() in terms or i == a:
                spans.append((a, b))
            else:
                spans.extend([(a, a + 2), (i - 14, i + 16)])
        result[p] = _merge(spans, n)

    # Include direct helpers and their constants, including across files.
    frontier = {
        p: spans
        for p, spans in result.items()
        if spans != [(1, len(lines[p]))] or len(files[p]) < 800
    }
    for _ in range(2):
        refs = set()
        for p, spans in frontier.items():
            for a, b in spans:
                text = "\n".join(lines[p][a - 1 : b])
                refs.update(re.findall(r"\b(?:[A-Z]\w+|[a-z_]\w*(?=\s*\())", text))
        frontier = {}
        for p, items in blocks.items():
            extra = [
                (a, b)
                for a, b, name in items
                if name in refs and not any(lo <= a <= hi for lo, hi in result[p])
            ]
            if extra:
                frontier[p] = extra
                result[p] = _merge(result[p] + extra, len(lines[p]))
        if not frontier:
            break
    return result


def render(files, ranges):
    parts = []
    for path, spans in ranges.items():
        rows = physical_lines(files[path], keepends=True)
        end = 0
        for a, b in spans:
            if not end < a <= b <= len(rows):
                raise ValueError("invalid source selection")
            parts.append(
                f"--- {path} lines {a}-{b} of {len(rows)} ---\n" + "".join(rows[a - 1 : b])
            )
            end = b
        if not spans:
            parts.append(f"--- {path} no selected lines of {len(rows)} ---")
    return "\n".join(parts)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate property")
        result[key] = value
    return result


def automatic(goal, files):
    """Keep small multi-file questions intact. Prefer named definitions in one file."""
    if len(files) > 1:
        if sum(len(text.encode("utf-8")) for text in files.values()) <= 32 * 1024:
            return {
                path: [(1, len(physical_lines(text)))] if text else []
                for path, text in files.items()
            }
        return select(goal, files)
    if __package__:
        from .route_symbols import symbol
    else:
        from route_symbols import symbol
    return symbol(goal, files)


def prepare(request, policy="task"):
    """Read supplied strings only. Labels are never opened as filesystem paths."""
    if type(request) is not dict or set(request) != {"goal", "files"}:
        raise ValueError("expected goal and files")
    goal, files = request["goal"], request["files"]
    if not isinstance(goal, str) or not goal.strip() or len(goal.encode()) > 4096:
        raise ValueError("supply a nonempty UTF-8 goal of at most 4096 bytes")
    if type(files) is not dict or not 1 <= len(files) <= 8:
        raise ValueError("supply one to eight files")
    total = total_lines = 0
    for label, body in files.items():
        if (
            type(label) is not str
            or not label.strip()
            or not label.isprintable()
            or len(label.encode()) > 256
            or not isinstance(body, str)
            or "\0" in body
        ):
            raise ValueError("expected printable file labels and UTF-8 text values without NUL")
        total += len(body.encode())
        rows = physical_lines(body)
        total_lines += len(rows)
        if total > 256 * 1024 or any(len(line) > 8192 for line in rows):
            raise ValueError("snapshot exceeds 256 KiB or a line exceeds 8192 characters")
    if policy == "auto":
        spans = automatic(goal, files)
    elif policy == "task":
        spans = select(goal, files)
    elif policy in {"adaptive", "symbol"}:
        if __package__:
            from .route_symbols import adaptive, symbol
        else:
            from route_symbols import adaptive, symbol
        spans = (adaptive if policy == "adaptive" else symbol)(goal, files)
    else:
        raise ValueError("unknown source policy")
    if spans.keys() != files.keys():
        raise ValueError("selection escaped its scope")
    view = render(files, spans)
    selected = sum(b - a + 1 for regions in spans.values() for a, b in regions)
    return {
        "policy": policy,
        "ranges": spans,
        "selected_lines": selected,
        "total_lines": total_lines,
        "view": view,
    }


def main():
    import argparse
    import json
    import sys

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--policy", choices=("task", "adaptive", "symbol", "auto"), default="task")
    opts = ap.parse_args()
    try:
        raw = sys.stdin.buffer.read(512 * 1024 + 1)
        if len(raw) > 512 * 1024:
            raise ValueError("input exceeds 512 KiB")
        request = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        result = prepare(request, opts.policy)
    except (ValueError, OverflowError, RecursionError) as exc:
        ap.error(f"invalid snapshot ({type(exc).__name__})")
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + "\n").encode())


if __name__ == "__main__":
    main()
