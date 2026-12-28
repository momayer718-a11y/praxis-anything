"""Compare the public host entry point with all 72 controlled first reads."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import field_inputs
import window_host
from route_host import Host, compact
from route_window import prefetch, present


def main(binary):
    host = Host()
    checked = 0
    changed = 0
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        folder = root / "corpus"
        field_inputs.freeze(binary, folder)
        path = root / "receipt.json"
        for item in field_inputs.tasks(folder):
            path.write_bytes(item["raw"].encode("utf-8"))
            goal = item["goal"]
            evidence = []
            for policy, arm in (("size", "static"), ("task", "auto")):
                lab = window_host.Comparison(arm)
                expected = lab.invoke(binary, path, "--hint", goal)
                result, trace = prefetch(
                    host, binary, path, goal, policy=policy, allow_document=True,
                    allow_item=True, allow_middle=True, allow_pair=True,
                    allow_metadata=True, allow_inline=True, allow_window=True,
                )
                assert compact(result) == compact(expected), (item["kind"], policy, trace)
                visible = present(host, result)
                assert lab.left == 1 and visible and lab.present(expected).startswith(visible)
                checked += 1
                evidence.append(visible)
            changed += evidence[0] != evidence[1]
    assert (checked, changed) == (72, 10)
    print("72 first reads matched the controlled policies. 10 of 36 questions changed evidence.")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
