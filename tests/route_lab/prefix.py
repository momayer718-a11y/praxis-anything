"""Exact MLX prefix reuse within a single conversation only."""

from time import perf_counter

from local_model import LocalModel


class PrefixModel(LocalModel):
    def __init__(self, folder):
        super().__init__(folder)
        from mlx_lm.models.cache import make_prompt_cache, trim_prompt_cache

        self.make = make_prompt_cache
        self.trim = trim_prompt_cache
        self.history = None

    def run(self, messages, limit=128):
        start = perf_counter()
        ids = list(
            self.tok.apply_chat_template(messages, add_generation_prompt=True, tokenize=True)
        )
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
        for step in self.stream(
            self.model,
            self.tok,
            prompt=delta,
            sampler=self.sampler,
            prompt_cache=self.cache,
            max_tokens=limit,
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
        return "".join(output), dict(
            input=len(ids),
            reused=common,
            prefilled=step.prompt_tokens,
            output=len(tokens),
            finish=step.finish_reason,
            ttft_ms=round(1000 * (first - start), 3),
            model_ms=round(1000 * (end - start), 3),
        )
