"""Check JSON masks against two local Qwen ByteLevel tokenizers on the CPU.

Run python3 -B tests/route_lab/check_json_decoder.py QWEN1_PATH QWEN3_PATH.
Only tokenizer assets and config.json are needed. A scripted score source
exercises the real MLX sampler, streaming detokenizer and prompt cache.
"""

import argparse
import json
import os
import random
import unicodedata
import unittest
from collections import Counter
from contextlib import nullcontext
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

import mlx.core as mx
import numpy as np
from bench import parse
from prefix import PrefixModel

os.environ.update(
    HF_HUB_OFFLINE="1",
    TRANSFORMERS_OFFLINE="1",
    HF_HUB_DISABLE_TELEMETRY="1",
    TOKENIZERS_PARALLELISM="false",
)


def cpu_decoder():
    # mlx_lm creates its default generation stream when imported.
    mx.set_default_device(mx.cpu)
    from strict_decode import ObjectConstraint, State, advance

    return ObjectConstraint, State, advance


ObjectConstraint, State, advance = cpu_decoder()

FENCE = chr(96) * 3
TOOLS = [
    '{"op":"read"}',
    '{"op":"focus"}',
    '{"op":"pick","take":"both"}',
    '{"op":"first","literal":"本次核对"}',
    (
        '{"op":"json","fields":["/键/0/名","/a~1b"],'
        '"count":{"array":"/数据","pointer":"/值","equals":false}}'
    ),
    '{"op":"jsonl_count","pointer":"/状态","equals":null}',
]
OTHERS = [
    "{}",
    '{"":{},"未预告的键 1":"𠮷🚦","é/µ":[true,false,null,0,-9,7.4e-5,8E+3]}',
    '{\n  "α β": ["}", "]", "{", "[", "' + FENCE + 'json", "\\\\", "\\""]\n}',
    r'{"\u4e2d\u6587":"\ud83c\udf43\u0000\n\r\t\b\f\/"}',
    '{"nested":{"a":[1,{"x":["字符串",{},[]]}]}}',
]
SPACED = '{\r\n\t"  名  " : "  𠮷 🚦 é �  \\t\\n\\r\\u0000  "\n}'
DECOMPOSED = '{"e\u0301":"é e\u0301"}'


def single_id(tok, data):
    """Require one normal BPE token for a syntax fixture."""
    ids = tok.encode(data, add_special_tokens=False)
    if len(ids) != 1:
        raise ValueError(f"Expected one Qwen token for {data!r}, got {ids!r}")
    return ids[0]


def split_bytes(grammar, text):
    lookup = {piece[0]: idx for idx, piece in grammar.pieces.items() if len(piece) == 1}
    return [lookup[b] for b in text.encode("utf-8")]


def stream_text(detok, ids):
    detok.reset()
    parts = []
    for idx in ids:
        detok.add_token(idx)
        parts.append(detok.last_segment)
    detok.finalize()
    parts.append(detok.last_segment)
    return "".join(parts)


def complete_fragment(piece):
    """Supply a valid UTF-8 context for a ByteLevel fragment, if one exists."""
    # A leading run of 1, 2 or 3 continuation bytes can complete C2, E1 or F1.
    # Use the smallest legal continuations, including the special E0/F0 cases.
    endings = (b"", b"\x80", b"\x80\x80", b"\x80\x80\x80", b"\xa0\x80", b"\x90\x80\x80")
    for head in (b"", b"\xc2", b"\xe1", b"\xf1"):
        for tail in endings:
            try:
                text = (head + piece + tail).decode("utf-8")
            except UnicodeDecodeError:
                continue
            if all(ord(c) >= 32 and c not in '"\\' for c in text):
                return head, tail, text
    return None


def complete(data):
    end = advance(State(), data)
    return end is not None and end.mode == "done"


def reference(data):
    def reject(_):
        raise ValueError

    try:
        return (
            data.startswith(b"{")
            and type(json.loads(data.decode("utf-8"), parse_constant=reject)) is dict
        )
    except ValueError:
        return False


