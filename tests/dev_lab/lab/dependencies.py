"""Build the pinned Rust dependencies offline. Never compile candidate changes here."""

import argparse
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from isolated import REVISION, git


def collect(log, output):
    libs = {"serde", "serde_core", "serde_json", "serde_derive", "itoa", "memchr", "zmij", "libc"}
    files = {dep: set() for dep in libs}
    for line in log.splitlines():
        item = json.loads(line)
        dep = item.get("target", {}).get("name")
        if item.get("reason") != "compiler-artifact" or dep not in libs:
            continue
        if dep == "serde_json" and "raw_value" not in item["features"]:
            continue
        for name in item["filenames"]:
            if name.endswith((".rlib", ".dylib")):
                files[dep].add(Path(name))
    for dep, paths in files.items():
        if not paths or (len(paths) != 1 and dep not in ("memchr", "serde_core")):
            raise ValueError("unexpected artifacts for " + dep)
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    for paths in files.values():
        for source in sorted(paths):
            shutil.copyfile(source, output / source.name)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument(
        "--output", type=Path, required=True, help="New, private directory outside the repository"
    )
    args = p.parse_args()
    if args.output.exists():
        raise ValueError("choose a new output folder")
    with TemporaryDirectory(prefix="praxis-cargo-") as folder:
        root = Path(folder)
        snapshot = git(
            args.repo, "archive", "--format=tar", REVISION, "Cargo.toml", "Cargo.lock", "src"
        )
        with tarfile.open(fileobj=BytesIO(snapshot)) as archive:
            for entry in archive:
                if entry.isdir():
                    continue
                dest = root / entry.name
                if not entry.isfile() or not dest.resolve().is_relative_to(root.resolve()):
                    raise ValueError("invalid source archive")
                dest.parent.mkdir(exist_ok=True, parents=True)
                with archive.extractfile(entry) as content:
                    dest.write_bytes(content.read())
        cmd = [
            "cargo",
            "build",
            "--locked",
            "--offline",
            "--lib",
            "--message-format=json",
            "--target-dir",
            str(root / "build"),
        ]
        build = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
        if build.returncode:
            raise SystemExit(build.stderr[-1200:] + "\n" + build.stdout[-1000:])
        collect(build.stdout, args.output)


if __name__ == "__main__":
    main()
