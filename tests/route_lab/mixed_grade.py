"""Grade JSON receipt questions using only the evidence shown by each action."""

import json
import re

ARRAYS = {"/symbols", "/lines", "/headings", "/runs"}
INVALID = (KeyError, IndexError, ValueError, TypeError, RecursionError, OverflowError)


def _check(ok):
    if not ok:
        raise ValueError("invalid evidence")


def _same(a, b):
    """JSON equality with recursive type checks, including booleans vs numbers."""
    if type(a) is not type(b):
        return False
    if type(a) is dict:
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if type(a) is list:
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def _unique(pairs):
    obj = dict(pairs)
    _check(len(obj) == len(pairs))
    return obj


def _lookup(obj, ptr):
    _check(type(ptr) is str)
    if not ptr:
        return obj
    _check(ptr.startswith("/") and not re.search(r"~(?![01])", ptr))
    for token in ptr[1:].split("/"):
        k = token.replace("~1", "/").replace("~0", "~")
        if type(obj) is list:
            _check(re.fullmatch(r"0|[1-9][0-9]*", k))
            obj = obj[int(k)]
        else:
            _check(type(obj) is dict)
            obj = obj[k]
    return obj


def _scalar(x):
    return type(x) in (str, bool, int, float, type(None))


def _child(prefix, k):
    return prefix + "/" + str(k).replace("~", "~0").replace("/", "~1")


def _size(obj):
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode())


def _check_view(doc, ev):
    """Reconstruct the two CLI scalar views, including their omission markers."""
    sample = ev["route"] == "sample"
    fields, omitted, tails = {}, [], []
    todo = [("", doc, 0)]
    seen = 0
    while todo:
        path, value, depth = todo.pop()
        seen += 1
        if type(value) is dict and depth < (3 if sample else 1):
            _check(len(value) <= 16)
            for k, v in value.items():
                _check(len(k.encode()) <= 128 and not re.search(r"[\x00-\x1f\x7f-\x9f]", k))
                todo.append((_child(path, k), v, depth + 1))
        elif sample and type(value) is list and depth < 3:
            todo.extend((_child(path, i), x, depth + 1) for i, x in enumerate(value[:2]))
            if len(value) > 2:
                tails.append(path)
        elif not _scalar(value) or _size(value) > 128:
            _check(sample or not _scalar(value))
            omitted.append(path)
        else:
            fields[path] = value
    expected = dict(complete=True, route=ev["route"], fields=fields)
    if sample:
        _check(seen <= 48)
        expected.update(
            scope="sampled_scalars", skipped=sorted(omitted), partial_arrays=sorted(tails)
        )
    else:
        expected.update(scope="top_level_scalars", containers=sorted(omitted))
    _check(_same(ev, expected) and _size(ev) <= (1024 if sample else 512))


def _check_items(doc, ev):
    root, n, pos = ev["array"], ev["length"], ev["positions"]
    _check(set(ev) == {"complete", "route", "array", "length", "positions", "fields"})
    _check(root in ARRAYS and type(n) is int and type(pos) is dict)
    rows = _lookup(doc, root)
    _check(type(rows) is list and n == len(rows) and n > 0)
    _check(set(pos) in ({"first"}, {"last"}, {"first", "last"}, {"index"}))
    _check(all(type(i) is int and 0 <= i < n for i in pos.values()))
    _check(pos.get("first", 0) == 0 and pos.get("last", n - 1) == n - 1)
    _check(set(ev["fields"]) == {f"{root}/{i}" for i in pos.values()})
    _check(all(type(rows[i]) is dict for i in pos.values()))
    return root


