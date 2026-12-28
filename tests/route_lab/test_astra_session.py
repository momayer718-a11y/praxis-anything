"""No account or model calls. Empty, malformed and crossed evidence must fail."""

import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import astra_session
import receipt_packets as packets
from fixtures import compact
from source_view import Reader


def trace(reply):
    usage = {
        "inputTokens": 100,
        "outputTokens": 20,
        "totalTokens": 120,
        "cachedInputTokens": 80,
        "reasoningOutputTokens": 2,
    }
    return {
        "usage": [{"total": usage, "last": usage.copy()}],
        "model": packets.MODEL,
        "provider": "openai",
        "settings": [[packets.MODEL, "low"]],
        "requested_effort": "low",
        "isolated": True,
        "status": "completed",
        "messages": [{"phase": "final_answer", "text": reply}],
    }


def rows():
    raw = compact({"lines": [{"line": 7, "text": "same"}]})
    return [
        {
            "kind": f"q{i}",
            "block": 1,
            "sha256": "for_test",
            "raw": raw,
            "expected": {"n": 7},
            "proof": ["/lines/0/line"],
            "requires_last": True,
        }
        for i in (1, 2, 3)
    ]


def event(method, **params):
    return {"method": method, "params": params}


def tool_call(**params):
    data = {
        "threadId": "here",
        "turnId": "now",
        "callId": "call-1",
        "tool": "read_receipt",
        "arguments": {"id": "r1"},
    }
    data.update(params)
    return {"id": 8, **event("item/tool/call", **data)}


def opened(thread="here"):
    return {
        "id": 1,
        "result": {
            "model": packets.MODEL,
            "modelProvider": "openai",
            "thread": {"id": thread, "ephemeral": True, "turns": []},
            "isolatedDynamicTools": True,
        },
    }


START = {"id": 2, "result": {"turn": {"id": "now"}}}
DONE = event("turn/completed", threadId="here", turn={"id": "now", "status": "completed"})
TOOLS = [{"name": "read_receipt", "type": "function"}]


def settings(thread="here"):
    return event(
        "thread/settings/updated",
        threadId=thread,
        threadSettings={"model": packets.MODEL, "effort": "low"},
    )


def scripted(*events):
    calls = []

    def callback(name, args):
        calls.append((name, args))
        return True, "visible"

    stream = io.StringIO("".join(compact(e) + "\n" for e in events))
    process = SimpleNamespace(stdout=stream, stdin=io.StringIO())
    return astra_session.Session(process, callback, retired={"old"}), calls


class Protocol(unittest.TestCase):
    def test_bound_warm_session(self):
        usage = trace("{}")["usage"][0]
        session, calls = scripted(
            event("thread/closed", threadId="old"),
            settings(),
            opened(),
            START,
            tool_call(),
            event("thread/tokenUsage/updated", threadId="here", turnId="now", tokenUsage=usage),
            event(
                "item/completed",
                threadId="here",
                turnId="now",
                item={"type": "agentMessage", "phase": "final_answer", "text": "{}"},
            ),
            DONE,
            {"id": 3, "result": {"status": "unsubscribed"}},
        )
        session.start(TOOLS, packets.MODEL, "low")
        recorded = session.complete("question")
        self.assertEqual(astra_session.validate(recorded), usage["total"])
        self.assertEqual(recorded["messages"], trace("{}")["messages"])
        self.assertEqual(calls, [("read_receipt", {"id": "r1"})])
        session.request("thread/unsubscribe", threadId="here")
        wire = [json.loads(s) for s in session.process.stdin.getvalue().splitlines()]
        self.assertEqual([r["id"] for r in wire], [1, 2, 8, 3])
        self.assertEqual(wire[1]["params"]["input"], [{"type": "text", "text": "question"}])
        self.assertTrue(wire[2]["result"]["success"])
        with self.assertRaises(RuntimeError):
            session.complete("second turn")

    def test_no_tool_during_handshakes_or_after_completion(self):
        for events in (
            [tool_call(), opened(), START, DONE],
            [opened(), tool_call(), START, DONE],
            [opened(), START, DONE, tool_call(), {"id": 3, "result": {}}],
        ):
            session, calls = scripted(*events)
            with self.assertRaises(RuntimeError):
                session.start(TOOLS, packets.MODEL, "low")
                session.complete("question")
                session.request("thread/unsubscribe", threadId="here")
            self.assertFalse(calls)

    def test_only_bound_and_declared_tool(self):
        invalid = [
            tool_call(threadId="old"),
            tool_call(threadId="foreign"),
            tool_call(turnId="foreign"),
            tool_call(turnId=None),
            tool_call(callId=""),
            tool_call(tool="other"),
            tool_call(namespace="unexpected"),
            dict(tool_call(), id=None),
            dict(tool_call(), id=True),
        ]
        for field in ("threadId", "turnId", "callId"):
            payload = tool_call()
            del payload["params"][field]
            invalid.append(payload)
        no_id = tool_call()
        del no_id["id"]
        invalid.append(no_id)
        for payload in invalid:
            with self.subTest(payload=payload):
                session, calls = scripted(opened(), START, payload, DONE)
                session.start(TOOLS, packets.MODEL, "low")
                with self.assertRaises(RuntimeError):
                    session.complete("question")
                self.assertFalse(calls)

    def test_duplicate_request_does_not_spend_twice(self):
        for repeat in (tool_call(), dict(tool_call(callId="same"), id=9)):
            session, calls = scripted(opened(), START, tool_call(callId="same"), repeat, DONE)
            session.start(TOOLS, packets.MODEL, "low")
            with self.assertRaises(RuntimeError):
                session.complete("question")
            self.assertEqual(len(calls), 1)

    def test_changed_live_settings_block_the_next_tool(self):
        for change in ({"model": "other"}, {"effort": "high"}):
            update = settings()
            update["params"]["threadSettings"].update(change)
            session, calls = scripted(opened(), START, update, tool_call(), DONE)
            session.start(TOOLS, packets.MODEL, "low")
            with self.assertRaises(RuntimeError):
                session.complete("question")
            self.assertFalse(calls)

    def test_id_and_settings_binding(self):
        for events in (
            [dict(opened(), id=True)],
            [opened("old")],
            [opened("")],
            [settings("someone-else"), opened()],
            [settings("old"), opened()],
            [opened(), {"id": 2, "result": {"turn": {"id": None}}}],
            [opened(), START, event("turn/completed", turn={"id": "now", "status": "completed"})],
            [opened(), START, event("thread/tokenUsage/updated", threadId="here", tokenUsage={})],
            [
                opened(),
                START,
                event("item/completed", turnId="now", item={"type": "agentMessage"}),
            ],
            [opened(), START, {"id": None, "result": {}}],
        ):
            session, calls = scripted(*events, DONE)
            with self.assertRaises(RuntimeError):
                session.start(TOOLS, packets.MODEL, "low")
                session.complete("question")
            self.assertFalse(calls)


