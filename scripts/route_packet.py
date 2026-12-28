"""Prepare independent CLI receipt questions for the same authorized recipient.

The caller owns the immutable inputs, approval checks and tool implementation.
Each (question, evidence) pair must already be approved for the full context.
No file, model, account, network or subprocess is accessed by this adapter.
"""

import json
import re

PROMPT = (
    "Read each CLI receipt independently. Only the listed data is evidence. "
    "line is the source line, never the array position. Copy strings exactly, including "
    "whitespace. One further read per receipt is allowed. Return a single bare JSON object "
    "with each receipt ID mapped to the exact JSON answer requested by its question."
)


def schema(ids):
    return [
        {
            "type": "function",
            "name": "read_receipt",
            "description": (
                "One additional read for an ID. Choose first, last, both endpoints, middle "
                "(odd lengths), a 1-based ordinal with n, meta for top-level metadata, window "
                "for selected rows, read for a full file up to 4096 bytes, or fields using "
                "a list of zero-based JSON pointers."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "enum": list(ids)},
                    "take": {
                        "type": "string",
                        "enum": [
                            "first",
                            "last",
                            "both",
                            "middle",
                            "ordinal",
                            "meta",
                            "window",
                            "read",
                            "fields",
                        ],
                    },
                    "n": {"type": "integer"},
                    "fields": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["id", "take"],
                "additionalProperties": False,
            },
        }
    ]


def _pointer(value):
    """Use the same byte limit and escape rules as the CLI's JSON read."""
    return (
        type(value) is str
        and len(value) <= 4096
        and (not value or value.startswith("/"))
        and not re.search(r"~(?![01])|[\ud800-\udfff]", value)
        and len(value.encode()) <= 4096
    )


def query(args):
    mode = args.get("take")
    other = set(args) - {"id", "take"}
    if mode == "ordinal" and other == {"n"} and type(args["n"]) is int and 1 <= args["n"] <= 9999:
        return {"op": "pick", "take": args["n"]}
    if (
        mode == "fields"
        and other == {"fields"}
        and type(args["fields"]) is list
        and 1 <= len(args["fields"]) <= 16
        and all(_pointer(v) for v in args["fields"])
        and len(set(args["fields"])) == len(args["fields"])
    ):
        plan = {"op": "json", "fields": list(args["fields"])}
        if len(json.dumps(plan, ensure_ascii=False, separators=(",", ":")).encode()) > 16384:
            raise ValueError("query exceeds 16 KiB")
        return plan
    if not other:
        if mode in ("first", "last", "both", "middle", "meta"):
            return {"op": "pick", "take": mode}
        if mode in ("window", "read"):
            return {"op": mode}
    raise ValueError("invalid read")


class Report:
    """Keep this instance for one conversation, including all tool follow-ups."""

    def __init__(self, jobs, *, allow_shared=False):
        if type(jobs) not in (tuple, list) or len(jobs) not in (1, 3):
            raise ValueError("supply one question or a three-question report")
        if len(jobs) > 1 and allow_shared is not True:
            raise ValueError("the caller must approve disclosure in the same context")
        parts = [PROMPT]
        ids = []
        for i, job in enumerate(jobs, 1):
            if type(job) not in (tuple, list) or len(job) != 2:
                raise ValueError("expected a question and a first read")
            if not all(type(field) is str and field.strip() for field in job):
                raise ValueError("expected nonempty question and evidence text")
            if any(re.search(r"[\ud800-\udfff]", field) for field in job):
                raise ValueError("expected UTF-8 question and evidence")
            label = f"r{i}"
            ids.append(label)
            parts.append(label + "\n" + job[0] + "\n" + job[1])
        self.ids = tuple(ids)
        # Keep ordinary one-line questions compact. Escape content that could
        # otherwise change where a question or a neighboring receipt begins.
        structured = any(
            q.splitlines() != [q]
            or any(re.fullmatch(r"r[0-9]+", line.strip()) for line in data.splitlines())
            for q, data in jobs
        )
        if structured:
            entries = [
                {"id": label, "question": q, "evidence": data}
                for label, (q, data) in zip(ids, jobs, strict=True)
            ]
            self.prompt = PROMPT + "\n\n" + json.dumps(entries, ensure_ascii=False)
        else:
            self.prompt = "\n\n".join(parts)
        self.tools = schema(ids)
        self._spent = set()

    def followup(self, name, args):
        """Map a request to one fixed ID and a plan. Never accept a command or path."""
        if name != "read_receipt" or type(args) is not dict:
            raise ValueError("unknown receipt tool")
        label = args.get("id")
        if type(label) is not str or label not in self.ids or label in self._spent:
            raise ValueError("unknown or exhausted receipt")
        # An invalid selector also consumes the follow-up for its ID.
        self._spent.add(label)
        return label, query(args)
