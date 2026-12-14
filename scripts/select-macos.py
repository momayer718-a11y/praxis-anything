#!/usr/bin/env python3
"""Select a verified local Praxis executable in an explicit private directory."""

import argparse
from contextlib import contextmanager
import fcntl
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import tarfile
import tempfile

MAX_ARCHIVE = 32 * 1024 * 1024
MAX_BINARY = 64 * 1024 * 1024
MAX_RECEIPT = 256 * 1024
SELECTOR = "praxis-next"
TARGETS = {"arm64": "aarch64-apple-darwin", "x86_64": "x86_64-apple-darwin"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha_arg(value):
    if not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("expected a lowercase SHA-256 digest")
    return value


def bounded_file(path, limit, *, private_binary=False):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError(f"expected regular file of at most {limit} bytes: {path}")
        if private_binary and (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o500):
            raise ValueError(f"expected owned mode-0500 executable: {path}")
        data = file.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"input exceeded {limit} bytes: {path}")
    return data


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate receipt key: {key}")
        result[key] = value
    return result


def read_package(path, expected, arch):
    archive = bounded_file(path, MAX_ARCHIVE)
    if digest(archive) != sha_arg(expected):
        raise ValueError("archive SHA-256 mismatch")
    caps = {"praxis-agent/praxis-next": MAX_BINARY, "praxis-agent/BUILD-RECEIPT.json": MAX_RECEIPT}
    files = {}
    directory = False
    # Bound decompressed bytes too, including metadata consumed by tarfile
    # before it yields a member. Never extract archive-controlled paths.
    expanded_limit = MAX_BINARY + MAX_RECEIPT + 64 * 1024
    with gzip.GzipFile(fileobj=io.BytesIO(archive)) as stream:
        expanded = stream.read(expanded_limit + 1)
    if len(expanded) > expanded_limit:
        raise ValueError("expanded archive exceeds size limit")
    with tarfile.open(fileobj=io.BytesIO(expanded), mode="r:") as tar:
        for member in tar:
            if member.name == "praxis-agent" and member.isdir() and not directory and member.size == 0:
                directory = True
                continue
            if (member.name not in caps or member.name in files or not member.isreg()
                    or member.issparse() or not 0 < member.size <= caps[member.name]):
                raise ValueError(f"unexpected archive member: {member.name!r}")
            with tar.extractfile(member) as file:
                files[member.name] = file.read()
    if not directory or files.keys() != caps.keys():
        raise ValueError("incomplete Praxis archive")
    binary = files["praxis-agent/praxis-next"]
    receipt = json.loads(files["praxis-agent/BUILD-RECEIPT.json"], object_pairs_hook=unique_object)
    if (not isinstance(receipt, dict) or type(receipt.get("schema_version")) is not int
            or receipt["schema_version"] != 1 or receipt.get("package") != "praxis-agent"
            or receipt.get("rust_target") != TARGETS[arch]):
        raise ValueError("unsupported Praxis receipt or architecture")
    sha = digest(binary)
    expected_binary = {"name": SELECTOR, "bytes": len(binary), "sha256": sha}
    if receipt.get("binary") != expected_binary:
        raise ValueError("binary receipt mismatch")
    return sha, binary


@contextmanager
def locked_prefix(path):
    if not path.is_absolute() or path != path.resolve(strict=True):
        raise ValueError("prefix must be an existing canonical absolute path")
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise ValueError("prefix must be an owned mode-0700 directory")
    # Darwin flock supports locking an open directory; there is no lock file
    # that can be deleted and recreated while a process holds the old lock.
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        actual = os.fstat(fd)
        if (actual.st_dev, actual.st_ino) != (info.st_dev, info.st_ino):
            raise ValueError("prefix changed while opening")
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        os.close(fd)


def executable_name(sha):
    return f"{SELECTOR}-{sha_arg(sha)}"


def current_digest(prefix):
    selector = prefix / SELECTOR
    if not os.path.lexists(selector):
        return None
    if not selector.is_symlink():
        raise ValueError("existing selector is not a symlink")
    target = os.readlink(selector)
    match = re.fullmatch(r"praxis-next-([0-9a-f]{64})", target)
    if not match:
        raise ValueError("selector does not point to a managed relative name")
    return match[1]


def verify_executable(path, sha, arch):
    if digest(bounded_file(path, MAX_BINARY, private_binary=True)) != sha:
        raise ValueError(f"executable SHA-256 mismatch: {path}")
    actual = subprocess.check_output(["/usr/bin/xcrun", "lipo", "-archs", path], text=True).strip()
    if actual != arch:
        raise ValueError(f"expected one {arch} Mach-O slice, got {actual!r}")
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", path], check=True)


def change(prefix, arch, action, *, expected=None, archive=None, archive_sha=None, rollback=None):
    with locked_prefix(prefix):
        current = current_digest(prefix)
        if current is not None:
            verify_executable(prefix / executable_name(current), current, arch)
        if action == "status":
            return {"previous": current, "selected": current}
        if current != expected:
            raise ValueError(f"selector changed: expected {expected or 'none'}, got {current or 'none'}")
        selector = prefix / SELECTOR
        if action == "clear":
            if current is not None:
                selector.unlink()
            return {"previous": current, "selected": None}

        with tempfile.TemporaryDirectory(prefix=".praxis-select-", dir=prefix) as temp:
            work = Path(temp)
            if action == "select":
                sha, data = read_package(archive, archive_sha, arch)
                stored = prefix / executable_name(sha)
                candidate = work / SELECTOR
                with candidate.open("xb") as file:
                    file.write(data)
                    os.fchmod(file.fileno(), 0o500)
                    file.flush()
                    os.fsync(file.fileno())
                verify_executable(candidate, sha, arch)
                try:
                    os.link(candidate, stored, follow_symlinks=False)
                except FileExistsError:
                    verify_executable(stored, sha, arch)
            else:
                sha = sha_arg(rollback)
                verify_executable(prefix / executable_name(sha), sha, arch)
            if current != sha:
                next_link = work / "selected"
                next_link.symlink_to(executable_name(sha))
                os.replace(next_link, selector)
        return {"previous": current, "selected": sha}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", required=True, type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status")
    for name in ("select", "rollback", "clear"):
        command = commands.add_parser(name)
        command.add_argument("--expect", required=True, help="current binary SHA-256 or 'none'")
        if name == "select":
            command.add_argument("archive", type=Path)
            command.add_argument("--archive-sha256", required=True)
        elif name == "rollback":
            command.add_argument("sha256")
    args = parser.parse_args()
    arch = platform.machine()
    if platform.system() != "Darwin" or arch not in TARGETS:
        parser.error("requires an arm64 or x86_64 macOS process")
    try:
        current = getattr(args, "expect", "none")
        result = change(args.prefix, arch, args.action,
                        expected=None if current == "none" else sha_arg(current),
                        archive=getattr(args, "archive", None),
                        archive_sha=getattr(args, "archive_sha256", None),
                        rollback=getattr(args, "sha256", None))
    except (OSError, ValueError, EOFError, RecursionError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"selection failed: {exc}\n")
    print(json.dumps({**result, "path": str(args.prefix / SELECTOR)}))


if __name__ == "__main__":
    main()
