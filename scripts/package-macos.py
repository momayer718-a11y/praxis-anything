#!/usr/bin/env python3
"""Build a local, ad-hoc-signed standalone macOS tar.gz; never installs it."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ARCH_TARGETS = {"arm64": "aarch64-apple-darwin", "x86_64": "x86_64-apple-darwin"}
# Expand only when a reviewed local compile input is added.
SOURCES = {"src/bin/praxis-next.rs", *(
    f"src/{name}.rs" for name in """artifact atomic batch bounded_text client_config
    compact content_digest contract doctor document document_markdown first_match jsonl lib mcp
    outline process readiness route sessions shell_hook slice spill stats text_search""".split()
)}


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def dep_words(part):
    if re.search(r"\\(?! )", part):
        raise ValueError("unsupported Cargo dep-info escape")
    return [m.replace(r"\ ", " ") for m in re.findall(r"(?:\\ |[^ \\])+", part)]


def source_inventory(root, binary):
    rule = binary.with_suffix(".d").read_text(encoding="utf-8").removesuffix("\n")
    target, separator, inputs = rule.partition(": ")
    if not separator or any(ord(c) < 32 for c in rule) or dep_words(target) != [str(binary)]:
        raise ValueError("unrecognized Cargo dep-info rule for the requested binary")
    observed = set()
    for word in dep_words(inputs):
        path = root / word
        if path != path.resolve(strict=True) or not path.is_file():
            raise ValueError(f"not a canonical regular input: {word}")
        observed.add(path.relative_to(root).as_posix())
    if observed != SOURCES:
        raise ValueError(f"local inputs changed: added={sorted(observed - SOURCES)} "
                         f"removed={sorted(SOURCES - observed)}")
    return {name: sha256(root / name) for name in sorted(observed)}


def run(*command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def capture(*command, **kwargs):
    return run(*command, stdout=subprocess.PIPE, text=True, **kwargs).stdout.strip()


def package(output, arch):
    rust_target = ARCH_TARGETS[arch]
    if output.suffixes[-2:] != [".tar", ".gz"]:
        raise ValueError("output must end in .tar.gz")
    if os.path.lexists(output):
        raise FileExistsError(f"output already exists: {output}")
    env = {**os.environ, "CARGO_PROFILE_RELEASE_STRIP": "none"}
    # A fresh target avoids reusing a binary built for another package or flags.
    with tempfile.TemporaryDirectory(prefix=".praxis-package-", dir=output.parent) as work:
        work = Path(work).resolve()
        target_dir = work / "target"
        cargo_opts = {"cwd": ROOT, "env": env}
        manifest_files = ("Cargo.toml", "Cargo.lock")
        local_metadata = {name: sha256(ROOT / name) for name in manifest_files}
        expected_inputs = {name: sha256(ROOT / name) for name in SOURCES}
        run("cargo", "build", "--locked", "--release", "--bin", "praxis-next",
            "--target", rust_target, "--target-dir", target_dir, **cargo_opts)
        source = target_dir / rust_target / "release/praxis-next"
        inputs = source_inventory(ROOT, source)
        if inputs != expected_inputs:
            raise ValueError("local sources changed during build")
        metadata = json.loads(capture("cargo", "metadata", "--locked", "--format-version", "1",
                                      "--filter-platform", rust_target, **cargo_opts))
        root_id = metadata["resolve"]["root"]
        packages = {item["id"]: item for item in metadata["packages"]}
        nodes = {item["id"]: item for item in metadata["resolve"]["nodes"]}
        local = packages[root_id]
        if local["name"] != "praxis-agent" or Path(local["manifest_path"]) != ROOT / "Cargo.toml":
            raise ValueError("Cargo metadata does not resolve to the standalone project")
        pending = [root_id]
        seen = set()
        declarations = []
        while pending:
            package_id = pending.pop()
            if package_id in seen:
                continue
            seen.add(package_id)
            item = packages[package_id]
            if package_id != root_id:
                if not (item["source"] or "").startswith("registry+"):
                    raise ValueError(f"non-registry dependency: {item['name']}")
                declarations.append({key: item[key] for key in ("name", "version", "source", "license")})
            pending.extend(dep["pkg"] for dep in nodes[package_id]["deps"]
                           if any(kind["kind"] != "dev" for kind in dep["dep_kinds"]))
        declarations.sort(key=lambda item: (item["name"], item["version"], item["source"]))
        for name, digest in (inputs | local_metadata).items():
            if sha256(ROOT / name) != digest:
                raise ValueError(f"input changed during packaging: {name}")

        stage = work / "praxis-agent"
        stage.mkdir()
        binary = stage / "praxis-next"
        shutil.copyfile(source, binary)
        binary.chmod(0o755)
        if capture("/usr/bin/xcrun", "lipo", "-archs", binary) != arch:
            raise ValueError(f"expected a single {arch} Mach-O slice")
        run("/usr/bin/xcrun", "strip", "-x", binary)
        run("/usr/bin/codesign", "--force", "--sign", "-", binary)
        run("/usr/bin/codesign", "--verify", "--strict", binary)
        run(binary, "--help", stdout=subprocess.DEVNULL)
        receipt = {
            "schema_version": 1, "package": local["name"], "version": local["version"],
            "rust_target": rust_target, "rustc": capture("rustc", "--version"),
            "binary": {"name": binary.name, "sha256": sha256(binary), "bytes": binary.stat().st_size},
            "local_dep_info_sha256": inputs, "cargo_manifest_sha256": local_metadata,
            "dependency_scope": "non-dev Cargo resolve metadata for requested target; not a linked-code or notice inventory",
            "dependency_license_declarations": declarations,
        }
        (stage / "BUILD-RECEIPT.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        archive = work / "artifact.tar.gz"
        run("/usr/bin/tar", "--no-mac-metadata", "-czf", archive, "-C", work, stage.name,
            env={**os.environ, "COPYFILE_DISABLE": "1"})
        digest = sha256(archive)
        # Same parent filesystem; publish a completed archive without replacing
        # an existing file or following a destination symlink, even on a race.
        os.link(archive, output)
        return {"archive": str(output), "sha256": digest, "binary_sha256": receipt["binary"]["sha256"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new .tar.gz path in an existing directory")
    args = parser.parse_args()
    arch = platform.machine()
    if platform.system() != "Darwin" or arch not in ARCH_TARGETS:
        parser.error("requires an arm64 or x86_64 macOS process")
    try:
        output = args.output.absolute()
        result = package(output.parent.resolve(strict=True) / output.name, arch)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"package failed: {exc}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