def _check_projection(doc, ev, call):
    fused = ev["route"] == "fused"
    fields = ev["fields"]
    _check(set(ev) == {"complete", "route", "fields"} | ({"count"} if fused else set()))
    _check(len(fields) <= 16 and all(len(p.encode()) <= 4096 for p in fields))
    if fused:
        _check(type(ev["count"]) is int and ev["count"] >= 0)
    # Only projected fields can prove values. A filtered count never proves length.
    if call.get("mode") != "--query":
        return
    q = json.loads(call["query"], object_pairs_hook=_unique)
    _check(type(q) is dict and q["op"] == "json" and type(q["fields"]) is list)
    _check(set(q["fields"]) == set(fields) and len(q["fields"]) == len(fields))
    _check(set(q) <= {"op", "fields", "count"} and (q.get("count") is not None) == fused)
    if fused:
        c = q["count"]
        _check(type(c) is dict and set(c) == {"array", "pointer", "equals"})
        rows = _lookup(doc, c["array"])
        _check(type(rows) is list)
        total = 0
        for row in rows:
            try:
                value = _lookup(row, c["pointer"])
            except INVALID:
                continue
            total += _same(value, c["equals"])
        _check(total == ev["count"])


def _visible(doc, raw, call):
    ev = call["result"]
    _check(type(ev) is dict and ev["complete"] is True and call.get("visible", True) is True)
    route = ev["route"]
    if route == "inline":
        _check(set(ev) == {"route", "complete", "text"} and ev["text"] == raw)
        return {""}, None
    fields = ev["fields"]
    _check(type(fields) is dict and fields)
    # Validate the entire action before allowing any part of it to contribute.
    _check(all(_same(_lookup(doc, p), value) for p, value in fields.items()))
    length_for = None
    if route in ("project", "fused"):
        _check_projection(doc, ev, call)
    elif route in ("sample", "overview"):
        _check_view(doc, ev)
    elif route == "receipt_metadata":
        _check(set(ev) == {"complete", "route", "fields"})
        _check(all(p.count("/") == 1 and _scalar(v) for p, v in fields.items()))
    elif route == "receipt_items":
        length_for = _check_items(doc, ev)
    elif route == "receipt_window":
        _check(set(ev) == {"route", "scope", "complete", "array", "length", "fields"})
        _check(ev["scope"] == "selected_rows" and _size(ev) <= 1024)
        root, n = ev["array"], ev["length"]
        _check(root in ARRAYS and type(n) is int and n > 0)
        rows = _lookup(doc, root)
        _check(type(rows) is list and len(rows) == n)
        indices = {0, n - 1}
        if n % 2:
            indices.add(n // 2)
        allowed = {f"{root}/{i}" for i in indices}
        _check(all((p.count("/") == 1 and _scalar(v)) or p in allowed for p, v in fields.items()))
        length_for = root
    else:
        raise ValueError("unsupported route")
    return set(fields), length_for


def evidence(item, actions):
    try:
        raw, required, needs_last = item["raw"], item["proof"], item["requires_last"]
        doc = json.loads(raw, object_pairs_hook=_unique)
        _check(
            type(doc) is dict and type(required) is list and required and type(needs_last) is bool
        )
        _check(all(_scalar(_lookup(doc, p)) for p in required))
        roots = {"/" + p.split("/")[1] for p in required if p.count("/") > 1}
        _check(roots <= ARRAYS and len(roots) <= 1)
        if needs_last:
            _check(len(roots) == 1)
            (root,) = roots
            rows = _lookup(doc, root)
            _check(type(rows) is list and rows)
            last = f"{root}/{len(rows) - 1}"
            _check(any(p == last or p.startswith(last + "/") for p in required))
    except INVALID:
        return False
    shown, lengths = set(), set()
    for action in actions:
        try:
            fields, length_for = _visible(doc, raw, action)
        except INVALID:
            continue
        shown.update(fields)
        if length_for:
            lengths.add(length_for)
    if needs_last and not ({root, ""} & shown or root in lengths):
        return False
    return all(any(p == f or p.startswith(f + "/") for f in shown) for p in required)


def grade(item, row):
    proof = evidence(item, row["actions"])
    correct = type(row["answer"]) is dict and _same(row["answer"], item["expected"])
    passed = correct and proof
    bare = bool(row["turns"]) and all(
        t.get("unwrapped") is False and t.get("object", True) is True for t in row["turns"]
    )
    return dict(proof=proof, correct=correct, passed=passed, strict_passed=passed and bare)
