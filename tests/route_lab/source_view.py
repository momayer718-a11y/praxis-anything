"""In-memory read tools, scoped to an immutable set of approved UTF-8 files."""

import json
import sys
from pathlib import Path

from transcript import fingerprint

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import route_versions
from route_source import automatic, physical_lines, prepare, render, select
from route_symbols import adaptive as select_adaptive
from route_symbols import symbol as select_symbol

__all__ = [
    "ARMS",
    "LIMIT",
    "Reader",
    "physical_lines",
    "prepare",
    "route_versions",
    "select_adaptive",
    "select_symbol",
]

ARMS = ("model", "whole", "task")
LIMIT = 4


def emitted(goal, names, view):
    return (
        goal
        + "\n\nRead-only public snapshot. Files in scope: "
        + json.dumps(list(names), ensure_ascii=False)
        + ". Use only evidence from the supplied source or read_source. "
        "An attached view counts as one of four reads. Ranges are inclusive. "
        "Read more if the evidence is incomplete. Only return the requested JSON."
        + ("\n\n" + view if view else "")
    )


def schema(names):
    return [
        {
            "type": "function",
            "name": "read_source",
            "description": (
                "Read the approved snapshot. view=task selects likely relevant sections for "
                "the question, whole returns complete files, find shows literal matches with "
                "10 lines of context, and range uses inclusive 1-based start and end. "
                "Default scope is all listed files. Pass path to limit to a single file."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "view": {"type": "string", "enum": ["task", "whole", "find", "range"]},
                    "path": {"type": "string", "enum": list(names)},
                    "literal": {"type": "string"},
                    "start": {"type": "integer"},
                    "end": {"type": "integer"},
                },
                "required": ["view"],
                "additionalProperties": False,
            },
        }
    ]


def spans_for(goal, files, q, *, adaptive=None, symbol=None, auto=False):
    mode = q["view"]
    allowed = {"view", "path"}
    if mode == "find":
        allowed.add("literal")
    if mode == "range":
        allowed.update(("start", "end"))
    if set(q) - allowed:
        raise ValueError("unexpected arguments")
    subset = {q["path"]: files[q["path"]]} if "path" in q else files
    if mode == "auto" and auto:
        return automatic(goal, subset)
    if mode == "symbol" and symbol is not None:
        return symbol(goal, subset)
    if mode == "adaptive" and adaptive is not None:
        return adaptive(goal, subset)
    if mode == "task":
        return select(goal, subset)
    result = {}
    for path, text in subset.items():
        rows = physical_lines(text)
        n = len(rows)
        spans = []
        if mode == "whole" and n:
            spans.append((1, n))
        elif mode == "find":
            word = q["literal"]
            if not isinstance(word, str) or not 0 < len(word) <= 256:
                raise ValueError("invalid literal")
            for i, line in enumerate(rows, 1):
                if word in line:
                    lo, hi = max(1, i - 10), min(n, i + 10)
                    if spans and spans[-1][1] + 1 >= lo:
                        lo = spans.pop()[0]
                    spans.append((lo, hi))
        elif mode == "range":
            lo, hi = q["start"], q["end"]
            if type(lo) is not int or type(hi) is not int or not 1 <= lo <= hi:
                raise ValueError("invalid range")
            if lo <= n:
                spans.append((lo, min(hi, n)))
        elif mode != "whole":
            raise ValueError("unknown view")
        result[path] = spans
    return result


class Reader:
    """The answering session can request the same selections the host can make."""

    def __init__(self, goal, files, *, adaptive=None, symbol=None, auto=False):
        self.auto = auto
        self.symbol = symbol
        self.adaptive = adaptive
        self.goal = goal
        self.files = files
        self.calls = []

    def read(self, origin, name, args):
        spans = {}
        ok = False
        if name != "read_source" or type(args) is not dict:
            text = "Unknown request."
        elif len(self.calls) >= LIMIT:
            text = "Read budget exhausted."
        else:
            try:
                spans = spans_for(
                    self.goal,
                    self.files,
                    args,
                    adaptive=self.adaptive,
                    symbol=self.symbol,
                    auto=self.auto,
                )
            except (KeyError, TypeError, ValueError):
                text = "Invalid source request."
            else:
                text = render(self.files, spans)
                ok = True
        self.calls.append(
            {
                "origin": origin,
                "name": name,
                "args": args,
                "spans": spans,
                "ok": ok,
                "evidence": fingerprint(text),
            }
        )
        return ok, text

    def tool(self, name, args):
        return self.read("model", name, args)

    def begin(self, arm):
        allowed = ARMS + (("adaptive",) if self.adaptive else ())
        if self.symbol is not None:
            allowed += ("symbol",)
        if self.auto:
            allowed += ("auto",)
        if arm not in allowed or self.calls:
            raise ValueError("expected a new task and known policy")
        view = ""
        if arm != "model":
            ok, view = self.read("prefetch", "read_source", {"view": arm})
            if not ok:
                raise ValueError("invalid prefetch")
        tools = schema(self.files)
        if self.adaptive is not None:
            tools[0]["inputSchema"]["properties"]["view"]["enum"].append("adaptive")
            tools[0]["description"] += (
                " adaptive narrows reads around named functions while keeping their full bodies."
            )
        if self.symbol is not None:
            tools[0]["inputSchema"]["properties"]["view"]["enum"].append("symbol")
            tools[0]["description"] += (
                " symbol prefers the named functions and short direct dependencies."
            )
        if self.auto:
            tools[0]["inputSchema"]["properties"]["view"]["enum"].append("auto")
            tools[0]["description"] += (
                " auto prefers named definitions and keeps small multi-file scopes intact."
            )
        return emitted(self.goal, self.files, view), tools
