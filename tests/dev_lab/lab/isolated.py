"""Isolate an offline development exercise on macOS. No model has a command tool."""

import hashlib
import io
import json
import os
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from functools import lru_cache
from pathlib import Path

REVISION = "bd8ad63b338ccf1bdb7c854f5ff7f22d5dd235fe"
SANDBOX = Path("/usr/bin/sandbox-exec")
PYTHON = Path(sys.executable).resolve()
APP_PYTHON = PYTHON.parents[1] / "Resources/Python.app/Contents/MacOS/Python"
if APP_PYTHON.is_file():
    PYTHON = APP_PYTHON
HEADER = "tests/route_lab/"
REL = {"scripts", "src", "tests"}
ZERO = "0" * 40


def digest(text):
    return hashlib.sha256(text.encode() if isinstance(text, str) else text).hexdigest()


def obj_digest(value):
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def git(repo, *args, data=b""):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        input=data,
        capture_output=True,
        check=True,
        timeout=20,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""},
    ).stdout


@lru_cache(maxsize=6)
def snapshot(repo, rev):
    if not re.fullmatch("[0-9a-f]{40}", rev):
        raise ValueError("pin the source revision")
    names = []
    for line in git(repo, "ls-tree", "-rz", rev, "--", "scripts", "src", "tests/route_lab").split(
        b"\0"
    ):
        if not line:
            continue
        h, path = line.split(b"\t", 1)
        mode, kind, blob = h.split()
        label = path.decode()
        if (
            kind != b"blob"
            or mode not in (b"100644", b"100755")
            or not label.endswith((".rs", ".py"))
        ):
            continue
        if not re.fullmatch(r"[a-zA-Z0-9_./-]+", label) or any(
            t in label.split("/") for t in (".", "..", "")
        ):
            raise ValueError("unexpected file name")
        names.append((label, blob))
    data = io.BytesIO(
        git(repo, "cat-file", "--batch", data=b"".join(obj + b"\n" for _, obj in names))
    )
    out = {}
    for label, blob in names:
        identifier, kind, size = data.readline().split()
        assert identifier == blob and kind == b"blob" and int(size) < 512 * 1024
        body = data.read(int(size))
        assert data.read(1) == b"\n" and label not in out
        out[label] = body.decode("utf8")
    assert out and not data.read(1)
    return out


