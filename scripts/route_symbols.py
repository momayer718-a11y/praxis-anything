"""A narrower first read for questions with specific symbols or literal phrases."""

import re
from pathlib import PurePath

if __package__:
    from . import route_source as route
else:
    import route_source as route

_BRANCH = re.compile(r"^(?:if|elif|else|except|match|case|while|for|catch)\b|=>")
_REF = re.compile(r"\b(?:_*[A-Z]\w*|[a-z_]\w*(?=\s*\())")


def _references(text):
    # A combining mark can continue an identifier even when \b matches beside it.
    for match in _REF.finditer(text):
        start, end = match.span()
        if start and ("a" + text[start - 1]).isidentifier():
            continue
        if end < len(text) and ("a" + text[end]).isidentifier():
            continue
        yield match[0]


def _hits(goal, files, rows, items):
    # A quoted diagnostic should match as a phrase, not a bag of common words.
    goal = goal.translate(str.maketrans("“”‘’", '""' + "''"))
    goal = re.sub(r'\{\s*"[^"\n]*"\s*:[^{}]*\}', " ", goal)
    body = "\n".join(rows).casefold()
    phrases = set()
    for m in route._QUOTE.finditer(goal):
        q = m[2].strip().casefold()
        if len(q) >= 3 and (" " in q or not q.isascii()) and q in body:
            phrases.add(q)
            goal = goal.replace(m[0], " ")
    strong, weak = route._anchors(goal, files)
    names = {name.lower() for _, _, name in items}
    terms = strong | (weak & names)
    hits = {}
    for i, row in enumerate(rows, 1):
        matched = terms & route._words(row)
        matched.update(q for q in phrases if q in row.casefold())
        if matched:
            hits[i] = matched
    return hits


def _context(rows, i, a, b, ext):
    """Keep a small local window plus a nearby controlling condition, if any."""
    if ext in {".toml", ".ini"}:
        lo, hi = max(a, i - 2), min(b, i + 2)
        for j in range(i, a - 1, -1):
            if "=" in rows[j - 1]:
                lo = min(lo, j)
                value = rows[j - 1].split("=", 1)[1].strip()
                if value.startswith("[") and "]" not in value:
                    hi = max(hi, next((k for k in range(i, b + 1) if "]" in rows[k - 1]), b))
                break
        return lo, hi
    lo, hi = max(a, i - 4), min(b, i + 5)
    if ext in {".md", ".markdown"}:
        return lo, hi
    for j in range(i, max(a - 1, i - 22), -1):
        line = rows[j - 1]
        if _BRANCH.search(line.strip()):
            lo = min(lo, j)
            indent = len(line) - len(line.lstrip())
            for k in range(i + 1, min(b, i + 20) + 1):
                tail = rows[k - 1]
                if tail.strip() and len(tail) - len(tail.lstrip()) <= indent:
                    hi = max(hi, k)
                    break
            break
    return lo, hi


def _focus(rows, hits, items, ext):
    spans = []
    owners = [None] * (len(rows) + 1)
    for a, b, name in sorted(items, key=lambda t: t[1] - t[0], reverse=True):
        owners[a : b + 1] = [(a, b, name)] * (b - a + 1)
    inspected = set()
    for i, terms in hits.items():
        if not owners[i]:
            spans.append(_context(rows, i, 1, len(rows), ext))
            continue
        a, b, name = owners[i]
        # A named item alone asks for its body. A second, more specific anchor
        # in the same body allows just the header and the matching branches.
        head = name.lower() in terms or (not name and i == a)
        if head and owners[i] in inspected:
            head = False
        elif head:
            inspected.add(owners[i])
        if b - a < 14 or (head and not any(a < j <= b and hits[j] - terms for j in hits)):
            spans.append((a, b))
        else:
            end = a
            if name:
                while end < i and rows[end - 1].lstrip().startswith(("#", "///", "//!", "@")):
                    end += 1
                end = min(end + 2, b)
            spans.append((a, end))
            spans.append(_context(rows, i, a, b, ext))
    return route._merge(spans, len(rows))


def _explicit_lines(goal, files):
    return (
        route._LINES.search(goal)
        or route._ZH_LINES.search(goal)
        or any(re.search(re.escape(PurePath(p).name) + r":\d+", goal) for p in files)
    )


def select(goal: str, files: dict[str, str]) -> dict[str, list[tuple[int, int]]]:
    baseline = route.select(goal, files)
    if _explicit_lines(goal, files):
        return baseline
    lines = {p: route.physical_lines(src) for p, src in files.items()}
    blocks = {p: list(route._blocks(p, rows)) for p, rows in lines.items()}
    selected = {p: [] for p in files}
    for p, rows in lines.items():
        hits = _hits(goal, files, rows, blocks[p])
        if hits:
            selected[p] = (
                baseline[p]
                if len(rows) <= 12
                else _focus(rows, hits, blocks[p], PurePath(p).suffix.lower())
            )

    # An unanchored second file can still contain a called helper or its constants.
    current = selected.copy()
    for _ in range(2):
        refs = {
            ref
            for p, spans in current.items()
            for a, b in spans
            for ref in _references("\n".join(lines[p][a - 1 : b]))
        }
        current = {}
        for p, items in blocks.items():
            extra = [
                (a, b)
                for a, b, name in items
                if name in refs and not any(lo <= a <= hi for lo, hi in selected[p])
            ]
            if extra:
                current[p] = extra
                if not selected[p] and baseline[p] != [(1, len(lines[p]))]:
                    selected[p] = baseline[p]
                selected[p] = route._merge(selected[p] + extra, len(lines[p]))
    return {
        p: spans if spans and len(lines[p]) > 12 else baseline[p] for p, spans in selected.items()
    }


