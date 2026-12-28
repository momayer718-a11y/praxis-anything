"""Return a first-read suggestion for authorized source text on standard input."""

import argparse
import json
from pathlib import Path
import re
import sys

import route_development
import route_reproducer


def unique(items):
    obj = {}
    for name, value in items:
        if name in obj:
            raise ValueError("duplicate key")
        obj[name] = value
    return obj


def suggest(request, policy=None):
    if type(request) is not dict or not {"issue", "files"} <= request.keys() <= {
        "issue",
        "files",
        "reproducer",
        "budget",
    }:
        raise ValueError("invalid envelope")
    issue = request["issue"]
    files = request["files"]
    sample = request.get("reproducer", "")
    budget = request.get("budget", 6400)
    if (
        type(issue) is not str
        or not 1 <= len(issue) <= 16384
        or type(sample) is not str
        or len(sample) > 32768
        or type(files) is not dict
        or not 1 <= len(files) <= 128
        or type(budget) is not int
        or not 1 <= budget <= 65536
    ):
        raise ValueError("invalid input")
    # Treat labels only as identifiers. The adapter reads no files.
    size = 0
    for path, text in files.items():
        if (
            type(path) is not str
            or not 0 < len(path) <= 256
            or type(text) is not str
            or not re.fullmatch(r"[a-zA-Z0-9_./-]+\.(?:py|rs)", path)
            or any(component in ("", ".", "..") for component in path.split("/"))
        ):
            raise ValueError("invalid source mapping")
        size += len(text.encode())
    if size > 2_000_000:
        raise ValueError("source limit")
    fallback = {"route": "discover", "blocks": []}
    if any(
        re.search(r"[\x00\x0b\x0c\x1c-\x1e\x85\u2028\u2029]|\r(?!\n)", s) for s in files.values()
    ):
        return fallback
    # The named and reproducer selectors are measured in separate studies.
    result = route_development.select(issue, files, budget)
    if policy is not None:
        import gate

        actions = policy.get("by_feature") if isinstance(policy, dict) else None
        if (
            not isinstance(actions, dict)
            or set(actions) != set(gate.BUCKETS)
            or any(v not in ("prefetch", "discover") for v in actions.values())
        ):
            raise ValueError("invalid calibration")
        if actions[gate.feature(result)] != "prefetch":
            return fallback
    elif not result["blocks"] and sample:
        result = route_reproducer.select(issue, sample, files, budget)
    for block in result["blocks"]:
        text = files[block["path"]]
        rows = text.splitlines(keepends=True)
        left, right = block["first"], block["last"]
        if not 1 <= left <= right <= len(rows) or "".join(rows[left - 1 : right]) != block["text"]:
            return fallback
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, help="Optional named-task calibration file")
    args = parser.parse_args()
    try:
        policy = (
            json.loads(args.policy.read_text(), object_pairs_hook=unique) if args.policy else None
        )
        if args.policy and not isinstance(policy, dict):
            raise ValueError("invalid policy")
        data = sys.stdin.buffer.read(4_000_001)
        if len(data) > 4_000_000:
            raise ValueError("input limit")
        value = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
        result = suggest(value, policy)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, OverflowError, RecursionError):
        print("Expected a bounded UTF-8 request with issue and files.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
