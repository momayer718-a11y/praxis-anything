"""Separate transfer study on previously unused final-item questions.

Compare the frozen host, a whole-read-first control and the explicit
endpoint helper under identical model menus. An item located by guessing
an array index cannot establish that it is the last element.
"""

import argparse
import json
import random
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import endpoint_inputs
from bench import exact
from engineering import episode
from fixtures import compact
from focus_study import LoggedHost
from heldout import sha
from receipts import lookup
from summary import read_rows, summarize
from transcript import RecordTurns, ReplayTurns, fingerprint, check_turns

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import route_endpoints

ARMS = ("prior", "full", "auto")
SHARED = ("manual", "auto")


class EndpointExperiment(LoggedHost):
    def __init__(self, arm):
        super().__init__("auto" if arm != "full" else "full")
        self.enabled = arm == "auto"
        self.endpoint = None

    def invoke(self, binary, path, mode, value):
        if self.enabled and mode == "--hint":
            receipt, self.endpoint = route_endpoints.prefetch(
                self.base,
                binary,
                path,
                value,
                allow_document=True,
                allow_endpoint=True,
                allow_pair=True,
            )
            if receipt.get("complete") is True:
                return receipt
            # All inputs in this study have already been granted full access.
            # Keep the pre-existing plan on an unsupported request. This is
            # never a generic fallback for restricted paths in a real host.
            if self.endpoint["status"] in {
                "path",
                "no_pair_grant",
                "no_grant",
                "invalid_or_unavailable",
            }:
                return receipt
        return super().invoke(binary, path, mode, value)

    def present(self, receipt):
        return route_endpoints.present(self.base, receipt)


class SharedTool(EndpointExperiment):
    """Both arms can request the same endpoint lookup with the same limits.

    The automatic arm's only head start is the attempt to interpret an
    endpoint request. A miss falls through to the identical planning prompt.
    """

    def menu(self, path, goal):
        return self.base.menu(path, goal) + (
            '\n{"op":"edge","take":"last"} 取数组最后一项和长度。'
            '要第一项和最后一项时用 {"op":"edge","take":"both"}。'
        )

    def start(self, messages, has_evidence, path=None):
        if has_evidence:
            return
        n = path.stat().st_size
        limit = f"文件有 {n} 字节，超出 read 上限，请选 edge 或 json。" if n > 4096 else ""
        messages.append(
            dict(role="user", content=limit + "尚未读取文件。请先选一个工具，只输出请求 JSON。")
        )

    def invoke(self, binary, path, mode, value):
        if mode == "--hint":
            assert self.enabled
            ev, self.endpoint = route_endpoints.prefetch(
                self.base,
                binary,
                path,
                value,
                allow_document=True,
                allow_endpoint=True,
                allow_pair=True,
            )
            return ev
        request = json.loads(value)
        if request.get("op") != "edge":
            return self.base.invoke(binary, path, mode, value)
        if set(request) != {"op", "take"} or request["take"] not in ("last", "both"):
            return {"error": "bad_edge"}
        phrase = "末项" if request["take"] == "last" else "首尾两项"
        ev, trace = route_endpoints.prefetch(
            self.base,
            binary,
            path,
            phrase,
            allow_document=True,
            allow_endpoint=True,
            allow_pair=True,
        )
        if not ev.get("complete"):
            return {"error": trace["status"]}
        return ev


def evidence(item, actions):
    raw = item["raw"]
    doc = json.loads(raw)
    root = "/" + item["proof"][0].split("/")[1]
    rows = lookup(doc, root)
    assert isinstance(rows, list) and len(rows) >= 2
    for action in actions:
        ev = action["result"]
        if ev.get("complete") is not True:
            continue
        # Only count values actually presented by the relevant adapter.
        if ev.get("route") == "inline":
            if ev.get("text") == raw:
                return True
            continue
        fields = ev.get("fields")
        if not isinstance(fields, dict):
            continue
        if ev.get("route") in ("project", "fused"):
            if root in fields and fingerprint(fields[root]) == fingerprint(rows):
                return True
            if "" in fields and fingerprint(fields[""]) == fingerprint(doc):
                return True
            continue
        if ev.get("route") != "array_endpoint":
            continue
        if (
            ev.get("array") != root
            or type(ev.get("length")) is not int
            or ev["length"] != len(rows)
        ):
            continue
        positions = {"last": len(rows) - 1}
        if not isinstance(ev.get("positions"), dict):
            continue
        if item["block"] == 2 or "first" in (ev.get("positions") or {}):
            positions["first"] = 0
        if fingerprint(ev.get("positions")) != fingerprint(positions):
            continue
        if not all(any(p == f or p.startswith(f + "/") for f in fields) for p in item["proof"]):
            continue
        allowed = {f"{root}/{index}" for index in positions.values()} | set(item["proof"])
        if not set(fields) <= allowed:
            continue
        if all(fingerprint(lookup(doc, f)) == fingerprint(value) for f, value in fields.items()):
            return True
    return False


