"""Check prompt-prefix reuse and strict task isolation with real MLX output."""

import sys
from pathlib import Path

from prefix import PrefixModel


def check(folder):
    model = PrefixModel(folder)
    h = [dict(role="system", content="只回答数字"), dict(role="user", content="10加7")]
    first, a = model.run(h, 24)
    assert not a["reused"]
    h.extend([dict(role="assistant", content=first), dict(role="user", content="再加5")])
    second, b = model.run(h, 24)
    assert b["reused"] >= a["input"] and b["prefilled"] < b["input"]
    third, c = model.run(list(h), 24)
    assert not c["reused"]
    print("warm", b["prefilled"], "cold", c["prefilled"], "same response", second == third)
    assert b["input"] == c["input"] and second == third


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
