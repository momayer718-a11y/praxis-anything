"""Reconstruct the model prompt and reparse saved text during offline replay.

Logs contain model replies and are private to the local experiment.
"""

import hashlib
import json


def fingerprint(obj):
    canonical = json.dumps(
        obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


class RecordTurns:
    """Keep model text in local logs so parser failures can be examined."""

    def __init__(self, model):
        self.model = model

    def run(self, messages):
        text, metadata = self.model.run(messages)
        return text, dict(metadata, reply=text, prompt_sha256=fingerprint(messages))


class ReplayTurns:
    """Rebuild prompts and parse the saved replies without running inference."""

    def __init__(self, turns):
        self.turns = iter(turns)

    def run(self, messages):
        turn = next(self.turns)
        assert turn["prompt_sha256"] == fingerprint(messages)
        return turn["reply"], dict(turn)

    def exhausted(self):
        return next(self.turns, None) is None


def check_turns(saved, rebuilt, transcript):
    """Require the exact original conversation and visible evidence."""
    assert transcript.exhausted()
    for field in ("input", "output", "turns", "answer"):
        assert fingerprint(saved[field]) == fingerprint(rebuilt[field]), field
    for original, action in zip(saved["actions"], rebuilt["actions"], strict=True):
        assert original["mode"] == action["mode"]
        assert original["query"] == action["query"]
        evidence = action["result"]
        assert original["route"] == (
            evidence.get("route") or evidence.get("reason") or evidence.get("error")
        )
        assert original["evidence_sha256"] == fingerprint(evidence)
        original["result"] = evidence
    for key, rows in (("model_ms", "turns"), ("tool_ms", "actions")):
        field = "model_ms" if key == "model_ms" else "ms"
        assert abs(saved[key] - sum(step[field] for step in saved[rows])) < 0.02
    assert saved["wall_ms"] + 0.02 >= saved["tool_ms"] + saved["model_ms"]
