"""Exercise an isolated native macOS selector with two signed local packages."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/select-macos.py"


def exercise(prefix, packages):
    def run(*args, ok=True):
        command = [sys.executable, "-B", SCRIPT, "--prefix", prefix, *args]
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        if ok:
            result.check_returncode()
            return json.loads(result.stdout)
        return result

    def select(index, expected, ok=True):
        archive, checksum = packages[index]
        return run("select", archive, "--archive-sha256", checksum, "--expect", expected, ok=ok)

    def check_selected(expected):
        assert run("status")["selected"] == expected
        path = prefix / "praxis-next"
        assert path.readlink() == Path(f"praxis-next-{expected}")
        result = subprocess.check_output([path, "run", "printf 'selected'"], cwd=prefix)
        assert result == b"selected", result

    assert run("status")["selected"] is None
    # Two cooperating writers using one expectation must have exactly one winner.
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(select, index, "none", False) for index in range(2)]
        results = [future.result() for future in pending]
    assert sorted(r.returncode for r in results) == [0, 1], [r.stderr for r in results]
    index = next(i for i, r in enumerate(results) if r.returncode == 0)
    stale = results[1 - index]
    assert "selector changed" in stale.stderr, stale.stderr
    first = json.loads(results[index].stdout)["selected"]
    check_selected(first)
    second = select(1 - index, first)["selected"]
    assert second != first, "fixtures must contain different executables"
    check_selected(second)
    bad = run("rollback", first, "--expect", first, ok=False)
    assert bad.returncode == 1 and "selector changed" in bad.stderr
    check_selected(second)
    assert run("rollback", first, "--expect", second)["selected"] == first
    check_selected(first)
    assert run("clear", "--expect", first)["selected"] is None
    assert run("status")["selected"] is None
    assert sorted(p.name for p in prefix.iterdir()) == sorted(f"praxis-next-{d}" for d in (first, second))
    print(json.dumps({"passed": True, "concurrent_same_expectation": "one winner", "first": first,
                      "upgrade": second, "rollback": first, "cleared": True, "retained_binaries": 2}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package_a", type=Path)
    parser.add_argument("sha256_a")
    parser.add_argument("package_b", type=Path)
    parser.add_argument("sha256_b")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="praxis-select-lifecycle-") as temp:
        exercise(Path(temp).resolve(), [(args.package_a.resolve(), args.sha256_a),
                                        (args.package_b.resolve(), args.sha256_b)])


if __name__ == "__main__":
    main()
