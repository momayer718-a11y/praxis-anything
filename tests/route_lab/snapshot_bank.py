"""Recreate fixed Git evidence and validate each task before measurement."""

import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

from fixtures import compact
from source_view import physical_lines

REVISION = "5f2b39c78252e923045be85df525eda9899d862e"


class Case(NamedTuple):
    tag: str
    source: str
    mode: str  # Inclusive ranges select slice.
    language: str
    prompt: str
    fields: str  # Output key and receipt property in answer order.
    ordinal: int = 0


def check_label(label):
    if (
        not isinstance(label, str)
        or not re.fullmatch(r"[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*", label)
        or any(p in (".", "..") for p in label.split("/"))
    ):
        raise ValueError("invalid snapshot path")


def git_read(repo, *args):
    """Read only local Git objects. A missing object must not trigger a fetch."""
    return subprocess.check_output(
        ["git", "--no-replace-objects", *args],
        cwd=repo,
        timeout=30,
        env={
            "PATH": os.environ.get("PATH", os.defpath),
            "LC_ALL": "C",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_ALLOW_PROTOCOL": "",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
        },
    )


def _args(case):
    if case.mode == "outline":
        language = "python" if case.source.endswith(".py") else "rust"
        return ["outline", case.source, "--language", language]
    if case.mode == "compact":
        return ["compact", case.source]
    return ["slice", case.source, "--lines", case.mode]


