"""Fingerprint the eight analysis artifacts irrespective of JSON key order or indentation."""
import argparse
from hashlib import sha256
import json
from pathlib import Path


NAMES = (
    "combined",
    "continued",
    "review-costs",
    "fallback-costs",
    "gate-metrics",
    "prospective",
    "boundary",
    "paired-costs",
)


def fingerprint(folder):
    result = {}
    for name in NAMES:
        path = folder / (name + ".json")
        data = json.loads(path.read_text(encoding="utf-8"))
        raw = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
        result[path.name] = sha256(raw.encode("ascii")).hexdigest()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Directory of reconstructed results")
    parser.add_argument("--verify", type=Path, help="File of expected result hashes")
    args = parser.parse_args()
    result = fingerprint(args.folder)
    if args.verify is None:
        print(json.dumps(result, sort_keys=True, indent=2))
        return
    expected = json.loads(args.verify.read_text(encoding="utf-8"))
    if result != expected:
        names = set(result) | set(expected)
        changed = [k for k in sorted(names) if expected.get(k) != result.get(k)]
        raise SystemExit("Analysis differs in " + ", ".join(changed))
    print("All eight analysis results match the release.")


if __name__ == "__main__":
    main()
