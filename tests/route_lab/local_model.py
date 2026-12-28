"""Local MLX only. No tools are executed by this module."""

import os
from time import perf_counter

os.environ.update(
    HF_HUB_OFFLINE="1",
    TRANSFORMERS_OFFLINE="1",
    HF_HUB_DISABLE_TELEMETRY="1",
    TOKENIZERS_PARALLELISM="false",
)


class LocalModel:
    def __init__(self, folder):
        import mlx.core as mx
        from mlx_lm import load, stream_generate
        from mlx_lm.sample_utils import make_sampler

        self.model, self.tok = load(str(folder), tokenizer_config={"trust_remote_code": False})
        self.stream = stream_generate
        self.mx = mx
        self.sampler = make_sampler(temp=0.0)

    def run(self, messages, limit=128):
        start = perf_counter()
        ids = self.tok.apply_chat_template(messages, add_generation_prompt=True, tokenize=True)
        tokens = []
        output = []
        first = None
        for step in self.stream(
            self.model, self.tok, prompt=ids, sampler=self.sampler, max_tokens=limit
        ):
            if first is None:
                first = perf_counter()
            output.append(step.text)
            tokens.append(step.token)
        self.mx.synchronize()
        end = perf_counter()
        assert step.prompt_tokens == len(ids) and step.generation_tokens == len(tokens)
        return "".join(output), dict(
            input=len(ids),
            output=len(tokens),
            finish=step.finish_reason,
            ttft_ms=round(1000 * (first - start), 3),
            model_ms=round(1000 * (end - start), 3),
        )


if __name__ == "__main__":
    import sys

    llm = LocalModel(sys.argv[1])
    for n in [13, 27]:
        print(
            llm.run([dict(role="user", content=f"只输出计算结果，{n} 加 8 等于几？")], 32),
            flush=True,
        )