def _sha(data):
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class ReceiptBank:
    name: str
    cases: tuple
    manifest_sha256: str

    def _task(self, index, case, raw):
        doc = json.loads(raw.decode("utf-8"))
        if (
            doc["schema_version"] != 2
            or doc["complete"] is not True
            or doc.get("partial")
            or doc.get("diagnostics")
            or doc["output_bytes"] != len(raw)
        ):
            raise ValueError(f"Invalid or incomplete receipt for {case.tag}")
        block = index // (len(self.cases) // 6) + 1
        array = {"outline": "symbols", "compact": "runs", "slice": "lines"}[_args(case)[0]]
        rows = doc[array]
        size = len(rows)
        if (
            size < 2
            or (block == 5 and size % 2 == 0)
            or (block == 4 and not 1 < case.ordinal < size)
        ):
            raise ValueError(f"Ambiguous position for {case.tag}")
        positions = {
            1: (size - 1,),
            2: (0, size - 1),
            3: (0,),
            4: (case.ordinal - 1,),
            5: (size // 2,),
        }
        expected, proof, schema = {}, [], []
        types = {"zh": {int: "整数", str: "字符串"}, "en": {int: "integer", str: "string"}}[
            case.language
        ]
        for j, field in enumerate(case.fields.split()):
            key, prop = field.split(":")
            if block == 6:
                value, path = doc[prop], f"/{prop}"
            else:
                pos = positions[block][j if block == 2 else 0]
                value, path = rows[pos][prop], f"/{array}/{pos}/{prop}"
            expected[key] = value
            proof.append(path)
            schema.append(f'"{key}":{types[type(value)]}')
        suffix = "仅返回 JSON " if case.language == "zh" else " Return only JSON "
        goal = case.prompt + suffix + "{" + ",".join(schema) + "}"
        return {
            "kind": self.name + "-" + case.tag,
            "block": block,
            "sha256": _sha(raw),
            "goal": goal,
            "expected": expected,
            "proof": proof,
            "requires_last": block in (1, 2),
        }

    def _capture(self, binary, repo):
        for case in self.cases:
            check_label(case.source)

        entries, receipts = [], {}
        with TemporaryDirectory() as tmp:
            for index, case in enumerate(self.cases):
                spec = f"{REVISION}:{case.source}"
                blob_id = git_read(repo, "rev-parse", "--verify", spec).decode().strip()
                data = git_read(repo, "cat-file", "blob", blob_id)
                if hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() != blob_id:
                    raise ValueError(f"Git object mismatch for {case.source}")
                source = Path(tmp) / case.source
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_bytes(data)
                args = _args(case)
                raw = subprocess.check_output([binary, *args], cwd=tmp)
                task = self._task(index, case, raw)
                name = task["kind"] + ".json"
                receipts[name] = raw
                entries.append(
                    dict(
                        **task,
                        language=case.language,
                        source=case.source,
                        git_blob=blob_id,
                        source_sha256=_sha(data),
                        argv=args,
                        receipt=name,
                    )
                )
                if self.name != "fresh":
                    entries[-1]["range"] = case.mode if args[0] == "slice" else "whole-file"
        if len(receipts) != len(self.cases) or len(
            {_sha(raw) for raw in receipts.values()}
        ) != len(self.cases):
            raise ValueError("Duplicate or missing receipt")
        manifest = {"revision": REVISION, "entries": entries}
        return (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode(), receipts

    def _checked(self, data):
        if _sha(data) != self.manifest_sha256:
            raise ValueError(f"Manifest mismatch: {_sha(data)}")
        manifest = json.loads(data)
        if manifest["revision"] != REVISION:
            raise ValueError("Unexpected public revision")
        return manifest

    def freeze(self, binary, folder, *, repo):
        """Capture byte-exact stdout to a new directory after verifying the pinned set."""
        folder = Path(folder)
        if folder.exists():
            raise FileExistsError(folder)
        data, receipts = self._capture(
            Path(binary).resolve(strict=True),
            Path(repo),
        )
        manifest = self._checked(data)
        folder.mkdir(parents=True)
        for name, raw in receipts.items():
            (folder / name).write_bytes(raw)
        (folder / "manifest.json").write_bytes(data)
        self.tasks(folder)
        return manifest

    def tasks(self, folder):
        """Check receipt bytes and rederive ordered answer pointers before reuse."""
        folder = Path(folder)
        manifest = self._checked((folder / "manifest.json").read_bytes())
        result = []
        for index, (case, entry) in enumerate(zip(self.cases, manifest["entries"], strict=True)):
            if entry["receipt"] != f"{self.name}-{case.tag}.json":
                raise ValueError("unexpected receipt path")
            raw = (folder / entry["receipt"]).read_bytes()
            if _sha(raw) != entry["sha256"]:
                raise ValueError(f"Receipt mismatch for {case.tag}")
            task = self._task(index, case, raw)
            if (
                any(compact(entry[k]) != compact(v) for k, v in task.items())
                or _args(case) != entry["argv"]
            ):
                raise ValueError(f"Question mismatch for {case.tag}")
            result.append(dict(**task, raw=raw.decode("utf-8")))
        return result


@dataclass(frozen=True)
class SourceBank:
    cases: tuple
    source_sha256: str
    blobs: dict | None = None

    def _bindings(self):
        """Validate the full bank before reading any file or Git object."""
        cases, paths, kinds = [], set(), set()
        for kind, goal, expected, evidence in self.cases:
            if kind in kinds or not isinstance(evidence, dict) or not evidence:
                raise ValueError(f"{kind}: duplicate case or missing evidence")
            kinds.add(kind)
            if not expected or not all(
                key in goal and type(value) in (str, int, bool) for key, value in expected.items()
            ):
                raise ValueError(f"{kind}: invalid answer fields")
            proof = []
            for path, citations in evidence.items():
                check_label(path)
                if (
                    path in paths
                    or path not in goal
                    or not isinstance(citations, dict)
                    or not citations
                ):
                    raise ValueError(f"{kind}: unbound or reused file {path}")
                paths.add(path)
                for line, fragments in citations.items():
                    quotes = (fragments,) if isinstance(fragments, str) else fragments
                    if (
                        type(line) is not int
                        or line < 1
                        or not isinstance(quotes, (list, tuple))
                        or not quotes
                        or not all(isinstance(q, str) and q.strip() for q in quotes)
                    ):
                        raise ValueError(f"{kind}: invalid citation {path}:{line}")
                    for quote in quotes:
                        proof.append({"path": path, "line": line, "quote": quote})
            cases.append(
                {
                    "kind": kind,
                    "goal": goal,
                    "expected": expected.copy(),
                    "proof": proof,
                    "files": list(evidence),
                }
            )
        if not paths or (self.blobs is not None and set(self.blobs) != paths):
            raise ValueError("unexpected source set")
        return cases, paths

    def sources(self, repo):
        _, paths = self._bindings()
        result = {}
        digest = hashlib.sha256()
        for path in sorted(paths):
            data = git_read(repo, "cat-file", "blob", f"{REVISION}:{path}")
            digest.update(path.encode() + b"\0" + data + b"\0")
            result[path] = data
        if digest.hexdigest() != self.source_sha256:
            raise ValueError("unexpected public source contents")
        if self.blobs is not None and self.blobs != {p: _sha(data) for p, data in result.items()}:
            raise ValueError("unexpected source set")
        return result

    def checked_cases(self, sources):
        cases, paths = self._bindings()
        if set(sources) != paths:
            raise ValueError("evidence must cover exactly the supplied sources")
        lines = {path: physical_lines(raw.decode("utf-8")) for path, raw in sources.items()}
        for case in cases:
            for ref in case["proof"]:
                path, line = ref["path"], ref["line"]
                if line > len(lines[path]) or ref["quote"] not in lines[path][line - 1]:
                    raise ValueError(f"{case['kind']}: invalid citation {path}:{line}")
        return cases
