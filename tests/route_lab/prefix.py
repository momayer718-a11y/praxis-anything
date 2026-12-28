"""Exact MLX prefix reuse within a single conversation only."""

from time import perf_counter

from local_model import LocalModel


class PrefixModel(LocalModel):
    def __init__(self, folder, *, json_object=False):
        super().__init__(folder)
        from mlx_lm.models.cache import make_prompt_cache, trim_prompt_cache

        self.make = make_prompt_cache
        self.trim = trim_prompt_cache
        self.history = None
        self.constraint = None
        self.json_lead = False
        self._lead_tokens = None
        if json_object:
            from strict_decode import ObjectConstraint

            self.constraint = ObjectConstraint(self.tok)

    def run(self, messages, limit=128):
        start = perf_counter()
        ids = list(
            self.tok.apply_chat_template(messages, add_generation_prompt=True, tokenize=True)
        )
        # A fixed assistant prefix can condition generation. It is a charged
        # part of the prompt and is never included in or removed from output.
        if self.json_lead:
            if self.constraint is None:
                raise ValueError("the JSON lead requires object decoding")
            if self._lead_tokens is None:
                lead = "```json\n"
                encoded = self.tok.encode(lead, add_special_tokens=False)
                if not encoded or self.tok.decode(encoded) != lead:
                    raise ValueError("assistant lead must round-trip")
                self._lead_tokens = tuple(encoded)
            ids.extend(self._lead_tokens)
        if messages is not self.history:
            self.history = messages
            self.prefix = []
            self.cache = self.make(self.model)
        common = 0
        for old, new in zip(self.prefix, ids[:-1]):
            if old != new:
                break
            common += 1
        discard = len(self.prefix) - common
        if discard:
            assert self.trim(self.cache, discard) == discard
        assert all(layer.offset == common for layer in self.cache)
        delta = ids[common:]
        output, tokens = [], []
        options = {}
        if self.constraint is not None:
            options["logits_processors"] = [self.constraint.new_turn()]
        for step in self.stream(
            self.model,
            self.tok,
            prompt=delta,
            sampler=self.sampler,
            prompt_cache=self.cache,
            max_tokens=limit,
            **options,
        ):
            if not tokens:
                first = perf_counter()
            output.append(step.text)
            tokens.append(step.token)
        self.mx.synchronize()
        end = perf_counter()
        assert step.prompt_tokens == len(delta) and step.generation_tokens == len(tokens)
        full = ids + tokens
        n = self.cache[0].offset
        assert n in (len(full) - 1, len(full)) and all(layer.offset == n for layer in self.cache)
        self.prefix = full[:n]
        stats = {
            "input": len(ids),
            "reused": common,
            "prefilled": step.prompt_tokens,
            "output": len(tokens),
            "finish": step.finish_reason,
            "ttft_ms": round(1000 * (first - start), 3),
            "model_ms": round(1000 * (end - start), 3),
        }
        if self.json_lead:
            stats["lead_tokens"] = len(self._lead_tokens)
        return "".join(output), stats
