"""CPU-only checks: python3 -B tests/route_lab/check_choice.py QWEN1_PATH QWEN3_PATH."""

import argparse
import json
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import check_json_decoder as base
import mlx.core as mx
from choice_decode import MAX_BYTES, MAX_TOKENS, ChoiceConstraint
from fixtures import compact
from prefix import PrefixModel


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("Expected ValueError, not a partial choice set")


def check(folder):
    from mlx_lm.models.cache import make_prompt_cache, trim_prompt_cache
    from mlx_lm.sample_utils import make_sampler
    from mlx_lm.tokenizer_utils import load

    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    width = config["vocab_size"]
    tok = load(
        folder,
        {"local_files_only": True, "trust_remote_code": False},
        eos_token_ids=config["eos_token_id"],
    )
    grammar = base.ObjectConstraint(tok)

    def ids(obj):
        return tok.encode(compact(obj), add_special_tokens=False)

    objects = [
        {},
        {"k": 2},
        {"k": 21},
        {"k": False},
        {"k": 0},
        {"k": 0.0},
        {"k": "0"},
        {"引": "/键/0"},
        {"甲": [None, '𠮷 🚦\n"\\', {}]},
    ]
    choice = ChoiceConstraint(grammar, tok, objects + [{}, {"k": 2}])
    assert choice.count == len(objects) - 1
    assert ChoiceConstraint(grammar, tok, [{}]).count == 0
    assert ChoiceConstraint(grammar, tok, [{"n": i} for i in range(256)]).count == 256

    # At every prefix accept exactly the union of outgoing edges. Change the
    # preferred continuation on every step to check that scores remain live.
    paths = [ids(obj) + [grammar.eos] for obj in objects]
    for path in paths:
        turn = choice.new_turn()
        for j, wanted in enumerate(path):
            legal = {s[j] for s in paths if len(s) > j and s[:j] == path[:j]}
            scores = mx.zeros((1, width), dtype=mx.bfloat16)
            scores[0, wanted] = j + 1
            masked = turn(mx.array([grammar.eos, *path[:j]]), scores)
            assert masked.dtype == scores.dtype
            assert mx.sum(mx.isfinite(masked)).item() == len(legal)
            assert all(masked[0, i].item() == scores[0, i].item() for i in legal)
        turn(mx.array([grammar.eos, *path]), scores)
        assert turn.closed and turn.saw_eos
        reject(turn, mx.array([grammar.eos, *path, grammar.eos]), scores)

    no_empty = ChoiceConstraint(grammar, tok, objects[1:]).new_turn()
    masked = no_empty(mx.array([7]), scores)
    assert not mx.isfinite(masked[0, ids({})[0]]).item()
    reject(no_empty, mx.array([7, grammar.eos]), scores)
    reject(choice.new_turn(), mx.array([7]), mx.zeros((1, 10)))

    digits = "1" * (MAX_TOKENS + 1 - len(ids({"k": "1"})))
    boundary = {"k": digits}
    assert len(ids(boundary)) == MAX_TOKENS
    assert ChoiceConstraint(grammar, tok, [boundary]).count == 1
    for bad in (
        None,
        [1],
        {1: "key"},
        {"x": (1,)},
        {"x": float("nan")},
        {"x": "\ud800"},
        {"x": tok.eos_token},
        {"x": "e\u0301"},
        {"k": digits + "1"},
        {"k": "x" * MAX_BYTES},
    ):
        reject(ChoiceConstraint, grammar, tok, [{}, {"valid": True}, bad])
    for bad_list in ([], {}, (boundary,), [{}] * 257):
        reject(ChoiceConstraint, grammar, tok, bad_list)

    # Use the actual prefix, cache and streaming pipeline with synthetic logits.
    host = PrefixModel.__new__(PrefixModel)
    host.json_lead = False
    host.mx, host.tok, host.history = mx, tok, None
    host.make, host.trim = make_prompt_cache, trim_prompt_cache
    host.sampler = make_sampler(temp=0.0)
    host.constraint = ChoiceConstraint(grammar, tok, [*objects, boundary])
    blocked = base.TokenizerTests.forbidden_id(grammar, width)
    host.model = base.ScriptedLogits(width, grammar.eos, base.single_id(tok, base.FENCE), blocked)
    host.stream = host.model.stream
    messages = [{"role": "user", "content": base.FENCE + "json\n{}"}]
    with patch("mlx_lm.generate.wired_limit", lambda *_: nullcontext()):
        for n, obj in enumerate([*objects, boundary, objects[1]]):
            host.model.ids = ids(obj)
            reply, met = host.run(messages)
            assert reply == compact(obj) and met["finish"] == "stop"
            assert met["output"] == len(host.model.ids) + 1
            assert met["input"] == met["reused"] + met["prefilled"]
            assert (met["reused"] > 0) == (n > 0)
            assert host.model.turns[-1].saw_eos
            messages.extend(
                [{"role": "assistant", "content": reply}, {"role": "user", "content": "?"}]
            )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("qwen1", type=Path, metavar="QWEN1_PATH")
    parser.add_argument("qwen3", type=Path, metavar="QWEN3_PATH")
    for name, path in vars(parser.parse_args()).items():
        check(path.expanduser().resolve())
        print(name, "choice checks passed", flush=True)