def guarded(goal, files):
    """Keep complete functions explicitly named by the requester.

    This protects distant branches and assertions when keyword matches are
    concentrated near a signature. A named type alone need not include every
    method in its implementation. Absolute line references keep their usual view.
    """
    local = select(goal, files)
    prior = route.select(goal, files)
    for path, text in files.items():
        lines = route.physical_lines(text)
        spans = []
        for a, b, name in route._blocks(path, lines):
            if not name or not re.search(
                r"(?<![A-Za-z_0-9])" + re.escape(name) + r"(?![A-Za-z_0-9])", goal
            ):
                continue
            if any(
                re.search(r"\b(?:fn|def|function)\s+" + re.escape(name) + r"\b", row)
                for row in lines[a - 1 : b]
            ):
                spans.append((a, b))
        tight = route._merge(local[path] + spans, len(lines))
        wide = route._merge(prior[path] + spans, len(lines))

        def cost(pairs, lines=lines):
            return sum(sum(len(line) + 1 for line in lines[lo - 1 : hi]) + 40 for lo, hi in pairs)

        local[path] = tight if cost(tight) < cost(wide) else wide
    return local


def adaptive(goal, files):
    """Narrow only unambiguous, localized reads. Keep multi-file context."""
    if len(files) != 1:
        return route.select(goal, files)
    path, text = next(iter(files.items()))
    lines = route.physical_lines(text)
    declarations = {
        name
        for a, b, name in route._blocks(path, lines)
        if name and re.search(r"(?<![A-Za-z_0-9])" + re.escape(name) + r"(?![A-Za-z_0-9])", goal)
    }
    is_test = "tests" in PurePath(path).parts or PurePath(path).stem.startswith("test_")
    if is_test and not declarations:
        return {path: [(1, len(lines))] if lines else []}
    if declarations:
        return guarded(goal, files)
    return route.select(goal, files)


def _named(name, goal):
    if not name or not re.search(
        r"(?<![a-zA-Z_0-9])" + re.escape(name) + r"(?![a-zA-Z_0-9])", goal
    ):
        return False
    return (
        "_" in name.strip("_")
        or bool(re.search(r"[a-z][A-Z]", name))
        or bool(re.search(r"(?<![a-zA-Z_0-9])" + re.escape(name) + r"\s*\(", goal))
        or any(m[2].strip() == name for m in route._QUOTE.finditer(goal))
    )


def symbol(goal, files):
    """Prefer explicitly named functions. Keep small direct callees and local constants.

    Common words in an output schema can occur throughout a file. They are poor
    locators when the request already gives a distinctive declaration name.
    The caller must still allow a follow-up read for omitted definitions.
    """
    if len(files) != 1 or _explicit_lines(goal, files):
        return adaptive(goal, files)
    path, text = next(iter(files.items()))
    if PurePath(path).suffix.lower() not in (".rs", ".py", ".sh", ".bash"):
        return adaptive(goal, files)
    rows = route.physical_lines(text)
    blocks = list(route._blocks(path, rows))
    question = re.sub(r'\{\s*"[^"\n]*"\s*:[^{}]*\}', " ", goal.replace(path, " "))
    # Require a specific anchor, then retain other explicitly mentioned
    # definitions too. A second short function name may hold half the answer.
    explicit = []
    for a, b, name in blocks:
        if not name or not re.search(
            r"(?<![a-zA-Z_0-9])" + re.escape(name) + r"(?![a-zA-Z_0-9])", question
        ):
            continue
        declaration = re.compile(
            r"(?:\b(?:fn|def|function)\s+"
            + re.escape(name)
            + r"\b|^\s*"
            + re.escape(name)
            + r"\s*\(\s*\)\s*\{)"
        )
        if any(declaration.search(row) for row in rows[a - 1 : b]):
            explicit.append((a, b, name))
    names = {n for _, _, n in explicit}
    if (
        not any(_named(n, question) for n in names)
        or len(names) != len(explicit)
        or len(explicit) > 3
    ):
        return adaptive(goal, files)
    primary = [(a, b) for a, b, _ in explicit]
    code = "\n".join("\n".join(rows[a - 1 : b]) for a, b in primary)
    refs = set(_references(code))
    include = list(primary)
    for a, b, name in blocks:
        if name not in refs or name in names or b - a >= 40:
            continue
        if sum(len(line) for line in rows[a - 1 : b]) <= 2400:
            include.append((a, b))
    spans = route._merge(include, len(rows))
    if sum(b - a + 1 for a, b in spans) > 200:
        return adaptive(goal, files)
    return {path: spans}