class GrammarTests(unittest.TestCase):
    def test_byte_splits_and_arbitrary_keys(self):
        rng = random.Random(40137)
        alphabet = 'azZé🌠行𠮷中[]{}<>:/\t\n\r\\ "\0'
        for case in range(500):
            key = "".join(rng.choices(alphabet, k=rng.randrange(32)))
            item = {key: [rng.randint(-500, 500), rng.random(), True, None, {key: key}]}
            data = json.dumps(item, ensure_ascii=bool(case % 2)).encode()
            state = State()
            for byte in data:
                state = advance(state, bytes([byte]))
                self.assertIsNotNone(state)
            self.assertEqual(state.mode, "done")
            self.assertEqual(advance(State(), data), state)

    def test_differential_against_json_loads(self):
        rng = random.Random(98121)
        corpus = [s.encode() for s in TOOLS + OTHERS]
        alphabet = b'{}[:] \t\f\r\n,"\\/_tfrnuelaso.0-1+9E\x00\xff'
        for _ in range(12000):
            original = rng.choice(corpus)
            at = rng.randrange(len(original) + 1)
            extra = bytes(rng.choices(alphabet, k=rng.randrange(3)))
            mutated = original[:at] + extra + original[at + rng.randrange(3) :]
            self.assertEqual(complete(mutated), reference(mutated), mutated)

    def test_illegal_tokens_and_incomplete_turns(self):
        invalid = [
            FENCE + "json\n{}\n" + FENCE,
            "JSON {}",
            "{}" + FENCE,
            "[]",
            "true",
            " {}",
            '{"a":1,}',
            '{"k":[1,]}',
            '{"a":NaN}',
            '{"a":Infinity}',
            '{"a":-Infinity}',
            '{"a":1e}',
            '{"a":1.}',
            '{"a":012}',
            '{"a":+1}',
            '{"a":-}',
            '{"a":tnull}',
            '{"a":true false}',
            '{"v": [}',
            '{"a":"\n"}',
            r'{"a":"\xAA"}',
            r'{"a":"\u2X00"}',
            "{'a':1}",
            '{"k":"abc',
            "",
            "{",
            '{"a":',
            "{}{}",
            "{} //",
        ]
        for text in invalid:
            self.assertFalse(complete(text.encode()), text)
        for raw in (b'{"x":"\xf0\x8f\xbf\xbf"}', b'{"x":"\xff"}', b'{"x":"\xed\xa0\x80"}'):
            self.assertFalse(complete(raw))

    def test_grammar_alone_is_not_a_pass(self):
        for raw in ('{"k":1,"k":2}', r'{"k":"\ud800"}', '{"k":1e999}'):
            self.assertTrue(complete(raw.encode()))
            self.assertIsNone(parse(raw))
        for raw in ("{}", '{"unsupported":true}', '{"op":"unknown"}'):
            self.assertTrue(complete(raw.encode()))
            self.assertIsNotNone(parse(raw))


class ScriptedLogits:
    """Emit synthetic scores. Prefer a pad ID, fences, premature EOS and extra text."""

    layers = (None,)

    def __init__(self, width, eos, fence, forbidden):
        self.width, self.eos, self.fence, self.forbidden = width, eos, fence, forbidden
        self.turns = []

    def stream(self, model, tokenizer, prompt, **kwargs):
        from mlx_lm import stream_generate

        (turn,) = kwargs["logits_processors"]
        self.turns.append(turn)
        self.prefill = len(prompt)
        self.index = 0
        return stream_generate(
            model, tokenizer, prompt, prefill_step_size=7, stream=mx.new_stream(mx.cpu), **kwargs
        )

    def __call__(self, tokens, cache):
        length = tokens.shape[1]
        dummy = mx.zeros((1, 1, length, 1))
        cache[0].update_and_fetch(dummy, dummy)
        self.prefill -= length
        scores = mx.zeros((1, 1, self.width), dtype=mx.bfloat16)
        if self.prefill > 0:
            return scores
        out = self.ids[self.index] if self.index < len(self.ids) else self.eos
        scores[0, 0, out] = 4
        if self.index == 0 or self.index >= len(self.ids):
            scores[0, 0, self.fence] = 8
        else:
            scores[0, 0, self.eos] = 8
        scores[0, 0, self.forbidden] = 12
        self.index += 1
        return scores


