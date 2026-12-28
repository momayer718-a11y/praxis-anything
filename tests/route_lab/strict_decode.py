"""A single-object grammar for Qwen ByteLevel BPE and MLX stream_generate.

Create ObjectConstraint(tokenizer) once. Pass logits_processors=[obj.new_turn()]
on each ordinary (unbatched, non-speculative) call to stream_generate. Keep the
original sampler, prompt cache, timing and stream text. The grammar receives no
schema, prompt content, reference results, tool responses or expected answers.
"""

import codecs
import re
from collections import defaultdict
from functools import lru_cache
from typing import NamedTuple


class State(NamedTuple):
    mode: str = "root"
    stack: str = ""
    partial: bytes = b""


_WS = " \t\r\n"
_DIGITS = "0123456789"
_STRING = ("key_text", "value_text")
_NUM_END = ("zero", "int", "fraction", "exponent")
_BODY_SPECIAL = re.compile(rb'[\x00-\x1f"\\]')


def _step(mode, stack, char):
    """Consume one Unicode scalar. The stack tracks only the container types."""
    if mode == "root":
        # Do not let an initial space disappear in BPEStreamingDetokenizer.
        if char == "{":
            return "first_key", "{"
        raise ValueError
    if mode in _STRING:
        if char == '"':
            return ("colon" if mode == "key_text" else "after"), stack
        if char == "\\":
            return "escape:" + mode, stack
        if ord(char) < 32:
            raise ValueError
        return mode, stack
    if mode.startswith("escape:"):
        if char in '"\\/bfnrt':
            return mode[7:], stack
        if char == "u":
            return "hex4:" + mode[7:], stack
        raise ValueError
    if mode.startswith("hex"):
        if char not in "0123456789abcdefABCDEF":
            raise ValueError
        left = int(mode[3]) - 1
        return (f"hex{left}:" + mode[5:] if left else mode[5:]), stack
    if mode.startswith("="):
        if char != mode[1]:
            raise ValueError
        return ("=" + mode[2:] if len(mode) > 2 else "after"), stack
    if mode == "minus":
        if char in _DIGITS:
            return ("zero" if char == "0" else "int"), stack
        raise ValueError
    if mode in ("dot", "exp_mark", "exp_sign"):
        if mode == "exp_mark" and char in "+-":
            return "exp_sign", stack
        if char in _DIGITS:
            return ("fraction" if mode == "dot" else "exponent"), stack
        raise ValueError
    if mode in _NUM_END:
        if char in _DIGITS and mode != "zero":
            return mode, stack
        if char == "." and mode in ("zero", "int"):
            return "dot", stack
        if char in "eE" and mode != "exponent":
            return "exp_mark", stack
        mode = "after"
    if char in _WS:
        return mode, stack
    if mode in ("first_key", "key") and char == '"':
        return "key_text", stack
    if mode == "colon" and char == ":":
        return "value", stack
    if mode in ("first_item", "value"):
        if char == "{":
            return "first_key", stack + "{"
        if char == "[":
            return "first_item", stack + "["
        if char == '"':
            return "value_text", stack
        if char in "tfn":
            return {"t": "=rue", "f": "=alse", "n": "=ull"}[char], stack
        if char == "-":
            return "minus", stack
        if char in _DIGITS:
            return ("zero" if char == "0" else "int"), stack
    if mode == "after" and char == ",":
        return ("key" if stack[-1] == "{" else "value"), stack
    if mode in ("after", "first_key", "first_item") and char == ("}" if stack[-1] == "{" else "]"):
        return ("after" if len(stack) > 1 else "done"), stack[:-1]
    raise ValueError


def advance(state, data):
    """Accept or reject the entire token, including bytes after any closing brace."""
    mode, stack, partial = state
    try:
        payload = partial + data
        text, used = codecs.utf_8_decode(payload, "strict", False)
        for char in text:
            mode, stack = _step(mode, stack, char)
        if used != len(payload) and mode not in _STRING:
            return None
        return State(mode, stack, payload[used:])
    except ValueError:
        return None