def grade(item, row):
    valid = evidence(item, row["actions"])
    correct = exact(row["answer"], item["expected"])
    return {
        "proof": valid,
        "correct": correct,
        "passed": valid and correct,
        "strict_passed": valid and correct and not any(v["unwrapped"] for v in row["turns"]),
    }


def schedule(work, order, mirror, arms=ARMS):
    indexed = list(enumerate(work))
    random.Random((283, 5303, 7919)[order - 1]).shuffle(indexed)
    for index, item in indexed:
        step = -1 if (index + mirror) % 2 else 1
        start = index + order - 1 + (int(mirror) if arms == SHARED else 0)
        for j in range(len(arms)):
            yield item, arms[(start + j * step) % len(arms)]


def preflight(binary, path, work):
    counts = {}
    assert len(work) == len({t["sha256"] for t in work}) and len(work) in (4, 16)
    for item in work:
        path.write_text(item["raw"])
        assert sha(path.read_bytes()) == item["sha256"]
        host = EndpointExperiment("auto")
        ev = host.invoke(binary, path, "--hint", item["goal"])
        status = host.endpoint["status"]
        counts[status] = counts.get(status, 0) + 1
        if ev.get("route") == "array_endpoint":
            assert len(compact(ev).encode()) <= 512
            assert evidence(item, [{"result": ev}])
            # A selected last element alone does not establish length.
            assert not evidence(item, [{"result": dict(ev, length=ev["length"] + 1)}])
            assert not evidence(item, [{"result": dict(ev, positions={})}])
            assert not evidence(item, [{"result": dict(ev, fields={**ev["fields"], "/wrong": 0})}])
            assert not evidence(item, [{"result": dict(ev, array="/wrong")}])
        doc = json.loads(item["raw"])
        root = "/" + item["proof"][0].split("/")[1]
        parent = {root: lookup(doc, root)}
        forged = dict(complete=True, route="inline", text="{", fields=parent)
        assert not evidence(item, [{"result": forged}])
        assert evidence(item, [{"result": dict(complete=True, route="project", fields=parent)}])
        assert evidence(item, [{"result": dict(complete=True, route="project", fields={"": doc})}])
        requested = compact({"op": "json", "fields": item["proof"]})
        direct = host.base.invoke(binary, path, "--query", requested)
        assert direct.get("complete") is True
        assert fingerprint(direct["fields"]) == fingerprint(
            dict(zip(item["proof"], item["expected"].values()))
        )
        assert not evidence(item, [{"result": direct}])
        a, b = SharedTool("manual"), SharedTool("auto")
        assert a.menu(path, item["goal"]) == b.menu(path, item["goal"])
        req = compact({"op": "edge", "take": "both" if item["block"] == 2 else "last"})
        both = a.invoke(binary, path, "--query", req)
        assert evidence(item, [{"result": both}])
        assert both == b.invoke(binary, path, "--query", req)
        if ev.get("route") == "array_endpoint":
            assert fingerprint(ev) == fingerprint(both)
        else:
            assert b.invoke(binary, path, "--hint", item["goal"]).get("reason") == "needs_query"
        assert not a.invoke(
            binary, path, "--query", compact({"op": "edge", "take": "last", "path": "elsewhere"})
        ).get("complete")
    print("Validated", len(work), "fixed inputs", counts)
    for arms in (ARMS, SHARED):
        n = len(arms)
        for mirror in (False, True):
            orders = [list(schedule(work, i, mirror, arms)) for i in range(1, n + 1)]
            for item in work:
                for arm in arms:
                    assert sorted(
                        j % n
                        for order in orders
                        for j, (q, a) in enumerate(order)
                        if q is item and a == arm
                    ) == list(range(n))


