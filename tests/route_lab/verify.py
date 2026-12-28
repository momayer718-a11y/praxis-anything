"""Single corrective turn after a claim/receipt mismatch. No tool re-execution."""

import json
import sys
import tempfile
from pathlib import Path
from time import perf_counter

from bench import SYS, exact, execute, parse
from fixtures import case, compact
from local_model import LocalModel

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from route_claims import conflicts  # noqa: E402


def checks():
    proof = dict(complete=True, count=1, fields={"/id": "007"})
    assert conflicts(proof, dict(n=1, id="007"), dict(n="count", id="/id")) == []
    assert conflicts(proof, dict(n=True), dict(n="count")) == ["n"]
    assert conflicts(proof, dict(n=1.0), dict(n="count")) == ["n"]
    assert conflicts(proof, dict(n=1), dict(n="/absent")) is None
    assert conflicts(dict(complete=False, count=1), dict(n=1), dict(n="count")) is None
    assert (
        conflicts(
            dict(terminal=True, error="invalid_json"),
            dict(error="invalid_json"),
            dict(error="error"),
        )
        == []
    )
    assert conflicts(proof, dict(id="7"), dict(id="/id")) == ["id"]


def infer(model, goal, receipt):
    history = [
        dict(role="system", content=SYS),
        dict(role="user", content=goal),
        dict(role="user", content="本地工具证据 " + compact(receipt)),
    ]
    calls = []
    for _ in range(2):
        text, metrics = model.run(history)
        answer = parse(text)
        bad = conflicts(receipt, answer, {"count": "count", "receipt": "/latest/receipt"})
        calls.append(dict(answer=answer, conflicts=bad, metrics=metrics))
        if not bad:
            break
        history.extend(
            [
                dict(role="assistant", content=text),
                dict(
                    role="user",
                    content="核对发现以下字段与原始工具证据不一致："
                    + compact(bad)
                    + "。请按原始证据重新输出完整 JSON，禁止调用工具。",
                ),
            ]
        )
    return calls


def run(binary, model):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for seed in [705, *range(901, 919)]:
            datum = case("combined", seed)
            (root / "input").write_bytes(datum.data)
            start = perf_counter()
            receipt = execute(binary, ["route", "input", "--query", compact(datum.need)], root)
            seconds = perf_counter() - start
            calls = infer(model, datum.goal, receipt)
            for x in calls:
                x["correct"] = exact(x["answer"], datum.answer)
            print(
                json.dumps(
                    dict(
                        seed=seed,
                        calls=calls,
                        tool_ms=1000 * seconds,
                        accepted=calls[-1]["conflicts"] == [],
                    )
                ),
                flush=True,
            )


if __name__ == "__main__":
    checks()
    if len(sys.argv) > 1:
        model = LocalModel(Path(sys.argv[2]).resolve())
        model.run([dict(role="user", content="只回复 OK")], 16)
        run(Path(sys.argv[1]).resolve(), model)