class ObjectConstraint:
    """Share immutable vocabulary tables and a bounded mask cache between turns."""

    def __init__(self, tokenizer):
        import mlx.core as mx
        import numpy as np
        from mlx_lm.tokenizer_utils import _byte_decoder

        self.mx = mx
        self.np = np
        backend = tokenizer.backend_tokenizer
        if type(backend.decoder).__name__ != "ByteLevel":
            raise ValueError("Expected the Qwen ByteLevel BPE tokenizer")
        self.eos = int(tokenizer.eos_token_id)
        if self.eos not in tokenizer.eos_token_ids:
            raise ValueError("Primary EOS is not a stream stop token")
        excluded = set(tokenizer.eos_token_ids) | set(tokenizer.all_special_ids)
        excluded.update(tokenizer.get_added_vocab().values())
        decoder = _byte_decoder()
        vocab = backend.get_vocab(with_added_tokens=False)
        self.pieces = {}
        self._heads = defaultdict(list)
        self._spaces = defaultdict(list)
        self._safe = np.zeros(max(vocab.values()) + 1, dtype=np.bool_)
        self._unusual = []
        for token, idx in vocab.items():
            if idx in excluded:
                continue
            data = bytes(decoder[c] for c in token)
            if not data:
                continue
            self.pieces[idx] = data
            trimmed = data.lstrip(b" \t\r\n")
            groups = self._spaces if trimmed != data else self._heads
            groups[trimmed[:1]].append(idx)
            if not _BODY_SPECIAL.search(data):
                try:
                    data.decode("utf-8", "strict")
                    self._safe[idx] = True
                    continue
                except UnicodeDecodeError:
                    pass
            self._unusual.append(idx)
        self._mask = lru_cache(maxsize=96)(self._compile)

    def _compile(self, state, width):
        if width <= self.eos or width < len(self._safe):
            raise ValueError("Logit and tokenizer vocabulary sizes are incompatible")
        valid = self.np.zeros(width, dtype=self.np.bool_)
        if state.mode == "done":
            valid[self.eos] = True
        elif state.mode in _STRING and not state.partial:
            valid[: len(self._safe)] = self._safe
            for idx in self._unusual:
                if advance(state, self.pieces[idx]) is not None:
                    valid[idx] = True
        else:
            for prefix, groups in ((b"", self._heads), (b" ", self._spaces)):
                for head, indices in groups.items():
                    if advance(state, prefix + head) is None:
                        continue
                    for idx in indices:
                        if advance(state, self.pieces[idx]) is not None:
                            valid[idx] = True
        if not valid.any():
            raise ValueError(f"No token can extend the JSON prefix in {state!r}")
        return self.mx.array(valid)

    def new_turn(self):
        return _ObjectTurn(self)


class _ObjectTurn:
    def __init__(self, owner):
        self.owner = owner
        self.state = State()
        self._length = None
        self.saw_eos = False

    @property
    def closed(self):
        return self.state.mode == "done"

    def __call__(self, tokens, logits):
        if tokens.ndim != 1 or logits.ndim != 2 or logits.shape[0] != 1:
            raise ValueError("Expected unbatched MLX generate_step tokens and logits")
        length = tokens.shape[0]
        if self._length is not None:
            if length != self._length + 1 or self.saw_eos:
                raise ValueError("Expected a fresh processor per non-speculative turn")
            idx = int(tokens[-1].item())
            if self.closed and idx == self.owner.eos:
                # MLX computes one lookahead step, even when the last token was EOS.
                self.saw_eos = True
            else:
                data = self.owner.pieces.get(idx)
                following = advance(self.state, data) if data and not self.closed else None
                if following is None:
                    raise ValueError(f"Illegal sampled token {idx} in {self.state!r}")
                self.state = following
        # The first call receives the prompt delta, which may be just one token.
        self._length = length
        mask = self.owner._mask(self.state, logits.shape[-1])
        mx = self.owner.mx
        return mx.where(mask, logits, -mx.inf)