class TokenizerTests(unittest.TestCase):
    folders: ClassVar[dict[str, Path]] = {}

    @classmethod
    def setUpClass(cls):
        from mlx_lm.tokenizer_utils import load as load_tokenizer

        cls.tokens = {}
        if len(cls.folders) != 2:
            raise ValueError("Two local tokenizer directories are required")
        for name, folder in cls.folders.items():
            config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
            tok = load_tokenizer(
                folder,
                {"local_files_only": True, "trust_remote_code": False},
                eos_token_ids=config["eos_token_id"],
            )
            cls.tokens[name] = (tok, ObjectConstraint(tok), config["vocab_size"])

    @staticmethod
    def forbidden_id(grammar, width):
        # Prefer a padded output row. Special token IDs are also invalid here.
        return next(
            i for i in reversed(range(width)) if i not in grammar.pieces and i != grammar.eos
        )

    def test_initial_mask_and_masked_scores(self):
        for name, (tok, grammar, width) in self.tokens.items():
            with self.subTest(name=name):
                legal = np.flatnonzero(np.asarray(grammar._mask(State(), width))).tolist()
                brace = single_id(tok, "{")
                key_open = single_id(tok, '{"')
                fence = single_id(tok, FENCE)
                self.assertIn(brace, legal)
                self.assertIn(key_open, legal)
                self.assertIn(single_id(tok, "{}"), legal)
                self.assertNotIn(fence, legal)
                vocab = tok.backend_tokenizer.get_vocab(with_added_tokens=False)
                excluded = set(tok.all_special_ids) | set(tok.get_added_vocab().values())
                excluded.update(tok.eos_token_ids)
                self.assertEqual(set(grammar.pieces), set(vocab.values()) - excluded)
                self.assertTrue(all(grammar.pieces[i].startswith(b"{") for i in legal))
                self.assertTrue(all(advance(State(), grammar.pieces[i]) for i in legal))
                self.assertTrue(set(legal).isdisjoint(tok.eos_token_ids))
                print(f"{name} valid first-token IDs {legal}", flush=True)
                for dtype in (mx.float16, mx.bfloat16, mx.float32):
                    turn = grammar.new_turn()
                    scores = mx.zeros((1, width), dtype=dtype)
                    scores[0, key_open] = 0.5
                    scores[0, fence] = 11
                    scores[0, self.forbidden_id(grammar, width)] = 100
                    actual = turn(mx.array([brace]), scores)
                    self.assertEqual(actual.dtype, dtype)
                    self.assertEqual(mx.argmax(actual).item(), key_open)
                    self.assertEqual(actual[0, key_open].item(), 0.5)
                    self.assertEqual(actual[0, brace].item(), 0)

    def test_optimized_masks_match_exhaustive_grammar(self):
        prefixes = (
            b"",
            b"{",
            b'{"',
            b'{"x":',
            b'{"x":[1',
            b'{"x":"\xf0',
            b'{"x":"foo\\',
            b'{"x":"foo\\u',
            b'{"x":[false',
            b"{}",
        )
        for name, (_, grammar, width) in self.tokens.items():
            for prefix in prefixes:
                state = advance(State(), prefix)
                expected = np.zeros(width, dtype=np.bool_)
                if state.mode == "done":
                    expected[grammar.eos] = True
                else:
                    for idx, piece in grammar.pieces.items():
                        expected[idx] = advance(state, piece) is not None
                actual = np.asarray(grammar._mask(state, width))
                self.assertTrue(np.array_equal(expected, actual), (name, prefix))

    def test_tool_and_free_form_tokenization(self):
        for name, (tok, grammar, width) in self.tokens.items():
            for text in TOOLS + OTHERS + [SPACED]:
                with self.subTest(name=name, text=text):
                    ids = tok.encode(text, add_special_tokens=False)
                    self.assertEqual(b"".join(grammar.pieces[i] for i in ids), text.encode())
                    state = State()
                    for idx in ids:
                        self.assertTrue(grammar._mask(state, width)[idx].item())
                        self.assertFalse(grammar._mask(state, width)[grammar.eos].item())
                        state = advance(state, grammar.pieces[idx])
                    self.assertEqual(state.mode, "done")
                    final = np.flatnonzero(np.asarray(grammar._mask(state, width)))
                    self.assertEqual(final.tolist(), [grammar.eos])
                    self.assertIsNotNone(parse(text))

    def test_standalone_and_string_body_detokenization(self):
        """Account for standalone renderer quirks and check legal string contents."""
        for name, (tok, grammar, width) in self.tokens.items():
            detok = tok.detokenizer
            initial = np.asarray(grammar._mask(State(), width))
            counts = Counter()
            left = tok.encode('{"k":"', add_special_tokens=False)
            right = tok.encode('"}', add_special_tokens=False)
            in_string = advance(State(), b'{"k":"')
            byte_ids = {b[0]: i for i, b in grammar.pieces.items() if len(b) == 1}
            self.assertEqual(len(byte_ids), 256)
            for idx, piece in grammar.pieces.items():
                try:
                    expected = piece.decode("utf-8")
                except UnicodeDecodeError:
                    # Decoding each fragment in isolation would lose information.
                    context = complete_fragment(piece)
                    if context is None:
                        # C0, C1 and F5..FF can never be valid UTF-8 bytes.
                        self.assertTrue(any(b in (192, 193) or b >= 245 for b in piece))
                        self.assertIsNone(advance(in_string, piece))
                        self.assertFalse(grammar._mask(in_string, width)[idx].item())
                        counts["invalid_utf8_rejected"] += 1
                        continue
                    head, tail, expected = context
                    state = advance(in_string, head)
                    self.assertTrue(grammar._mask(state, width)[idx].item(), (name, idx))
                    self.assertEqual(advance(state, piece + tail), in_string)
                    ids = [*left, *(byte_ids[b] for b in head), idx]
                    ids.extend(byte_ids[b] for b in tail)
                    ids.extend(right)
                    target = '{"k":"' + expected + '"}'
                    self.assertEqual(stream_text(detok, ids), target, (name, idx))
                    self.assertEqual(tok.decode(ids, clean_up_tokenization_spaces=False), target)
                    counts["exact_reassembled"] += 1
                    continue
                decoded = tok.decode([idx], clean_up_tokenization_spaces=False)
                self.assertEqual(decoded, expected, (name, idx))
                streamed = stream_text(detok, [idx])
                if streamed == expected:
                    counts["exact_single"] += 1
                else:
                    self.assertFalse(initial[idx], (name, idx))
                    # BPEStreamingDetokenizer may drop the first ASCII space,
                    # or mis-handle the zero byte in its byte lookup. Neither
                    # is a permitted first token. Literal NUL is never JSON.
                    if expected.startswith(" ") and streamed == expected[1:]:
                        counts["initial_space_trimmed"] += 1
                    elif piece == b"\x00" and streamed == "Ā":
                        counts["nul_replaced"] += 1
                    else:
                        self.fail(f"{name} {idx}: {expected!r} became {streamed!r}")
                if all(ord(c) >= 32 and c not in '"\\' for c in expected):
                    rendered = stream_text(detok, [*left, idx, *right])
                    self.assertEqual(rendered, '{"k":"' + expected + '"}', (name, idx))
                    counts["exact_in_string"] += 1
            print(f"{name} detokenization {dict(sorted(counts.items()))}", flush=True)

    def test_forced_byte_splits_and_whitespace(self):
        for name, (tok, grammar, width) in self.tokens.items():
            for text in (SPACED, DECOMPOSED, OTHERS[1], OTHERS[2], OTHERS[3]):
                with self.subTest(name=name, text=text):
                    ids = split_bytes(grammar, text)
                    self.assertEqual(len(ids), len(text.encode()))
                    self.assertEqual(stream_text(tok.detokenizer, ids), text)
                    self.assertEqual(tok.decode(ids, clean_up_tokenization_spaces=False), text)
                    self.assertIsNotNone(parse(text))
                    state = State()
                    for idx in ids:
                        self.assertTrue(grammar._mask(state, width)[idx].item())
                        state = advance(state, grammar.pieces[idx])
                    self.assertEqual(state.mode, "done")

    def test_input_normalization_is_distinct_from_stream_rendering(self):
        for name, (tok, grammar, _) in self.tokens.items():
            ids = tok.encode(DECOMPOSED, add_special_tokens=False)
            encoded = b"".join(grammar.pieces[i] for i in ids).decode("utf-8")
            self.assertIn(encoded, (DECOMPOSED, unicodedata.normalize("NFC", DECOMPOSED)))
            self.assertEqual(stream_text(tok.detokenizer, ids), encoded)
            byte_ids = split_bytes(grammar, DECOMPOSED)
            self.assertEqual(stream_text(tok.detokenizer, byte_ids), DECOMPOSED)
            print(f"{name} input NFC composition {encoded != DECOMPOSED}", flush=True)

    def test_cache_and_raw_stream_with_synthetic_logits(self):
        from mlx_lm.models.cache import make_prompt_cache, trim_prompt_cache
        from mlx_lm.sample_utils import make_sampler

        for tok, grammar, width in self.tokens.values():
            wrapper = PrefixModel.__new__(PrefixModel)
            wrapper.json_lead = False
            wrapper.model = ScriptedLogits(
                width, grammar.eos, single_id(tok, FENCE), self.forbidden_id(grammar, width)
            )
            wrapper.mx, wrapper.tok = mx, tok
            wrapper.make, wrapper.trim = make_prompt_cache, trim_prompt_cache
            wrapper.history = None
            wrapper.constraint = grammar
            wrapper.sampler = make_sampler(temp=0.0)
            turns = wrapper.model.turns
            wrapper.stream = wrapper.model.stream
            messages = [{"role": "user", "content": "ignored prompt " + FENCE + "json\n{}"}]
            cases = [
                (s, tok.encode(s, add_special_tokens=False))
                for s in (TOOLS[4], OTHERS[1], "{}", OTHERS[2], SPACED)
            ]
            cases.append((SPACED, split_bytes(grammar, SPACED)))
            cases.append((DECOMPOSED, split_bytes(grammar, DECOMPOSED)))
            cases.append(("{}\n", [single_id(tok, "{}\n")]))
            with patch("mlx_lm.generate.wired_limit", lambda *_: nullcontext()):
                for index, (target, ids) in enumerate(cases):
                    wrapper.model.ids = ids
                    raw, met = wrapper.run(messages, limit=max(128, len(ids) + 2))
                    self.assertEqual(raw, target)
                    self.assertEqual(raw.encode(), b"".join(grammar.pieces[i] for i in ids))
                    self.assertEqual(met["finish"], "stop")
                    self.assertEqual(met["output"], len(ids) + 1)
                    self.assertEqual(met["input"], met["prefilled"] + met["reused"])
                    self.assertTrue(0 < met["ttft_ms"] <= met["model_ms"])
                    self.assertEqual(met["reused"] > 0, index > 0)
                    self.assertTrue(turns[-1].closed and turns[-1].saw_eos)
                    messages.extend(
                        [{"role": "assistant", "content": raw}, {"role": "user", "content": "{}"}]
                    )
                wrapper.json_lead = True
                wrapper._lead_tokens = None
                prompt = tok.apply_chat_template(
                    messages, add_generation_prompt=True, tokenize=True
                )
                expected = tok.encode(FENCE + "json\n", add_special_tokens=False)
                wrapper.model.ids = tok.encode("{}", add_special_tokens=False)
                raw, met = wrapper.run(messages)
                self.assertEqual(raw, "{}")
                self.assertEqual(met["input"], len(prompt) + len(expected))
                self.assertEqual(met["lead_tokens"], len(expected))
                self.assertEqual(met["input"], met["reused"] + met["prefilled"])
                self.assertEqual(met["output"], len(wrapper.model.ids) + 1)
                wrapper.json_lead = False
                ids = tok.encode('{"truncated":1}', add_special_tokens=False)
                wrapper.model.ids = ids
                raw, met = wrapper.run(messages, limit=1)
                self.assertEqual(met["finish"], "length")
                self.assertFalse(turns[-1].closed)
                self.assertIsNone(parse(raw))
                self.assertEqual(raw, tok.decode(ids[:1]))
                self.assertEqual(len(turns), len(cases) + 2)  # Extra lead and cutoff probes.

    def test_bad_processor_reuse_and_vocabulary(self):
        tok, grammar, width = next(iter(self.tokens.values()))
        turn = grammar.new_turn()
        scores = mx.zeros((1, width))
        tokens = mx.array([1, 2])
        turn(tokens, scores)
        with self.assertRaises(ValueError):
            turn(tokens, scores)
        with self.assertRaises(ValueError):
            grammar.new_turn()(tokens, mx.zeros((2, width)))
        with self.assertRaises(ValueError):
            grammar.new_turn()(tokens, mx.zeros((1, 100)))
        with self.assertRaises(ValueError):
            turn(mx.array([1, 2, single_id(tok, FENCE)]), scores)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("qwen1", type=Path, metavar="QWEN1_PATH")
    parser.add_argument("qwen3", type=Path, metavar="QWEN3_PATH")
    args = parser.parse_args()
    for label, folder in vars(args).items():
        folder = folder.expanduser().resolve()
        for filename in ("config.json", "tokenizer.json"):
            if not (folder / filename).is_file():
                parser.error(f"Missing local file {folder / filename}")
        TokenizerTests.folders[label] = folder
    unittest.main(argv=[parser.prog], verbosity=2)


if __name__ == "__main__":
    main()