class Sessions(unittest.TestCase):
    def test_private_tool_scope(self):
        for payload in [
            {"id": 3, "method": "item/tool/call", "params": {"namespace": "unexpected"}},
            {"id": 9, "method": "other", "params": {}},
            {"method": "turn/madeUp", "params": {"threadId": "someone-else"}},
            {"method": "turn/madeUp", "params": {"turnId": "someone-else"}},
        ]:
            mock = SimpleNamespace(stdout=io.StringIO(json.dumps(payload) + "\n"))
            session = astra_session.Session(mock, lambda *_: self.fail("unexpected call"))
            session.thread_id, session.turn_id = "here", "now"
            with self.assertRaises(RuntimeError):
                session.receive()

    def test_usage(self):
        fake = trace("{}")
        ok = astra_session.validate(fake)
        self.assertEqual(ok["totalTokens"], 120)
        for change in (
            {"totalTokens": 119},
            {"cachedInputTokens": 101},
            {"reasoningOutputTokens": 21},
        ):
            fake = trace("{}")
            fake["usage"][0]["total"].update(change)
            with self.assertRaises(ValueError):
                astra_session.validate(fake)
        for bad in ({"status": "failed"}, {"settings": [["other", "low"]]}, {"usage": []}):
            with self.assertRaises(ValueError):
                astra_session.validate({**trace("{}"), **bad})

    def test_usage_reconciles_all_components(self):
        first = trace("{}")["usage"][0]
        second = {
            "last": first["last"].copy(),
            "total": {k: v * 2 for k, v in first["last"].items()},
        }
        self.assertIs(astra_session.validate_usage([first, second]), second["total"])
        for change in (
            {"inputTokens": 201, "totalTokens": 241},
            {"outputTokens": 41, "totalTokens": 241},
            {"inputTokens": 199, "outputTokens": 41},
            {"cachedInputTokens": 159},
            {"reasoningOutputTokens": 3},
        ):
            bad = dict(second, total=dict(second["total"], **change))
            with self.assertRaises(ValueError):
                astra_session.validate_usage([first, bad])
        for updates in (
            [first, first],
            [second],
            [dict(first, last=second["total"])],
            None,
            [],
            [None],
            [{"last": {}, "total": {}}],
        ):
            with self.assertRaises(ValueError):
                astra_session.validate_usage(updates)

    def test_only_true_nonnegative_integer_counters(self):
        for key in astra_session.USAGE_FIELDS:
            for value in (False, True, 1.0, -1, None, "1"):
                with self.subTest(field=key, value=value):
                    u = {
                        "inputTokens": 1,
                        "outputTokens": 1,
                        "cachedInputTokens": 1,
                        "reasoningOutputTokens": 1,
                        "totalTokens": 2,
                    }
                    u[key] = value
                    if key == "totalTokens" and value in (True, 1.0):
                        u.update(outputTokens=0, reasoningOutputTokens=0)
                    with self.assertRaises(ValueError):
                        astra_session.validate_usage([{"total": u, "last": u.copy()}])
        for node in ("last", "total"):
            for key in astra_session.USAGE_FIELDS:
                updates = trace("{}")["usage"]
                del updates[0][node][key]
                with self.assertRaises(ValueError):
                    astra_session.validate_usage(updates)

    def test_all_settings_belong_to_request(self):
        for bad in (
            {"settings": []},
            {"settings": [[packets.MODEL, "high"], [packets.MODEL, "low"]]},
            {"settings": [["other", "low"], [packets.MODEL, "low"]]},
            {"model": "", "settings": [["", "low"]]},
            {"requested_effort": None, "settings": [[packets.MODEL, None]]},
        ):
            with self.assertRaises(ValueError):
                astra_session.validate({**trace("{}"), **bad})

    def test_reject_unknown_scopes(self):
        x = Reader("test", {"file": "one\ntwo\nthree\n"})
        for args in [
            {"view": "whole", "path": "stranger"},
            {"view": "range", "start": True, "end": 2},
            {"view": "find", "literal": ""},
            {"view": "whole", "shell": "x"},
            {"view": "whole"},
        ]:
            self.assertFalse(x.tool("read_source", args)[0])
        self.assertEqual(len(x.calls), 5)
        self.assertTrue(all(not r["spans"] for r in x.calls))
        self.assertIn("exhausted", x.tool("read_source", {"view": "whole"})[1])

    def test_shared_context_must_be_explicit(self):
        job = ("question", "public fact")
        for jobs, grant in [([job] * 3, False), ([job] * 3, 1), ([job] * 2, True), ([], True)]:
            with self.assertRaises(ValueError):
                packets.Report(jobs, allow_shared=grant)
        for n in (1, 3):
            report = packets.Report([job] * n, allow_shared=n == 3)
            self.assertEqual(len(report.ids), n)
            label, plan = report.followup(
                "read_receipt", {"id": "r1", "take": "fields", "fields": ["/a"]}
            )
            self.assertEqual((label, plan), ("r1", {"op": "json", "fields": ["/a"]}))
            with self.assertRaises(ValueError):
                report.followup("read_receipt", {"id": "r1", "take": "first"})

    def test_budget_per_job(self):
        jobs = [("read this", str(j)) for j in range(3)]
        with patch("receipt_packets.strict_study.Comparison") as typ:
            typ.return_value.present.return_value = "evidence"
            typ.return_value.invoke.return_value = {"complete": True}
            packet = packets.Packet(None, jobs, "task")
            read = "read_receipt"
            self.assertFalse(packet.tool(read, {"id": "extra", "take": "first"})[0])
            self.assertFalse(packet.tool(read, {"id": "r1", "take": "first", "path": "../x"})[0])
            self.assertFalse(packet.tool(read, {"id": "r1", "take": "first"})[0])
            self.assertFalse(packet.tool(read, {"id": "r2", "take": "ordinal", "n": True})[0])
            self.assertTrue(packet.tool(read, {"id": "r3", "take": "first"})[0])
            self.assertFalse(packet.tool(read, {"id": "r3", "take": "last"})[0])
            self.assertEqual(typ.return_value.invoke.call_count, 4)
            self.assertEqual([len(ev) for ev in packet.actions.values()], [1, 1, 2])

    def test_grading_isolation(self):
        questions = rows()
        labels = ["r1", "r2", "r3"]
        present = {"result": {"complete": True, "route": "inline", "text": questions[0]["raw"]}}
        packet = SimpleNamespace(
            actions={"r1": [present], "r2": [], "r3": [present]},
            hosts={k: SimpleNamespace(operations=[1]) for k in labels},
            jobs=labels,
            calls=[],
            prompt="",
            tools=[],
        )
        answers = {k: {"n": 7} for k in labels}
        result = packets.score(packet, questions, trace(compact(answers)))
        self.assertEqual([g["strict_passed"] for g in result["grades"]], [True, False, True])
        self.assertEqual(result["tokens"], 120)
        self.assertEqual(result["fresh"], 40)
        answers["r1"]["n"] = 7.0
        result = packets.score(packet, questions, trace(compact(answers)))
        self.assertFalse(result["grades"][0]["correct"])
        for raw in [
            compact({"r1": {"n": 7}}),
            compact({**answers, "other": {}}),
            '{"r1":{},"r1":{},"r2":{},"r3":{}}',
            "Answer\n" + compact(answers),
        ]:
            result = packets.score(packet, questions, trace(raw))
            self.assertFalse(result["bare"])
            self.assertFalse(any(g["strict_passed"] for g in result["grades"]))


if __name__ == "__main__":
    unittest.main()
