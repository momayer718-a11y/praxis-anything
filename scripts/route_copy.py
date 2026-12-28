"""Make answer candidates for a host-approved copy task from visible values.

The host must establish the task contract and authorize every displayed field
before calling this module. No file access or strategy for acquiring more data.
Positions, whole-file grants and projections are controlled by the original host.
"""

import json
import math
import re
from itertools import product

if __package__:
    from . import route_receipt
else:
    import route_receipt

edge = route_receipt.edge
TYPES = {
    "整数": int,
    "integer": int,
    "int": int,
    "字符串": str,
    "string": str,
    "布尔": bool,
    "布尔值": bool,
    "boolean": bool,
    "bool": bool,
}


def layout(goal):
    """The literal type placeholders in the *request*, in their given order."""
    if type(goal) is not str or not 1 <= len(goal) <= 1024 or re.search(r"[\x00-\x1f]", goal):
        return None
    if re.search(r"[\ud800-\udfff]", goal):
        return None
    match = edge.FORMAT.search(goal.rstrip(" 。.?？"))
    if not match or "{" in goal[: match.start()] or "}" in goal[: match.start()]:
        return None
    try:
        if not edge.valid_format(match[1]):
            return None
        fields = {}
        for member in edge.MEMBER.finditer(match[1]):
            key = json.loads(member[1])
            key.encode("utf-8")
            placeholder = member[2]
            if placeholder.startswith('"'):
                placeholder = json.loads(placeholder)
            typ = TYPES.get(placeholder.lower())
            if typ is None or key == "op":
                return None
            fields[key] = typ
        return fields if 1 <= len(fields) <= 3 else None
    except (ValueError, OverflowError, RecursionError):
        return None


def visible(ev, *, allow_empty_diagnostics=True):
    """Map field names to original values and paths without inspecting any question."""
    if type(ev) is not dict or ev.get("complete") is not True:
        return None
    route = ev.get("route")
    if route not in ("inline", "receipt_metadata", "receipt_items", "receipt_window"):
        return None
    if route == "inline":
        text = ev.get("text")
        if not isinstance(text, str) or len(text.encode()) > 4096:
            return None
        doc = json.loads(
            text,
            object_pairs_hook=edge.unique_pairs,
            parse_constant=edge.invalid_number,
            parse_float=edge.invalid_number,
        )
        name = edge.receipt_array(doc, len(text.encode()), "")
        if not name:
            return None
        omitted = {name}
        if allow_empty_diagnostics is True and name == "symbols" and doc.get("diagnostics") == []:
            omitted.add("diagnostics")
        if set(doc) - omitted - route_receipt.META:
            return None
        root, n = "/" + name, len(doc[name])
        original = {"/" + k: v for k, v in doc.items() if k not in omitted}
        original.update({f"{root}/{i}": v for i, v in enumerate(doc[name])})
    else:
        root, n, original = ev.get("array"), ev.get("length"), ev.get("fields")
    if type(original) is not dict or not original:
        return None
    if route == "receipt_window" and ev.get("scope") != "selected_rows":
        return None
    if route != "receipt_metadata":
        if type(root) is not str or root not in {"/" + k for k in edge.ARRAYS}:
            return None
        if type(n) is not int or n < 1:
            return None
    if route == "receipt_items":
        pos = ev.get("positions")
        if type(pos) is not dict or set(pos) not in (
            {"first"},
            {"last"},
            {"first", "last"},
            {"index"},
        ):
            return None
        if pos.get("first", 0) != 0 or pos.get("last", n - 1) != n - 1:
            return None
        if not all(type(i) is int and 0 <= i < n for i in pos.values()):
            return None
        if set(original) != {f"{root}/{i}" for i in pos.values()}:
            return None
    fields, paths, locations = {}, {}, []
    for path, value in original.items():
        if type(path) is not str or not path.startswith("/"):
            return None
        if path[1:] in route_receipt.META and route != "receipt_items":
            if value is not None and type(value) not in (str, int, bool):
                return None
            fields[path[1:]] = value
            paths[path[1:]] = path
            continue
        if route == "receipt_metadata" or not path.startswith(root + "/"):
            return None
        index = path[len(root) + 1 :]
        if not re.fullmatch(r"[0-9]{1,9}", index):
            return None
        i = int(index)
        if not 0 <= i < n or index != str(i):
            return None
        if route == "receipt_window" and i not in (0, n - 1) and 2 * i + 1 != n:
            return None
        shape = edge.ARRAYS[root[1:]]
        if type(value) is not dict or set(value) != set(shape):
            return None
        label = (
            "first"
            if i == 0
            else "last"
            if i == n - 1
            else ("middle" if 2 * i + 1 == n else "item" + str(i + 1))
        )
        locations.append(f"{label}={i + 1}")
        prefix = "" if route == "receipt_items" and len(original) == 1 else label + "."
        for field, scalar in value.items():
            if type(scalar) is not shape[field] or (type(scalar) is int and scalar < 1):
                return None
            fields[prefix + field] = scalar
            paths[prefix + field] = path + "/" + field
    if any(
        type(value) is str and re.search(r"[\ud800-\udfff]", value) for value in fields.values()
    ):
        return None
    if route == "receipt_metadata":
        return "顶层", fields, paths
    return f"{root[1:]} 共{n}项，所列序号 " + ", ".join(locations), fields, paths


def variants(goal, ev, *, approved_copy=False, references=False, allow_empty_diagnostics=True):
    """All compatible assignments, with repetition, plus an explicit abstention."""
    if approved_copy is not True:
        return None
    try:
        types, view = layout(goal), visible(ev, allow_empty_diagnostics=allow_empty_diagnostics)
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return None
    if not types or not view:
        return None
    label, fields, paths = view
    values = [tuple(k for k, v in fields.items() if type(v) is t) for t in types.values()]
    if not 0 < math.prod(map(len, values)) <= 255:
        return None
    choices = [{}]
    for picked in product(*values):
        assigned = dict(zip(types, picked, strict=True))
        choices.append(assigned if references else resolve(assigned, fields))
    return label, fields, paths, choices


def guarded(goal, ev, *, approved_copy=False):
    """Use the literal menu only when it preserves a multi-field reader's options.

    A selected window may omit the requested row. Multiple requested fields
    may also belong to different rows. Keep the general reader and its follow-up
    for these queries. No answer key, model identity or dataset label is needed.
    """
    if approved_copy is not True or type(ev) is not dict:
        return None
    fields = layout(goal)
    if not fields or (ev.get("route") == "receipt_window" and len(fields) > 1):
        return None
    return variants(goal, ev, approved_copy=True)


def resolve(assigned, fields):
    return {k: fields[source] for k, source in assigned.items()}
