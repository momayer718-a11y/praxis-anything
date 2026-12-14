#!/usr/bin/env python3
"""Stdlib-only v2 stdio MCP black-box checks; no model APIs or credentials.

Usage: python3 tests/mcp_stdio.py --binary target/release/praxis-next
Current scope: initialize/tools/list, run, overflow artifacts, batch dependencies and pipe sessions.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import queue
import signal
import shlex
import subprocess
import tempfile
import threading
import time


class MCP:
    def __init__(self, binary, root, tmpdir=None):
        self.proc = subprocess.Popen(
            [str(binary), "mcp", "--root", str(root)], cwd=root,
            env=dict(os.environ, PRAXIS_NO_METRICS="1", **({"TMPDIR": str(tmpdir)} if tmpdir else {})),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", bufsize=1)
        self.messages = queue.Queue()
        self.diagnostics = []
        self.seq = 0
        self.send_lock = threading.Lock()
        self.stdout_thread = threading.Thread(target=self._stdout, daemon=True)
        self.stderr_thread = threading.Thread(target=self._stderr, daemon=True)
        self.stdout_thread.start()
        self.stderr_thread.start()

    def _stdout(self):
        try:
            for line in self.proc.stdout:
                try:
                    self.messages.put(json.loads(line))
                except ValueError:
                    self.messages.put(RuntimeError("Non-JSON protocol stdout: " + line[:500]))
        finally:
            self.messages.put(EOFError("MCP stdout closed"))

    def _stderr(self):
        for line in self.proc.stderr:
            self.diagnostics.append(line.rstrip())
            if len(self.diagnostics) > 200:
                del self.diagnostics[:100]

    def send(self, message):
        with self.send_lock:
            self.proc.stdin.write(json.dumps(message) + "\n")
            self.proc.stdin.flush()

    def notify(self, method, params):
        self.send({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method, params, timeout=15):
        self.seq += 1
        ident = self.seq
        self.send({"jsonrpc": "2.0", "id": ident, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("MCP request deadline: " + method)
            try:
                msg = self.messages.get(timeout=remaining)
            except queue.Empty as exc:
                raise TimeoutError("MCP request deadline: " + method) from exc
            if isinstance(msg, Exception):
                raise msg
            assert isinstance(msg, dict) and msg.get("jsonrpc") == "2.0", msg
            if "id" not in msg:  # Server notifications are allowed.
                continue
            assert msg["id"] == ident, (ident, msg)
            return msg

    def result(self, method, params):
        msg = self.request(method, params)
        assert "error" not in msg, msg
        assert "result" in msg, msg
        return msg["result"]

    def run(self, cmd, **kwargs):
        envelope = self.result("tools/call", {"name": "run", "arguments": {"cmd": cmd, **kwargs}})
        texts = [part["text"] for part in envelope.get("content", []) if part.get("type") == "text"]
        assert len(texts) == 1, envelope
        result = json.loads(texts[0])
        check_run_schema(result)
        return result

    def close(self):
        if self.proc.poll() is None:
            if not self.proc.stdin.closed:
                try:
                    self.proc.stdin.close()
                except BrokenPipeError:
                    pass
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=3)
        if not self.proc.stdin.closed:
            try:
                self.proc.stdin.close()
            except BrokenPipeError:
                pass
        self.stdout_thread.join(timeout=2)
        self.stderr_thread.join(timeout=2)
        self.proc.stdout.close()
        self.proc.stderr.close()


def check_run_schema(result):
    assert isinstance(result, dict), result
    assert result["schema_version"] == 2, result
    assert result["outcome"] in {"exited", "signaled", "timed_out", "cancelled", "spawn_failed", "io_failed"}, result
    for key in ("exit_code", "signal"):
        assert result[key] is None or type(result[key]) is int, result
    assert type(result["elapsed_ms"]) is int and result["elapsed_ms"] >= 0, result
    assert result["error"] is None or isinstance(result["error"], str), result
    for name in ("stdout", "stderr"):
        stream = result[name]
        assert isinstance(stream["text"], str), stream
        assert type(stream["truncated"]) is bool and type(stream["lossy_utf8"]) is bool, stream
        assert type(stream["total_bytes"]) is int and type(stream["retained_bytes"]) is int, stream
        assert 0 <= stream["retained_bytes"] <= stream["total_bytes"], stream
        assert stream["truncated"] == (stream["total_bytes"] > stream["retained_bytes"]), stream
        if not stream["lossy_utf8"]:
            assert len(stream["text"].encode("utf-8")) == stream["retained_bytes"], stream


def exited(result, code=0):
    assert result["outcome"] == "exited" and result["exit_code"] == code, result
    assert result["signal"] is None and result["error"] is None, result


def exact_stream(result, name, text):
    stream = result[name]
    assert stream["text"] == text, result
    assert stream["total_bytes"] == len(text.encode("utf-8")), result
    assert not stream["truncated"] and not stream["lossy_utf8"], result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--output", type=Path, help="Optional JSON report path")
    args = parser.parse_args()
    if not __debug__:
        parser.error("do not use python -O: checks require assertions")
    binary = args.binary.resolve(strict=True)
    report = {"binary": str(binary), "scope": "initialize/tools/list/run/artifacts/batch/session", "tests": []}
    with tempfile.TemporaryDirectory(prefix="praxis-v2-mcp-") as temp:
        root = Path(temp)
        (root / "sub").mkdir()
        client = MCP(binary, root)

        def check(name, fn):
            started = time.monotonic()
            try:
                fn()
                report["tests"].append({"name": name, "passed": True, "elapsed_ms": round((time.monotonic()-started)*1000)})
            except Exception as exc:
                report["tests"].append({"name": name, "passed": False, "error": repr(exc)})

        def initialize():
            result = client.result("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "praxis-v2-blackbox", "version": "1"}})
            assert isinstance(result.get("protocolVersion"), str), result
            assert isinstance(result.get("serverInfo"), dict), result
            assert "tools" in result.get("capabilities", {}), result
            client.notify("notifications/initialized", {})

        def tools_list():
            tools = client.result("tools/list", {})["tools"]
            assert sorted(tool["name"] for tool in tools) == ["artifact_read", "artifact_release", "run", "run_batch", "session"], tools
            for tool in tools:
                assert tool["inputSchema"]["type"] == "object", tool

        def stdout_stderr():
            result = client.run("printf 'hello\\n'; printf 'warning\\n' >&2")
            exited(result)
            exact_stream(result, "stdout", "hello\n")
            exact_stream(result, "stderr", "warning\n")

        def nonzero():
            result = client.run("printf 'failure detail' >&2; exit 7")
            exited(result, 7)
            exact_stream(result, "stderr", "failure detail")

        def cwd():
            result = client.run("pwd", cwd="sub")
            exited(result)
            assert Path(result["stdout"]["text"].strip()).resolve() == (root / "sub").resolve(), result

        def pipeline():
            result = client.run("printf 'one\\ntwo\\n' | /usr/bin/wc -l")
            exited(result)
            assert result["stdout"]["text"].strip() == "2", result

        def truncation():
            result = client.run("printf 'abcdefghijklmnopqrst'; printf 'ABCDEFGHIJKLMNOPQRST' >&2", max_output_bytes=8)
            exited(result)
            for name in ("stdout", "stderr"):
                stream = result[name]
                assert stream["total_bytes"] == 20 and stream["retained_bytes"] == 8 and stream["truncated"], result

        def zero_budget():
            result = client.run("printf abc; printf def >&2", max_output_bytes=0)
            exited(result)
            for name in ("stdout", "stderr"):
                stream = result[name]
                assert stream["text"] == "" and stream["total_bytes"] == 3 and stream["retained_bytes"] == 0 and stream["truncated"], result

        def timeout():
            started = time.monotonic()
            result = client.run("/bin/sleep 5", timeout_ms=100)
            assert result["outcome"] == "timed_out", result
            assert time.monotonic() - started < 4, result
            alive = client.run("printf alive")
            exited(alive)
            exact_stream(alive, "stdout", "alive")

        def malformed_request_recovery():
            # Valid JSON-RPC with invalid tool arguments, not malformed wire JSON.
            response = client.request("tools/call", {"name": "run", "arguments": {"cmd": 42}})
            assert "error" in response or response.get("result", {}).get("isError") is True, response
            alive = client.run("printf recovered")
            exited(alive)
            exact_stream(alive, "stdout", "recovered")

        def call_json(name, arguments):
            envelope = client.result("tools/call", {"name": name, "arguments": arguments})
            texts = [part["text"] for part in envelope.get("content", []) if part.get("type") == "text"]
            assert len(texts) == 1, envelope
            return json.loads(texts[0])

        def spill_client(tmpdir):
            server = MCP(binary, root, tmpdir=tmpdir)
            try:
                server.result("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "spill-blackbox", "version": "1"}})
                server.notify("notifications/initialized", {})
                return server
            except BaseException:
                server.close()
                raise

        def spill_call(server, name, args):
            result = server.result("tools/call", {"name": name, "arguments": args})
            assert result.get("isError") is not True, result
            texts = [p["text"] for p in result.get("content", []) if p.get("type") == "text"]
            assert len(texts) == 1, result
            return json.loads(texts[0])

        def spill_error(server, name, args):
            response = server.request("tools/call", {"name": name, "arguments": args})
            assert "error" in response or response.get("result", {}).get("isError") is True, response

        def spill_roundtrip_namespace():
            with tempfile.TemporaryDirectory(prefix="spill-a-") as a, tempfile.TemporaryDirectory(prefix="spill-b-") as b:
                first = spill_client(Path(a))
                second = spill_client(Path(b))
                try:
                    args = {"cmd": "printf '\\377\\000abc'; printf 'error\\n' >&2", "max_output_bytes": 1, "max_spill_bytes": 32}
                    one = spill_call(first, "run", args)
                    two = spill_call(second, "run", args)
                    check_run_schema(one["run"])
                    exited(one["run"])
                    assert one["stdout_spill"]["id"] != two["stdout_spill"]["id"], (one, two)
                    for stream, expected in (("stdout", b"\xff\x00abc"), ("stderr", b"error\n")):
                        receipt = one[stream + "_spill"]
                        assert receipt["state"] == "stored", receipt
                        assert receipt["bytes"] == len(expected), receipt
                        assert receipt["sha256"] == hashlib.sha256(expected).hexdigest(), receipt
                        ident = receipt["id"]
                        spill_error(second, "artifact_read", {"id": ident})
                        spill_error(second, "artifact_release", {"id": ident})
                        spill_error(first, "artifact_read", {"id": ident, "max_bytes": len(expected)-1})
                        read = spill_call(first, "artifact_read", {"id": ident, "max_bytes": len(expected)})
                        assert read["id"] == ident and read["bytes"] == len(expected), read
                        assert read["sha256"] == receipt["sha256"], read
                        assert base64.b64decode(read["base64"], validate=True) == expected, read
                        assert spill_call(first, "artifact_release", {"id": ident}) == {"released": True}
                        spill_error(first, "artifact_read", {"id": ident})
                        spill_error(first, "artifact_release", {"id": ident})
                finally:
                    first.close()
                    second.close()
                assert not list(Path(a).iterdir()), list(Path(a).iterdir())
                assert not list(Path(b).iterdir()), list(Path(b).iterdir())

        def spill_preflight_and_capture_cap():
            for cap in (0, 262145):
                spill_error(client, "run", {"cmd": "touch spill-invalid-effect", "max_spill_bytes": cap})
            assert not (root / "spill-invalid-effect").exists()
            result = spill_call(client, "run", {"cmd": "printf abcdef", "max_output_bytes": 1, "max_spill_bytes": 3})
            assert result["stdout_spill"]["state"] == "capture_unavailable", result
            assert result["stderr_spill"]["state"] == "not_needed", result
            exited(result["run"])

        def spill_quota_and_signal_cleanup():
            for sig in (signal.SIGTERM, signal.SIGINT):
                with tempfile.TemporaryDirectory(prefix="spill-quota-") as tmp:
                    server = spill_client(Path(tmp))
                    try:
                        # Two 256KiB streams per call fill the 8MiB connection quota.
                        args = {"cmd": "dd if=/dev/zero bs=262144 count=1 2>/dev/null; (dd if=/dev/zero bs=262144 count=1 2>/dev/null) >&2", "max_output_bytes": 0, "max_spill_bytes": 262144}
                        ids = []
                        for _ in range(16):
                            result = spill_call(server, "run", args)
                            for stream in ("stdout", "stderr"):
                                receipt = result[stream + "_spill"]
                                assert receipt["state"] == "stored", result
                                ids.append(receipt["id"])
                        full = spill_call(server, "run", {"cmd": "printf x", "max_output_bytes": 0, "max_spill_bytes": 1})
                        assert full["stdout_spill"]["state"] == "storage_unavailable", full
                        spill_call(server, "artifact_release", {"id": ids[0]})
                        recovered = spill_call(server, "run", {"cmd": "printf x", "max_output_bytes": 0, "max_spill_bytes": 1})
                        assert recovered["stdout_spill"]["state"] == "stored", recovered
                        assert list(Path(tmp).iterdir()), "expected live artifact directory"
                        server.proc.send_signal(sig)
                        assert server.proc.wait(timeout=5) == 0
                    finally:
                        server.close()
                    assert not list(Path(tmp).iterdir()), list(Path(tmp).iterdir())

        def batch_dependencies():
            results = call_json("run_batch", {"jobs": [
                {"id": "fail", "cmd": "exit 3"},
                {"id": "blocked", "cmd": "printf should_not_run", "after": ["fail"]},
                {"id": "cleanup", "cmd": "printf cleanup", "after_any": ["fail"]},
                {"id": "success", "cmd": "printf success"},
                {"id": "next", "cmd": "printf next", "after": ["success"]},
            ], "max_concurrency": 2})
            assert [r["id"] for r in results] == ["fail", "blocked", "cleanup", "success", "next"], results
            assert results[0]["result"]["exit_code"] == 3, results
            assert results[1]["state"] == "skipped", results
            for row, text in zip(results[2:], ["cleanup", "success", "next"]):
                assert row["state"] == "completed", results
                check_run_schema(row["result"])
                exited(row["result"])
                exact_stream(row["result"], "stdout", text)

        def batch_validates_before_effects():
            response = client.request("tools/call", {"name": "run_batch", "arguments": {"jobs": [
                {"id": "effect", "cmd": "touch forbidden-side-effect"},
                {"id": "bad", "cmd": "true", "after": ["missing"]},
            ]}})
            assert "error" in response or response.get("result", {}).get("isError") is True, response
            assert not (root / "forbidden-side-effect").exists()

        def batch_inputs_literal_forward():
            stdout = "$(touch injected-input); `touch injected-backtick`\n\n"
            stderr = "warning 'quoted' $HOME; *\n"
            results = call_json("run_batch", {"jobs": [
                {"id": "consumer", "cmd": 'printf \'%s\' "$PRAXIS_INPUT_OUT"; printf \'%s\' "$PRAXIS_INPUT_ERR" >&2',
                 "inputs": {"PRAXIS_INPUT_OUT": {"job": "producer", "stream": "stdout"},
                            "PRAXIS_INPUT_ERR": {"job": "producer", "stream": "stderr"}}},
                {"id": "producer", "cmd": "printf '%s' " + shlex.quote(stdout) + "; printf '%s' " + shlex.quote(stderr) + " >&2"},
            ], "max_concurrency": 2})
            assert [r["id"] for r in results] == ["consumer", "producer"], results
            for row in results:
                assert row["state"] == "completed", results
                check_run_schema(row["result"])
                exited(row["result"])
                exact_stream(row["result"], "stdout", stdout)
                exact_stream(row["result"], "stderr", stderr)
            assert not (root / "injected-input").exists()
            assert not (root / "injected-backtick").exists()

        def batch_inputs_file_handoff():
            results = call_json("run_batch", {"jobs": [
                {"id": "reader", "cmd": 'printf \'%s\' "$PRAXIS_INPUT_FILE" > file-binding-path; /bin/cat "$PRAXIS_INPUT_FILE"',
                 "inputs": {"PRAXIS_INPUT_FILE": {"job": "source", "stream": "stdout", "mode": "file"}}},
                {"id": "source", "cmd": "printf 'one\\000two\\n\\n'"},
            ]})
            assert results[0]["state"] == "completed", results
            exited(results[0]["result"])
            exact_stream(results[0]["result"], "stdout", "one\0two\n\n")
            path = Path((root / "file-binding-path").read_text())
            assert path.is_absolute() and not path.exists() and not path.parent.exists(), path

        def batch_inputs_cycle_preflight():
            response = client.request("tools/call", {"name": "run_batch", "arguments": {"jobs": [
                {"id": "effect", "cmd": "touch input-cycle-effect"},
                {"id": "a", "cmd": "true", "inputs": {"PRAXIS_INPUT_X": {"job": "b", "stream": "stdout"}}},
                {"id": "b", "cmd": "true", "inputs": {"PRAXIS_INPUT_X": {"job": "a", "stream": "stderr"}}},
            ]}})
            assert "error" in response or response.get("result", {}).get("isError") is True, response
            assert not (root / "input-cycle-effect").exists()

        def batch_inputs_truncated_skips():
            results = call_json("run_batch", {"max_output_bytes": 3, "jobs": [
                {"id": "consumer", "cmd": "touch truncated-input-effect", "inputs": {"PRAXIS_INPUT_X": {"job": "producer", "stream": "stdout"}}},
                {"id": "producer", "cmd": "printf abcdef"},
            ]})
            assert results[0]["state"] == "skipped", results
            assert "input_unavailable" in results[0]["reason"], results
            assert results[1]["state"] == "completed", results
            exited(results[1]["result"])
            assert results[1]["result"]["stdout"]["truncated"] is True, results
            assert not (root / "truncated-input-effect").exists()

        def cleanup_session(ident):
            call_json("session", {"action": "kill", "id": ident})
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                result = call_json("session", {"action": "read", "id": ident, "wait_ms": 100})
                if result["info"]["state"] == "exited":
                    break
            assert result["info"]["state"] == "exited", result
            assert call_json("session", {"action": "remove", "id": ident})["removed"] is True

        def readiness_split_nonconsuming():
            started = call_json("session", {"action": "start", "cmd": "printf RE; sleep 0.03; printf ADY; sleep 2", "readiness_pattern": "READY"})
            ident = started["id"]
            try:
                ready = call_json("session", {"action": "wait_ready", "id": ident, "wait_ms": 1000})
                assert ready["status"] == "ready", ready
                assert ready["info"]["readiness"]["matched_offset"] == 0, ready
                output = call_json("session", {"action": "read", "id": ident, "wait_ms": 0})
                assert output["stdout"]["text"] == "READY", output
            finally:
                cleanup_session(ident)

        def readiness_timeout_keeps_session():
            started = call_json("session", {"action": "start", "cmd": "sleep 2", "readiness_pattern": "never"})
            ident = started["id"]
            try:
                ready = call_json("session", {"action": "wait_ready", "id": ident, "wait_ms": 10})
                assert ready["status"] == "timed_out", ready
                assert ready["info"]["state"] == "running", ready
                listed = call_json("session", {"action": "list"})
                assert any(row["id"] == ident and row["state"] == "running" for row in listed), listed
            finally:
                cleanup_session(ident)

        def sessions_roundtrip():
            started = call_json("session", {"action": "start", "cmd": "/bin/cat", "timeout_ms": 5000})
            ident = started["id"]
            assert type(ident) is int, started
            listed = call_json("session", {"action": "list"})
            assert ident in [row["id"] for row in listed], listed
            output = call_json("session", {"action": "write", "id": ident, "input": "session hello\n", "wait_ms": 1000})
            captured = output["stdout"]["text"].encode("utf-8")
            deadline = time.monotonic() + 3
            while b"session hello\n" not in captured and time.monotonic() < deadline:
                output = call_json("session", {"action": "read", "id": ident, "wait_ms": 500})
                captured += output["stdout"]["text"].encode("utf-8")
            assert captured == b"session hello\n", captured
            killed = call_json("session", {"action": "kill", "id": ident})
            assert killed["state"] in {"stopping", "exited"}, killed
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                output = call_json("session", {"action": "read", "id": ident, "wait_ms": 500})
                if output["info"]["state"] == "exited":
                    break
            assert output["info"]["state"] == "exited", output
            removed = call_json("session", {"action": "remove", "id": ident})
            assert removed["removed"] is True, removed

        def request_cancellation():
            # Cancellation is a notification linked to the upcoming tools/call ID.
            ident = client.seq + 1
            timer = threading.Timer(0.2, lambda: client.notify("notifications/cancelled", {"requestId": ident, "reason": "blackbox cancellation"}))
            timer.start()
            started = time.monotonic()
            try:
                try:
                    response = client.request("tools/call", {"name": "run", "arguments": {"cmd": "echo $$ > cancelled-run.pid; exec /bin/sleep 10", "timeout_ms": 12000}}, timeout=1)
                except TimeoutError:
                    # rmcp suppresses a response for a cancelled request, as MCP permits.
                    response = None
                if response is not None and "result" in response:
                    result = json.loads(response["result"]["content"][0]["text"])
                    assert result["outcome"] == "cancelled", result
                elif response is not None:
                    assert "error" in response, response
                assert time.monotonic() - started < 3
                pid = int((root / "cancelled-run.pid").read_text())
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    pass
                else:
                    raise AssertionError(f"cancelled process {pid} still exists")
            finally:
                timer.cancel()
                timer.join()
            exited(client.run("true"))

        def cleanup_on_shutdown(signum=None):
            other = MCP(binary, root)
            pid = None
            try:
                other.result("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "cleanup-check", "version": "1"}})
                other.notify("notifications/initialized", {})
                envelope = other.result("tools/call", {"name": "session", "arguments": {"action": "start", "cmd": "exec /bin/sleep 30", "timeout_ms": 30000}})
                ident = json.loads(envelope["content"][0]["text"])["id"]
                envelope = other.result("tools/call", {"name": "session", "arguments": {"action": "read", "id": ident, "wait_ms": 100}})
                pid = json.loads(envelope["content"][0]["text"])["info"]["pid"]
                assert type(pid) is int and pid > 0
                run_pid_file = root / f"active-run-{other.proc.pid}.pid"
                other.seq += 1
                other.send({"jsonrpc": "2.0", "id": other.seq, "method": "tools/call", "params": {"name": "run", "arguments": {"cmd": f"echo $$ > {shlex.quote(str(run_pid_file))}; exec /bin/sleep 30", "timeout_ms": 30000}}})
                deadline = time.monotonic() + 3
                while not run_pid_file.exists() and time.monotonic() < deadline:
                    threading.Event().wait(0.01)
                run_pid = int(run_pid_file.read_text())
                if signum is None:
                    other.proc.stdin.close()
                else:
                    other.proc.send_signal(signum)
                assert other.proc.wait(timeout=5) == 0
                for child_pid in (pid, run_pid):
                    try:
                        os.kill(child_pid, 0)
                    except ProcessLookupError:
                        pass
                    else:
                        raise AssertionError(f"owned process {child_pid} survived shutdown")
            finally:
                other.close()

        try:
            check("initialize", initialize)
            if report["tests"][-1]["passed"]:
                for name, fn in [("tools_list", tools_list), ("stdout_stderr", stdout_stderr), ("nonzero_exit", nonzero), ("cwd", cwd), ("pipeline", pipeline), ("per_stream_truncation", truncation), ("zero_output_budget", zero_budget), ("timeout_and_recovery", timeout), ("malformed_arguments_recovery", malformed_request_recovery), ("spill_roundtrip_namespace", spill_roundtrip_namespace), ("spill_preflight_and_capture_cap", spill_preflight_and_capture_cap), ("spill_quota_and_signal_cleanup", spill_quota_and_signal_cleanup), ("batch_dependencies", batch_dependencies), ("batch_validates_before_effects", batch_validates_before_effects), ("batch_inputs_literal_forward", batch_inputs_literal_forward), ("batch_inputs_file_handoff", batch_inputs_file_handoff), ("batch_inputs_cycle_preflight", batch_inputs_cycle_preflight), ("batch_inputs_truncated_skips", batch_inputs_truncated_skips), ("readiness_split_nonconsuming", readiness_split_nonconsuming), ("readiness_timeout_keeps_session", readiness_timeout_keeps_session), ("sessions_roundtrip", sessions_roundtrip), ("request_cancellation", request_cancellation), ("disconnect_cleanup", cleanup_on_shutdown), ("sigterm_cleanup", lambda: cleanup_on_shutdown(signal.SIGTERM)), ("sigint_cleanup", lambda: cleanup_on_shutdown(signal.SIGINT))]:
                    check(name, fn)
        finally:
            client.close()
        report["stderr_tail"] = client.diagnostics[-20:]
    report["passed"] = sum(test["passed"] for test in report["tests"])
    report["failed"] = len(report["tests"]) - report["passed"]
    serialized = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(serialized, encoding="utf-8")
    print(serialized, end="")
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
