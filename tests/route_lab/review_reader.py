"""Run fixed read-only commands over a pair of verified public blobs with Praxis.

The model supplies only a view name. No model strings become commands, file
names, repository revisions or environment settings.
"""

import copy
import json
import re
import subprocess

from source_view import physical_lines, route_versions
from transcript import fingerprint

SEPARATOR = "\n--- after ---\n"
COMMANDS = {
    "both": "/bin/cat before && printf '\\n--- after ---\\n' && /bin/cat after",
    "before": "/bin/cat before",
    "after": "/bin/cat after",
    "changes": (
        "/usr/bin/git --no-pager diff --no-index --no-ext-diff --no-textconv --no-color "
        "--no-renames --unified=10 -- before after"
    ),
}
HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
LIMIT = 4
TOOLS = [
    {
        "type": "function",
        "name": "read_versions",
        "description": (
            "Read changes (a unified diff with ten context lines), both complete versions, "
            "or just before or after. The evidence is always for the same public file."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"view": {"type": "string", "enum": list(COMMANDS)}},
            "additionalProperties": False,
            "required": ["view"],
        },
    }
]


JOINED_TOOLS = copy.deepcopy(TOOLS)
JOINED_TOOLS[0]["inputSchema"]["properties"]["view"]["enum"].append("joined")
JOINED_TOOLS[0]["description"] += (
    " The joined view preserves both complete versions, showing unchanged lines once "
    "when that reduces size."
)


def command(binary, root, view):
    proc = subprocess.run(
        [binary, "run", "--root", root, "--json", "--max-output-bytes", "131072", COMMANDS[view]],
        check=False,
        cwd=root,
        timeout=25,
        capture_output=True,
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": str(root),
            "LANG": "C",
            "LC_ALL": "C",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_ALLOW_PROTOCOL": "",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
        },
    )
    expected_exit = int(view == "changes")
    receipt = json.loads(proc.stdout)
    output = receipt["stdout"]
    text = output["text"]
    if (
        proc.returncode != expected_exit
        or proc.stderr
        or receipt["exit_code"] != expected_exit
        or receipt["outcome"] != "exited"
        or receipt["error"] is not None
        or receipt["stderr"]["total_bytes"]
        or output["truncated"]
        or output["lossy_utf8"]
        or output["total_bytes"] != output["retained_bytes"]
        or output["retained_bytes"] != len(text.encode())
    ):
        raise ValueError("incomplete native read")
    return text


def diff_ranges(patch, files):
    """Check every hunk against both versions and verify all omitted lines agree."""
    versions = [physical_lines(files[k], keepends=True) for k in ("before", "after")]
    spans = {"before": [], "after": []}
    lines = physical_lines(patch, keepends=True)
    if len(lines) < 5 or lines[2:4] != ["--- a/before\n", "+++ b/after\n"]:
        raise ValueError("expected a textual Git diff")
    j = 4
    previous = [0, 0]
    while j < len(lines):
        header = HEADER.match(lines[j])
        if not header:
            raise ValueError("missing hunk header")
        j += 1
        count = [int(header[2] or "1"), int(header[4] or "1")]
        starts = [int(header[1]) - bool(count[0]), int(header[3]) - bool(count[1])]
        ends = [a + n for a, n in zip(starts, count, strict=True)]
        for k, side in enumerate(("before", "after")):
            if not previous[k] <= starts[k] <= ends[k] <= len(versions[k]):
                raise ValueError("hunk outside version")
            if count[k]:
                spans[side].append((starts[k] + 1, ends[k]))
        if versions[0][previous[0] : starts[0]] != versions[1][previous[1] : starts[1]]:
            raise ValueError("unreported change")
        pos = starts[:]
        while j < len(lines) and not HEADER.match(lines[j]):
            indicator, value = lines[j][0], lines[j][1:]
            j += 1
            if indicator not in ("+", "-", " "):
                raise ValueError("unknown hunk record")
            if j < len(lines) and lines[j].startswith("\\ No newline at end of file"):
                j += 1
                value = value.removesuffix("\n")
            for k in (0, 1) if indicator == " " else (int(indicator == "+"),):
                if pos[k] >= ends[k] or versions[k][pos[k]] != value:
                    raise ValueError("hunk line mismatch")
                pos[k] += 1
        if pos != ends:
            raise ValueError("unequal hunk counts")
        previous = ends
    if versions[0][previous[0] :] != versions[1][previous[1] :]:
        raise ValueError("unreported tail")
    return spans


class ReviewReader:
    def __init__(self, binary, root, goal, files, *, allow_joined=False):
        self.binary, self.root, self.goal, self.files = binary, root, goal, files
        self.calls = []
        self.tools = JOINED_TOOLS if allow_joined else TOOLS
        self.views = self.tools[0]["inputSchema"]["properties"]["view"]["enum"]

    def view(self, origin, tool, args):
        ok = False
        text = "Unsupported read or exhausted budget."
        spans = {}
        if (
            tool == "read_versions"
            and type(args) is dict
            and set(args) == {"view"}
            and type(args["view"]) is str
            and args["view"] in self.views
            and len(self.calls) < LIMIT
        ):
            mode = args["view"]
            raw = command(self.binary, self.root, "both" if mode == "joined" else mode)
            if mode == "changes":
                spans = diff_ranges(raw, self.files)
                text = raw
            else:
                keys = ["before", "after"] if mode in ("both", "joined") else [mode]
                if raw != SEPARATOR.join(self.files[k] for k in keys):
                    raise ValueError("inexact whole read")
                spans = {}
                for key in keys:
                    n = len(physical_lines(self.files[key]))
                    spans[key] = [(1, n)] if n else []
                if mode == "joined":
                    _, text = route_versions.prepare(self.files["before"], self.files["after"])
                elif mode == "both":
                    text = route_versions.full_text(self.files["before"], self.files["after"])
                else:
                    text = "--- " + keys[0] + " ---\n" + raw
            ok = True
        self.calls.append(
            {
                "origin": origin,
                "name": tool,
                "args": args,
                "ok": ok,
                "spans": spans,
                "evidence": fingerprint(text),
            }
        )
        return ok, text

    def tool(self, name, args):
        return self.view("model", name, args)

    def begin(self, arm):
        prompt = (
            self.goal + "\nUse only this file's before and after snapshots. "
            "Read more if the evidence is incomplete. Four reads maximum including "
            "any attached read. Return only the requested JSON."
        )
        if arm in ("whole", "task", "joined"):
            length = sum(len(v.encode()) for v in self.files.values())
            mode = "changes" if arm == "task" and length > 1536 else "both"
            if arm == "joined":
                mode = "joined"
            ok, text = self.view("prefetch", "read_versions", {"view": mode})
            if not ok:
                raise ValueError("missing initial read")
            prompt += "\n\n" + text
        elif arm != "model":
            raise ValueError("unknown strategy")
        return prompt