def replay(binary, path, work, source, arms):
    data = read_rows(source)
    assert len(data) == len(arms) * len(work) and set(summarize(data)["metrics"]) == set(arms)
    first = data[0]
    assert first["order"] in range(1, len(arms) + 1)
    for row, (item, arm) in zip(
        data, schedule(work, first["order"], first["mirror"], arms), strict=True
    ):
        assert row["shared_tool"] == (arms == SHARED)
        assert (row["order"], row["mirror"]) == (first["order"], first["mirror"])
        assert (row["arm"], row["seed"], row["kind"]) == (arm, item["block"], item["kind"])
        path.write_text(item["raw"])
        assert row["sha256"] == sha(path.read_bytes()) and row["size"] == path.stat().st_size
        host = (SharedTool if arms == SHARED else EndpointExperiment)(arm)
        if arm in ("prior", "auto"):
            assert row["actions"][0]["mode"] == "--hint"
        elif arm == "full" and row["size"] <= 4096:
            assert row["actions"][0]["query"] == compact({"op": "read"})
        log = ReplayTurns(row["turns"])
        rebuilt = episode(binary, path, item["goal"], "auto" if arm == "prior" else arm, log, host)
        check_turns(row, rebuilt, log)
        assert sha(path.read_bytes()) == item["sha256"]
        assert row["extra_read"] == host.trace and row["endpoint"] == host.endpoint
        assert all(row[k] == v for k, v in grade(item, row).items())
    print(source.name, len(data), "verified")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", type=Path, required=True)
    ap.add_argument("--folder", type=Path, required=True)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--old", type=Path)
    mode.add_argument(
        "--regression",
        action="store_true",
        help="Run the 4 prior endpoint questions using the original held-out folder.",
    )
    ap.add_argument("--model", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--order", type=int, choices=[1, 2, 3], default=1)
    ap.add_argument("--mirror", action="store_true")
    ap.add_argument("--replay", nargs="+", type=Path)
    mode.add_argument(
        "--shared-tool",
        action="store_true",
        help="Two orders, identical endpoint operation available to both arms.",
    )
    opts = ap.parse_args()
    arms = SHARED if opts.shared_tool else ARMS
    if opts.order > len(arms):
        ap.error("Use two orders for --shared-tool")
    binary = opts.binary.resolve(strict=True)
    if opts.old:
        endpoint_inputs.freeze(opts.old.resolve(strict=True), opts.folder)
    load = endpoint_inputs.regression if opts.regression else endpoint_inputs.tasks
    work = list(load(opts.folder))
    assert len(work) == (4 if opts.regression else 16)
    with TemporaryDirectory() as tmp:
        path = Path(tmp).resolve() / "input.json"
        preflight(binary, path, work)
        if opts.replay:
            for source in opts.replay:
                replay(binary, path, work, source, arms)
            return
        if not opts.model:
            return
        if not opts.out:
            ap.error("--model requires --out")
        from prefix import PrefixModel

        llm = PrefixModel(opts.model.resolve(strict=True))
        for n in (1, 220, 30):
            llm.run([{"role": "user", "content": "仅回复 OK。" + "历史值=8。" * n}], 16)
        with opts.out.open("x") as log:
            for item, arm in schedule(work, opts.order, opts.mirror, arms):
                path.write_text(item["raw"])
                active = (SharedTool if opts.shared_tool else EndpointExperiment)(arm)
                row = episode(
                    binary,
                    path,
                    item["goal"],
                    "auto" if arm == "prior" else arm,
                    RecordTurns(llm),
                    active,
                )
                assert sha(path.read_bytes()) == item["sha256"]
                row.update(grade(item, row))
                row.update(
                    arm=arm,
                    shared_tool=opts.shared_tool,
                    seed=item["block"],
                    kind=item["kind"],
                    sha256=item["sha256"],
                    size=path.stat().st_size,
                    staged=True,
                    aware=True,
                    order=opts.order,
                    mirror=opts.mirror,
                    endpoint=active.endpoint,
                    extra_read=active.trace,
                )
                for a in row["actions"]:
                    ev = a.pop("result")
                    a["route"] = ev.get("route") or ev.get("reason") or ev.get("error")
                    a["evidence_sha256"] = fingerprint(ev)
                print(compact(row), file=log, flush=True)
                print(
                    item["kind"],
                    arm,
                    row["proof"],
                    row["correct"],
                    row["input"] + row["output"],
                    round(row["wall_ms"]),
                    flush=True,
                )


if __name__ == "__main__":
    main()
