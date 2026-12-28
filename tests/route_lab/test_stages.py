"""Check that fallback presents identical errors before comparing model results."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from engineering import Host, episode


class Transcript:
    def __init__(self):
        self.inputs = []

    def run(self, messages):
        self.inputs.append([dict(x) for x in messages])
        responses = ['{"op":"read"}', '{"op":"json","fields":["/value"]}', '{"n":7}']
        return responses[len(self.inputs) - 1], dict(input=1, output=1, model_ms=0)


def check(binary):
    host = Host(allow_inline=True, allow_names=True, allow_small_json=True, explicit_stages=True)
    with TemporaryDirectory() as d:
        path = Path(d).resolve() / "input.json"
        for pad in ["a" * 6000, '" ' * 1600]:
            path.write_text(json.dumps(dict(value=7, noise=pad), ensure_ascii=False))
            traces = []
            for arm in ["manual", "full", "names", "auto"]:
                model = Transcript()
                row = episode(binary, path, '需要哪一个数字。返回 {"n":整数}。', arm, model, host)
                assert row["answer"] == {"n": 7}
                assert "output_limit" in model.inputs[1][-1]["content"]
                assert len(model.inputs) == 3
                traces.append(model.inputs)
            assert all(log == traces[0] for log in traces)
        # The second case below fits the raw cap but fails after escaping.
        path.write_text(json.dumps(dict(value=7, noise='"' * 1550)))
        assert path.stat().st_size < 4096
        manual = Transcript()
        full = Transcript()
        q = '取回特定的数值。返回 {"n":整数}。'
        episode(binary, path, q, "manual", manual, host)
        row = episode(binary, path, q, "full", full, host)
        assert len(row["actions"]) == 3
        assert row["actions"][0]["result"]["reason"] == "output_limit"
        assert manual.inputs == full.inputs
        assert "output_limit" in full.inputs[1][-1]["content"]
    print("Planning prompts and real query errors match on oversized or escaped files.")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve(strict=True))
