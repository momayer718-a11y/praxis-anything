"""Paired error receipt ablation; same prompt and identical corrupted file."""

import random
import sys
import tempfile
from argparse import Namespace
from pathlib import Path

from bench import episode, exact
from fixtures import case, compact
from local_model import LocalModel


def main():
    base, old, new, folder = [Path(x).resolve() for x in sys.argv[1:]]
    model = LocalModel(folder)
    model.run([dict(role="user", content="只输出一个数字 1")], 16)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for seed in range(701, 707):
            data = case("invalid", seed)
            (root / "input").write_bytes(data.data)
            arms = [("v1", old), ("v2", new)]
            random.Random(seed).shuffle(arms)
            for version, binary in arms:
                item = episode(
                    Namespace(old=base, new=binary, cap=3072),
                    root,
                    "auto",
                    data.goal,
                    data.need,
                    model,
                )
                item.update(
                    arm=version,
                    seed=seed,
                    kind="invalid",
                    passed=exact(item["answer"], data.answer)
                    and item["actions"][0]["route"] == "invalid_json",
                )
                print(compact(item), flush=True)


if __name__ == "__main__":
    main()
