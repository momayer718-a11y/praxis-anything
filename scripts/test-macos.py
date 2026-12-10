#!/usr/bin/env python3
"""Native macOS CLI/MCP acceptance tests and reproducible client-observed benchmarks.
No profile changes, external services or third-party Python packages required.
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import os
from pathlib import Path
import platform
import queue
import re
import shlex
import statistics
import subprocess
import tempfile
import threading
import time


class MCP:
    def __init__(self, binary, root):
        env = dict(os.environ, PRAXIS_NO_METRICS="1", PRAXIS_QUIET="1")
        self.proc = subprocess.Popen([str(binary), "mcp", "--root", str(root)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, bufsize=1, env=env, cwd=root)
        self.lock = threading.Lock()
        self.pending = {}
        self.seq = 0
        self.errors = []
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        self.err_reader = threading.Thread(target=self._stderr, daemon=True)
        self.err_reader.start()
        self.initialize_result = self.request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                     "clientInfo": {"name": "praxis-macos-validation", "version": "1"}})
        self.notify("notifications/initialized", {})

    def _stderr(self):
        for line in self.proc.stderr:
            self.errors.append(line.rstrip())

    def _read(self):
        for line in self.proc.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                self.errors.append("Invalid stdout JSON: " + line)
                continue
            with self.lock:
                waiter = self.pending.get(message.get("id"))
            if waiter:
                waiter.put(message)
        with self.lock:
            for waiter in self.pending.values():
                waiter.put({"error": {"message": "MCP process closed stdout"}})

    def notify(self, method, params):
        with self.lock:
            self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method, "params": params}) + "\n")
            self.proc.stdin.flush()

    def request(self, method, params, timeout=30):
        waiter = queue.Queue()
        with self.lock:
            self.seq += 1
            ident = self.seq
            self.pending[ident] = waiter
            self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": ident, "method": method, "params": params}) + "\n")
            self.proc.stdin.flush()
        try:
            message = waiter.get(timeout=timeout)
        finally:
            with self.lock:
                self.pending.pop(ident, None)
        if "error" in message:
            raise RuntimeError(message["error"])
        return message["result"]

    def tool(self, name, **args):
        return self.request("tools/call", {"name": name, "arguments": args})

    def run(self, cmd, **args):
        return self.tool("run", cmd=cmd, **args)

    def close(self):
        if self.proc.poll() is None:
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait()
        self.reader.join(timeout=2)
        self.err_reader.join(timeout=2)
        self.proc.stdout.close()
        self.proc.stderr.close()


def text(result):
    return "\n".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")


def success(result, expected=None):
    assert not result.get("isError"), text(result)
    if expected is not None:
        assert expected in text(result), (expected, text(result))
    return text(result)


def summarize(samples):
    return {"median_ms": statistics.median(samples), "min_ms": min(samples),
            "max_ms": max(samples), "samples_ms": samples}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=Path, default=Path("target/release/praxis"))
    parser.add_argument("--output", type=Path, default=Path("macos-results.json"))
    parser.add_argument("--repeats", type=int, default=15)
    parser.add_argument("--skip-bench", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    binary = args.binary.resolve(strict=True)
    report = {"platform": platform.platform(), "machine": platform.machine(),
              "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
              "cpu": subprocess.check_output(["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip(),
              "method": "One excluded warmup per arm; alternate baseline/praxis order each paired sample; client-observed wall time.",
              "python": platform.python_version(), "cpu_count": os.cpu_count(),
              "repeats": args.repeats, "tests": [], "benchmarks": [],
              "scope": "Local CLI and MCP transport only; not LLM/DSH end-to-end latency."}
    env = dict(os.environ, PRAXIS_NO_METRICS="1", PRAXIS_QUIET="1")
    with tempfile.TemporaryDirectory(prefix="praxis-macos-validation-") as tmp:
        root = Path(tmp).resolve()
        (root / "hello world.txt").write_text("alpha\nbeta\n中文🙂\n")
        (root / "data.json").write_text('{"answer":42}')
        (root / "cached.txt").write_text("before\n")
        (root / "nested").mkdir()
        client = MCP(binary, root)
        def check(name, fn):
            start = time.perf_counter()
            try:
                fn()
            except Exception as exc:
                report["tests"].append({"name": name, "passed": False, "error": repr(exc)})
                print("FAIL", name, repr(exc), flush=True)
            else:
                report["tests"].append({"name": name, "passed": True,
                                        "elapsed_ms": (time.perf_counter() - start) * 1000})
                print("PASS", name, flush=True)
        def assert_true(value, detail="assertion failed"):
            assert value, detail
        try:
            def schema():
                assert client.initialize_result["serverInfo"]["name"] == "praxis", client.initialize_result
                tools = client.request("tools/list", {})["tools"]
                assert {t["name"] for t in tools} == {"run", "run_batch", "session"}
                for t in tools:
                    encoded = json.dumps(t["inputSchema"])
                    assert '"anyOf"' not in encoded and '"oneOf"' not in encoded
            check("mcp_initialize_and_three_tool_schemas", schema)
            check("spaces_unicode_and_pipe", lambda: success(client.run("cat 'hello world.txt' | wc -l"), "3"))
            check("json_builtin", lambda: success(client.run("jq .answer data.json"), "42"))
            check("absolute_posix_path", lambda: success(client.run("cat " + shlex.quote(str(root / "hello world.txt"))), "中文🙂"))
            check("dev_null_is_not_local_NUL", lambda: (success(client.run("echo discard > /dev/null; echo kept"), "kept"), assert_true(not (root / "NUL").exists())))
            check("native_external_process", lambda: success(client.run("/usr/bin/uname -s"), "Darwin"))
            check("posix_variable_case_and_unset", lambda: success(client.run('lower=one; LOWER=two; unset lower; echo "$lower/$LOWER"'), "/two"))
            check("null_input", lambda: success(client.run("cat < /dev/null; echo eof"), "eof"))
            check("native_external_pipeline", lambda: success(client.run("/usr/bin/printf 'alpha\\nbeta\\n' | /usr/bin/grep beta"), "beta"))
            def cache():
                success(client.run("cat cached.txt"), "before")
                (root / "cached.txt").write_text("after!\n")
                success(client.run("cat cached.txt"), "after!")
                replacement = root / "replacement.txt"
                replacement.write_text("swap!!\n")
                replacement.replace(root / "cached.txt")
                success(client.run("cat cached.txt"), "swap!!")
            check("cache_immediate_external_write_and_replace", cache)
            check("root_blocks_read_escape", lambda: assert_true(client.run("cat /etc/passwd").get("isError")))
            check("root_blocks_write_escape", lambda: assert_true(client.run("echo nope > ../escape.txt").get("isError")))
            def symlink():
                (root / "escape-link").symlink_to("/etc")
                assert client.run("cat escape-link/passwd").get("isError")
                assert client.run("cat escape-link/../etc/passwd").get("isError")
            check("root_blocks_symlink_escape", symlink)
            def timeout():
                started = time.perf_counter()
                result = client.run("/bin/sleep 5", timeout_ms=100)
                assert result.get("isError"), text(result)
                assert time.perf_counter() - started < 2
                success(client.run("echo alive"), "alive")
            check("external_timeout_and_server_survival", timeout)
            def orphan():
                started = time.perf_counter()
                success(client.run("/bin/sh -c 'sleep 5 & echo ready'", timeout_ms=2000), "ready")
                assert time.perf_counter() - started < 2
            check("orphan_pipe_bounded_completion", orphan)
            def concurrent():
                with cf.ThreadPoolExecutor(max_workers=8) as pool:
                    results = list(pool.map(lambda i: client.run(f"echo marker_{i}"), range(32)))
                for i, result in enumerate(results):
                    success(result, f"marker_{i}")
            check("32_requests_same_connection_eight_threads", concurrent)
            def batch():
                result = client.tool("run_batch", cmds=[f"echo batch_{i}" for i in range(16)], max_concurrency=8)
                for i in range(16):
                    success(result, f"batch_{i}")
            check("parallel_batch_16_commands", batch)
            def dag():
                result = client.tool("run_batch", jobs=[
                    {"id": "first", "cmd": "echo dag_value > nested/dag.txt"},
                    {"id": "second", "cmd": "cat nested/dag.txt", "after": ["first"]}])
                success(result, "dag_value")
            check("dag_ordered_write_then_read", dag)
            def session():
                started = client.tool("session", action="start", cmd="/bin/cat", timeout_ms=1000)
                output = success(started)
                match = re.search(r'\bs\d+\b', output)
                assert match, output
                ident = match.group()
                try:
                    success(client.tool("session", action="write", id=ident, input="session_roundtrip\n", wait_for="session_roundtrip", timeout_ms=2000), "session_roundtrip")
                finally:
                    success(client.tool("session", action="kill", id=ident))
            check("background_session_stdin_read_kill", session)
            def multiple_servers():
                def one(i):
                    separate = MCP(binary, root)
                    try:
                        for j in range(8):
                            success(separate.run(f"echo server_{i}_{j}"), f"server_{i}_{j}")
                    finally:
                        separate.close()
                with cf.ThreadPoolExecutor(max_workers=4) as pool:
                    list(pool.map(one, range(4)))
            check("four_independent_mcp_servers", multiple_servers)
            def cli():
                proc = subprocess.run([str(binary), "run", "echo cli_ok", "--cwd", str(root), "--quiet"], env=env, capture_output=True, text=True, timeout=10)
                assert proc.returncode == 0 and proc.stdout.strip() == "cli_ok", (proc.returncode, proc.stdout, proc.stderr)
            check("standalone_cli", cli)
            def install_guard():
                proc = subprocess.run([str(binary), "install", "--dry-run"], env=env, capture_output=True, text=True, timeout=10)
                assert proc.returncode != 0 and "not supported" in proc.stderr, proc.stderr
            check("windows_installer_disabled_without_mutation", install_guard)

            if not args.skip_bench:
                def shell(cmd):
                    return subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", cmd],
                        cwd=root, env=env, capture_output=True, check=True, timeout=30).stdout
                def bench(name, baseline, fast, note):
                    baseline()
                    fast()
                    samples = {"baseline": [], "praxis": []}
                    arms = [("baseline", baseline), ("praxis", fast)]
                    for index in range(args.repeats):
                        for label, fn in (arms if index % 2 == 0 else arms[::-1]):
                            started = time.perf_counter_ns()
                            fn()
                            samples[label].append((time.perf_counter_ns() - started) / 1e6)
                    b = summarize(samples["baseline"])
                    f = summarize(samples["praxis"])
                    row = {"name": name, "baseline": b, "praxis": f,
                           "speedup": b["median_ms"] / f["median_ms"], "note": note}
                    report["benchmarks"].append(row)
                    print(f"BENCH {name}: {row['speedup']:.2f}x ({b['median_ms']:.3f} -> {f['median_ms']:.3f} ms)", flush=True)
                bench("one_echo_fresh_bash_vs_persistent_mcp",
                      lambda: assert_true(shell("echo hello").strip() == b"hello"),
                      lambda: success(client.run("echo hello"), "hello"),
                      "Includes bash process startup versus an already initialized MCP server, Python JSON-RPC transport included; no LLM time.")
                bench("one_echo_fresh_bash_vs_fresh_praxis_cli",
                      lambda: assert_true(shell("echo hello").strip() == b"hello"),
                      lambda: assert_true(subprocess.run([str(binary), "run", "echo hello", "--quiet"], cwd=root, env=env, capture_output=True, check=True, timeout=10).stdout.strip() == b"hello"),
                      "Both start a new executable each call; shows why the persistent MCP transport matters.")
                cmds = [f"echo bench_{i}" for i in range(16)]
                bench("16_echo_separate_shells_vs_mcp_batch",
                      lambda: [shell(cmd) for cmd in cmds],
                      lambda: success(client.tool("run_batch", cmds=cmds, max_concurrency=8)),
                      "Deliberately measures consolidation of 16 sequential calls into one batch; not an equal-process-count baseline.")
                bench("16_echo_one_shell_vs_mcp_batch",
                      lambda: shell("; ".join(cmds)),
                      lambda: success(client.tool("run_batch", cmds=cmds, max_concurrency=8)),
                      "Fairer consolidated baseline: one bash invocation running all 16 builtins.")
                logs = root / "fixture.log"
                logs.write_text("".join(f"{i} status={'500' if i % 7 == 0 else '200'} request\n" for i in range(60000)))
                expected = str((60000 + 6) // 7)
                bench("60000_line_log_count",
                      lambda: assert_true(shell("/usr/bin/grep -c status=500 fixture.log").decode().strip() == expected),
                      lambda: success(client.run("rg -c status=500 fixture.log"), expected),
                      "System grep via bash versus in-process rg; file and OS caches warm after explicit warmup.")
                mixed = ["wc -l fixture.log", "grep -c status=500 fixture.log",
                         "head -n 3 fixture.log", "tail -n 3 fixture.log",
                         "sed -n '10,12p' fixture.log",
                         "cut -d ' ' -f 2 fixture.log | sort | uniq -c",
                         "awk 'NR <= 3 {print $1}' fixture.log", "/usr/bin/uname -s"]
                def mixed_fast():
                    result = client.tool("run_batch", cmds=mixed, max_concurrency=8)
                    success(result, "Darwin")
                    success(result, "60000")
                    success(result, expected)
                bench("8_mixed_tasks_separate_shells_vs_batch",
                      lambda: [shell(cmd) for cmd in mixed], mixed_fast,
                      "Eight varied file/search/pipeline/external tasks, sequential independent bash calls versus one parallel batch.")
                bench("8_mixed_tasks_parallel_shell_vs_parallel_batch",
                      lambda: shell(" & ".join("(" + cmd + ")" for cmd in mixed) + " & wait"), mixed_fast,
                      "Same eight commands, both fully parallel; differences include built-in algorithms and dispatch, not just process startup.")
                bench("native_external_uname",
                      lambda: assert_true(shell("/usr/bin/uname -s").strip() == b"Darwin"),
                      lambda: success(client.run("/usr/bin/uname -s"), "Darwin"),
                      "Both execute the same native binary; this measures dispatch overhead, not builtin substitution.")
                wait_cmds = ["/bin/sleep 0.02" for _ in range(8)]
                bench("8_waits_sequential_vs_parallel",
                      lambda: shell("; ".join(wait_cmds)),
                      lambda: success(client.tool("run_batch", cmds=wait_cmds, max_concurrency=8)),
                      "Synthetic I/O wait workload: benefit is concurrency, not faster sleep execution.")
                bench("8_waits_parallel_shell_vs_parallel_batch",
                      lambda: shell(" & ".join(wait_cmds) + " & wait"),
                      lambda: success(client.tool("run_batch", cmds=wait_cmds, max_concurrency=8)),
                      "Both baselines parallelize all 8 external processes.")
        finally:
            client.close()
            report["server_stderr"] = client.errors[-30:]
    report["passed"] = sum(t["passed"] for t in report["tests"])
    report["failed"] = len(report["tests"]) - report["passed"]
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(f"RESULT: {report['passed']} passed, {report['failed']} failed -> {args.output}")
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