def limits():
    resource.setrlimit(resource.RLIMIT_CPU, (20, 21))
    resource.setrlimit(resource.RLIMIT_FSIZE, (48 * 1024 * 1024, 48 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def restricted(args, root, tmp, *, build=False, timeout=30):
    """Use only system runtimes, a disposable source copy and a disposable scratch dir."""
    if sys.platform != "darwin" or not SANDBOX.is_file():
        raise RuntimeError("local macOS sandbox-exec required")
    root, tmp = Path(root).resolve(), Path(tmp).resolve()
    roots = [
        "/usr",
        "/System",
        "/Library/Apple",
        "/private/var/db/timezone",
        "/private/etc",
        "/dev",
        "/opt/homebrew/Cellar",
        "/opt/homebrew/opt",
        "/opt/homebrew/lib",
        str(root),
        str(tmp),
    ]
    rust = []
    if build:
        rust = [
            "/Library/Developer",
            "/Applications/Xcode.app",
            str(Path(args[0]).resolve().parents[1]),
        ]
    # The compiler can invoke the system linker. An executed test has no such permission.
    dirs = " ".join("(subpath " + json.dumps(q) + ")" for q in roots + rust)
    allow = "(literal " + json.dumps(str(Path(args[0]).resolve())) + ")"
    if build:
        allow += " " + " ".join(
            "(subpath " + json.dumps(q) + ")" for q in rust + ["/usr/bin", "/bin"]
        )
    profile = f"""(version 1)
(deny default)
(allow sysctl-read mach-lookup system-socket file-read-metadata)
(allow process-exec {allow})
(allow file-read* file-map-executable (literal "/") {dirs})
(allow file-write* (subpath {json.dumps(str(tmp))}) (literal "/dev/null"))
(deny network*)"""
    if build:
        profile += "\n(allow process-fork)"
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(tmp),
        "TMPDIR": str(tmp),
        "LANG": "en_US.UTF-8",
        "RUST_BACKTRACE": "0",
        "TZ": "UTC",
    }
    t0 = time.monotonic()
    with tempfile.TemporaryFile(dir=tmp) as fd:
        with subprocess.Popen(
            [str(SANDBOX), "-p", profile, *map(str, args)],
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=fd,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            preexec_fn=limits,
        ) as process:
            try:
                code = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                code = 124
        fd.seek(0)
        out = fd.read(131073).decode("utf8", "replace")
    if len(out) > 131072:
        code = 125
    # Keep public diagnostics free of workstation paths.
    for path in [str(root), str(tmp), str(root.parent), str(PYTHON.parents[2]), str(Path.home())]:
        out = out.replace(path, ".")
    out = re.sub(
        r'/(?:Users|private/var/folders|private/tmp|opt/homebrew)/[^\s":\x27]+', "<local>", out
    )
    return code, out, round((time.monotonic() - t0) * 1e6)


PY_RUN = """import os,sys,runpy
sys.path[:0]=[os.path.abspath("tests/route_lab"),os.path.abspath("scripts")]
path=sys.argv[1]
sys.argv=[path]
runpy.run_path(path,run_name="__main__")
"""


def abbreviated(text):
    lines = [q.strip() for q in text.splitlines() if q.strip()]
    useful = [
        q[:250]
        for q in lines
        if q.startswith(
            (
                "FAIL:",
                "ERROR:",
                "AssertionError",
                "TypeError",
                "ValueError",
                "NameError",
                "AttributeError",
                "test result:",
                "SyntaxError",
                "error",
                "ImportError",
                "ModuleNotFound",
                "assertion",
                "left:",
                "right:",
                "-->",
                "thread '",
                "FAILED (",
                "panic",
            )
        )
    ]
    if not useful:
        useful = [s[:180] for s in lines[-7:]]
    return "\n".join(dict.fromkeys(useful))[:1150]


def rust_flags(source, tmp):
    """Copy only trusted, offline Cargo dependency artifacts into the scratch area."""
    if "use serde::" not in source:
        return []
    folder = Path(os.environ["PRAXIS_DEV_LIBS"]).resolve()
    files = []
    needed = ("serde", "serde_core", "serde_json", "serde_derive", "itoa", "memchr", "zmij", "libc")
    for dep in needed:
        ext = ".dylib" if dep == "serde_derive" else ".rlib"
        libs = sorted(folder.glob("lib" + dep + "-*" + ext))
        if not libs or len(libs) > 1 and dep not in ("serde_core", "memchr"):
            raise ValueError("check dependency inventory for " + dep)
        for lib in libs:
            if not re.fullmatch("lib" + dep + "-[0-9a-f]+" + re.escape(ext), lib.name):
                raise ValueError("unexpected dependency")
            dst = tmp / lib.name
            shutil.copyfile(lib, dst)
            if dep in ("serde", "serde_json", "libc"):
                files.extend(["--extern", dep + "=" + str(dst)])
    return ["-L", "dependency=" + str(tmp), *files]


class Task:
    def __init__(self, base, repo, name):
        if not re.fullmatch("[a-z][a-z0-9_]*", name):
            raise ValueError("invalid case name")
        self.case_folder = Path(base) / name
        self.name = name
        self.repo = Path(repo).resolve()
        read = lambda p: (self.case_folder / p).read_text(encoding="utf8")
        self.info = json.loads(read("task.json"))
        assert self.info["name"] == name
        self.issue = self.info["issue"]
        self.rev = self.info.get("revision", REVISION)
        self.targets = self.info["targets"]
        self.rust = all(p.endswith(".rs") for p in self.targets)
        self.suffix = ".rs" if self.rust else ".py"
        self.tree = snapshot(self.repo, self.rev)
        self.regressions = self.info["regressions"]
        assert self.targets and all(
            p in self.tree and p.endswith(self.suffix) for p in self.targets
        )
        assert all(p in self.tree and p.startswith(HEADER + "test_") for p in self.regressions)
        self.test_names = ("public" + self.suffix, "hidden" + self.suffix, "extra" + self.suffix)
        self.tests = {p: read(p) for p in self.test_names}
        self.key = obj_digest([self.rev, self.info, self.tests])
        if self.rust:
            self.sources = {
                p: v for p, v in self.tree.items() if p.startswith("src/") and p.count("/") == 1
            }
        elif all(p.startswith("scripts/") for p in self.targets):
            self.sources = {p: v for p, v in self.tree.items() if p.startswith("scripts/route_")}
        else:
            self.sources = {
                p: v
                for p, v in self.tree.items()
                if p.startswith(HEADER) and not p.startswith(HEADER + "test_")
            }
        assert set(self.targets) <= self.sources.keys()

    def install(self, root, changes):
        assert set(changes) <= self.sources.keys()
        for k, v in self.tree.items():
            if self.rust != k.endswith(".rs"):
                continue
            p = root / k
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_text(changes.get(k, v), encoding="utf8")

    def reference(self):
        if "fixed" in self.info:
            rev = self.info["fixed"]
            assert git(self.repo, "rev-parse", rev + "^").decode().strip() == self.rev
            other = snapshot(self.repo, rev)
            return {p: other[p] for p in self.targets}
        edits = json.loads((self.case_folder / "reference.json").read_text())
        out = {}
        for e in edits:
            p = e["path"]
            assert p in self.targets
            src = out.get(p, self.tree[p])
            assert e["old"] and src.count(e["old"]) == 1, (self.name, p)
            out[p] = src.replace(e["old"], e["new"], 1)
        return out

    def test(self, changes, mode, verbose=False):
        if mode not in ("public", "hidden", "extra", "regression"):
            raise ValueError(mode)
        check = mode + self.suffix
        use_tests = self.regressions if mode == "regression" else [check]
        detail = []
        with tempfile.TemporaryDirectory(prefix="praxis-dev-") as wd:
            base = Path(wd).resolve()
            root = base / "repo"
            tmp = base / "tmp"
            root.mkdir()
            tmp.mkdir()
            self.install(root, changes)
            if self.rust:
                contents = (root / self.targets[0]).read_text()
                code = contents + "\n" + self.tests.get(check, "")
                (root / "isolated.rs").write_text(code)
                compiler = shutil.which("rustc")
                assert compiler
                rc, out, time_us = restricted(
                    [
                        compiler,
                        "--edition=2021",
                        "--test",
                        "isolated.rs",
                        *rust_flags(contents, tmp),
                        "-o",
                        tmp / "unit",
                    ],
                    root,
                    tmp,
                    build=True,
                )
                if rc:
                    if verbose:
                        print("COMPILE", rc, out[-1800:])
                    return [
                        {
                            "ok": False,
                            "n": 0,
                            "detail": abbreviated(out),
                            "us": time_us,
                            "name": "compile",
                        }
                    ]
                rc, out, micro = restricted([tmp / "unit", "--test-threads=1"], root, tmp)
                m = re.search(
                    r"test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored", out
                )
                n = int(m[1]) + int(m[2]) if m else 0
                clean = bool(m and int(m[2]) == int(m[3]) == 0 and rc == 0 and n > 0)
                if verbose and (rc or not n):
                    print("TEST", rc, out[-1000:])
                return [
                    {
                        "ok": clean,
                        "n": n,
                        "detail": "" if clean else abbreviated(out),
                        "us": time_us + micro,
                        "name": mode,
                    }
                ]
            for file in use_tests:
                if file in self.tests:
                    (root / file).write_text(self.tests[file])
                rc, out, micro = restricted(
                    [PYTHON, "-I", "-B", "-S", "-c", PY_RUN, file], root, tmp
                )
                match = re.search(r"(?m)^Ran (\d+) tests? in ", out)
                n = int(match[1]) if match else 0
                clean = (
                    rc == 0
                    and n > 0
                    and re.search(r"(?m)^OK$", out) is not None
                    and "skipped=" not in out
                )
                if verbose and (rc or not n):
                    print(file, rc, out[-1250:])
                detail.append(
                    {
                        "ok": clean,
                        "n": n,
                        "detail": "" if clean else abbreviated(out),
                        "us": micro,
                        "name": file,
                    }
                )
        return detail


def passed(entries):
    return all(d["ok"] for d in entries)


def verify(base, repo, name):
    task = Task(base, repo, name)
    record = {}
    for label, patch in [("before", {}), ("reference", task.reference())]:
        record[label] = {}
        for mode in ("public", "hidden", "extra", "regression"):
            stats = task.test(patch, mode, verbose=(label == "reference"))
            print(
                name,
                label,
                mode,
                [("pass" if x["ok"] else "fail", x["n"]) for x in stats],
                flush=True,
            )
            if not stats or not all(x["n"] > 0 for x in stats):
                print([x["detail"] for x in stats])
                raise ValueError("no tests executed")
            record[label][mode] = stats
            if passed(stats) != (label == "reference" or mode == "regression"):
                print(stats)
                raise ValueError("fixture mismatch")
    return record
