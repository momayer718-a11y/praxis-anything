"""Freeze standalone sources and verify the routing workloads without a model.

Use Python 3.11+ from a full checkout. The destination must be new. Keep the
directory local, including any model replies that are collected later.
"""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import confirmation
import endpoint_inputs
import endpoint_study
import focus_study
import heldout
import receipts
import sample_study
import scale
import transfer


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(binary, output):
    base = Path(__file__).resolve().parents[2]
    output.mkdir(parents=True, mode=0o700)
    opts = SimpleNamespace(
        base=base,
        receipts=output / "receipts",
        folder=output / "transfer",
        heldout=output / "heldout",
    )
    edge = output / "endpoints"
    sizes = output / "scale"
    key = digest(binary)
    for module, destination in (
        (receipts, opts.receipts),
        (transfer, opts.folder),
        (heldout, opts.heldout),
        (endpoint_inputs, edge),
        (scale, sizes),
    ):
        module.freeze(binary, destination)
    jobs = confirmation.workload(opts)
    extra = list(endpoint_inputs.tasks(edge))
    original = {item["sha256"] for item in jobs}
    assert original.isdisjoint(item["sha256"] for item in extra)
    assert len({item["sha256"] for item in jobs if item["block"] > 1}) == 56
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        path = root / "input.json"
        confirmation.precheck(binary, root, jobs)
        transfer.preflight(binary, path, list(transfer.tasks(opts.folder)))
        focus_study.preflight(binary, path, list(focus_study.questions(opts.folder, opts.receipts)))
        sample_study.prepare(binary, root, sizes, opts.folder)
        endpoint_study.preflight(binary, path, extra)
        endpoint_study.preflight(binary, path, list(endpoint_inputs.regression(opts.heldout)))
    assert key == digest(binary)
    files = sorted((base / "scripts").glob("route_*.py")) + sorted(
        Path(__file__).resolve().parent.glob("*.py")
    )
    manifest = dict(
        source=receipts.SOURCE,
        binary=key,
        programs={file.relative_to(base).as_posix(): digest(file) for file in files},
        batches={
            d.name: digest(d / "hashes")
            for d in (opts.receipts, opts.folder, opts.heldout, edge, sizes)
        },
        questions=len(jobs),
        distinct_inputs=len(original),
        tasks=[
            dict(group=x["block"], kind=x["kind"], size=len(x["raw"].encode()), sha256=x["sha256"])
            for x in jobs
        ],
        additional_inputs=len(extra),
    )
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(
        f"Checked {len(jobs)} questions on {len(original)} distinct inputs and {len(extra)} additional inputs."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("verification requires Python assertions")
    prepare(args.binary.resolve(strict=True), args.run.resolve())
