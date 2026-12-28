"""Mask MLX logits to complete, caller-approved JSON objects. No model scores persist."""

import json

import mlx.core as mx

MAX_OBJECTS = 256
MAX_TOKENS = 127  # Leave one step for EOS in a 128-token turn.
MAX_BYTES = 16384


def _encode(grammar, tok, obj):
    if type(obj) is not dict:
        raise ValueError("Expected a JSON object")
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    raw = bytearray()
    for part in encoder.iterencode(obj):
        if len(raw) + len(part) > MAX_BYTES:
            raise ValueError("Choice exceeds byte budget")
        raw.extend(part.encode("utf-8"))
    if len(raw) > MAX_BYTES or json.loads(raw) != obj:
        raise ValueError("Choice must round-trip as a bounded JSON object")
    text = raw.decode("utf-8")
    ids = tok.encode(text, add_special_tokens=False)
    if not 1 <= len(ids) <= MAX_TOKENS:
        raise ValueError("Choice exceeds token budget")
    if b"".join(grammar.pieces[i] for i in ids) != raw:
        raise ValueError("Tokenizer changed choice bytes")
    if tok.decode(ids, clean_up_tokenization_spaces=False) != text:
        raise ValueError("Choice did not decode verbatim")
    return ids


class ChoiceConstraint:
    """Reject the entire list on error. Only an explicit {} permits abstention."""

    def __init__(self, grammar, tok, objects):
        if type(objects) is not list or not 1 <= len(objects) <= MAX_OBJECTS:
            raise ValueError("Expected 1 to 256 approved objects")
        self.eos = grammar.eos
        if self.eos != tok.eos_token_id or self.eos not in tok.eos_token_ids:
            raise ValueError("Mismatched EOS")
        self.root = {}
        self.count = 0
        self.max_id = self.eos
        for n, obj in enumerate(objects):
            try:
                ids = _encode(grammar, tok, obj)
            except (KeyError, TypeError, ValueError, OverflowError, RuntimeError) as exc:
                raise ValueError(f"Cannot represent approved choice {n}") from exc
            self.max_id = max(self.max_id, max(ids))
            node = self.root
            for idx in ids:
                node = node.setdefault(idx, {})
            if self.eos not in node:
                node[self.eos] = None
                self.count += int(bool(obj))

    def new_turn(self):
        return _ChoiceTurn(self)


class _ChoiceTurn:
    def __init__(self, owner):
        self.owner = owner
        self.node = owner.root
        self.length = None
        self.saw_eos = False

    @property
    def closed(self):
        return self.owner.eos in self.node

    def __call__(self, tokens, logits):
        if tokens.ndim != 1 or logits.ndim != 2 or logits.shape[0] != 1:
            raise ValueError("Expected a single MLX stream")
        if logits.shape[1] <= self.owner.max_id:
            raise ValueError("Logits do not cover every choice")
        # The first callback contains the prompt delta, even with a warm KV cache.
        if self.length is not None:
            if len(tokens) != self.length + 1 or self.saw_eos:
                raise ValueError("Expected a new processor for each ordinary turn")
            idx = int(tokens[-1].item())
            if idx not in self.node:
                raise ValueError("Sampled token is outside the choice tree")
            if idx == self.owner.eos:
                self.saw_eos = True  # MLX takes one lookahead step after EOS.
            else:
                self.node = self.node[idx]
        self.length = len(tokens)
        allowed = mx.array(list(self.node))
        masked = mx.full_like(logits, -mx.inf)
        masked[:, allowed] = logits[:, allowed]
        return masked
