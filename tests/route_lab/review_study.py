"""Answer real adjacent-commit questions. Live GPT calls require --codex and --out."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import astra_session
import review_cases
from fixtures import compact
from review_reader import ReviewReader
from snapshot_bank import git_read
from source_study import MODEL, coverage, metrics, schedule
from transcript import fingerprint


def load(repo, bank="review"):
    fresh = bank == "unseen"
    work = review_cases.tasks(repo, fresh=True) if fresh else review_cases.tasks(repo)
    n = 6 if fresh else 9
    assert len(work) == len({q["path"] for q in work}) == len({q["kind"] for q in work}) == n
    cache = {}
    for q in work:
        files = {}
        for side in ("before", "after"):
            blob = git_read(repo, "cat-file", "blob", q[side] + ":" + q["path"])
            files[side] = blob.decode("utf-8")
        q["proof"] = [
            {"path": p["side"], "line": p["line"], "quote": p["quote"]} for p in q["proof"]
        ]
        cache[q["kind"]] = files
    return work, cache


def collect(reader, prompt, item, files, trace):
    return dict(
        calls=reader.calls,
        files=fingerprint(files),
        prompt=fingerprint([prompt, reader.tools]),
        **metrics(item, files, reader.calls, trace),
    )


def trial(opts, work, by_kind, base, saved, log):
    joined = opts.bank != "review"
    for j, (item, arm) in enumerate(schedule(work, opts.order)):
        if joined and arm == "task":
            arm = "joined"
        key = [opts.bank, opts.order, item["kind"], arm]
        root = base / str(j)
        root.mkdir()
        files = by_kind[item["kind"]]
        for name, text in files.items():
            (root / name).write_bytes(text.encode("utf-8"))
        goal = item["goal"] + "\nPublic repository path: " + item["path"]
        now = datetime.now(UTC).isoformat()
        start = perf_counter()
        reader = ReviewReader(opts.binary, root, goal, files, allow_joined=joined)
        prompt = reader.begin(arm)
        if j < len(saved):
            row = saved[j]
            assert row["key"] == key
            for c in row["calls"]:
                if c["origin"] == "model":
                    reader.tool(c["name"], c["args"])
            actual = collect(reader, prompt, item, files, row["trace"])
            assert fingerprint(actual) == fingerprint({k: row[k] for k in actual})
            assert row["wall_ms"] + 0.01 >= row["trace"]["session_ms"] > 0
        elif log:
            trace = astra_session.run(opts.codex, prompt, reader.tools, reader.tool, model=MODEL)
            row = {
                "key": key,
                "utc": now,
                "trace": trace,
                "wall_ms": round(1000 * (perf_counter() - start), 3),
            }
            try:
                row.update(collect(reader, prompt, item, files, trace))
            except Exception:
                with opts.out.with_suffix(f".{j}.error.json").open("x") as f:
                    print(compact(row), file=f)
                raise
            print(compact(row), file=log, flush=True)
            print(
                j + 1,
                arm,
                row["strict_passed"],
                row["correct"],
                row["proof"],
                row["tokens"],
                round(row["wall_ms"]),
                row["followups"],
                flush=True,
            )
        elif opts.replay:
            raise ValueError("missing review session")
        elif arm == "model":
            for mode in ("changes", "both", "before", "after"):
                assert reader.tool("read_versions", {"view": mode})[0]
            assert not coverage(item, files, reader.calls)
        else:
            if arm in ("whole", "joined"):
                assert not coverage(item, files, reader.calls)
            manual = ReviewReader(opts.binary, root, goal, files, allow_joined=joined)
            assert manual.tool("read_versions", reader.calls[0]["args"])[0]
            assert reader.calls == [dict(manual.calls[0], origin="prefetch")]
        assert all((root / name).read_bytes() == text.encode() for name, text in files.items())
    assert len(saved) <= j + 1 == 3 * len(work)
    print("checked", j + 1, "sessions for", len(work), "version comparisons")


def read(path):
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", type=Path, required=True)
    ap.add_argument("--bank", choices=("review", "recheck", "unseen"), default="review")
    ap.add_argument("--binary", type=Path, required=True)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--replay", nargs="+", type=Path)
    mode.add_argument("--codex", type=Path, help="start live ephemeral Codex sessions")
    ap.add_argument("--order", choices=(1, 2, 3), type=int, default=1)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--resume", action="store_true")
    opts = ap.parse_args()
    if not __debug__ or bool(opts.codex) != bool(opts.out) or (opts.resume and not opts.out):
        ap.error("use assertions and supply --codex and --out together for live sessions")
    opts.binary = opts.binary.resolve(strict=True)
    work, files = load(opts.repo, opts.bank)
    if opts.replay:
        for path in opts.replay:
            saved = read(path)
            opts.order = saved[0]["key"][1]
            with TemporaryDirectory() as tmp:
                trial(opts, work, files, Path(tmp).resolve(), saved, None)
    else:
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            if opts.codex:
                opts.codex = opts.codex.resolve(strict=True)
                saved = read(opts.out) if opts.resume else []
                with opts.out.open("a" if opts.resume else "x", encoding="utf-8") as log:
                    trial(opts, work, files, root, saved, log)
            else:
                trial(opts, work, files, root, [], None)


if __name__ == "__main__":
    main()
