"""Strong preplanned control. Old CLI plus jq, no answer data and no LLM planning.

Only for these synthetic task shapes. jq slurp here presumes one JSON value per
fixture line and accepts some inputs (like blanks) that native JSONL rejects.
"""

import json
import shlex
import subprocess


def get(binary, root, need):
    mode = need["op"]
    if mode == "first":
        p = subprocess.run(
            [str(binary), "first-match", "input", need["literal"]],
            cwd=root,
            check=True,
            capture_output=True,
            timeout=10,
        )
        parsed = json.loads(p.stdout)
        assert parsed["complete"]
        return dict(complete=True, match=parsed["match"])
    if mode == "read":
        command = "/bin/cat input"
    else:
        if mode == "jsonl_count":
            expr = '{"count": ([.[] | select(.state == $state)] | length)}'
            params = ["-s", "--arg", "state", need["equals"]]
        elif "count" in need:
            assert need["count"]["array"] == "/rows" and need["count"]["pointer"] == "/state"
            expr = '{"count": ([.rows[] | select(.state == $state)] | length)}'
            if need.get("fields"):
                assert need["fields"] == ["/latest/receipt"]
                expr += ' + {"fields":{"/latest/receipt":.latest.receipt}}'
            params = ["--arg", "state", need["count"]["equals"]]
        else:
            assert need["fields"] == ["/current/receipt", "/current/zone"]
            expr = '{"fields":{"/current/receipt":.current.receipt,"/current/zone":.current.zone}}'
            params = []
        command = shlex.join(["/usr/bin/jq", "-ce", *params, expr, "input"])
    p = subprocess.run(
        [str(binary), "run", "--root", str(root), "--json", command],
        cwd=root,
        capture_output=True,
        timeout=10,
    )
    result = json.loads(p.stdout)
    assert result["outcome"] == "exited" and result["exit_code"] == p.returncode
    if p.returncode:
        assert mode == "jsonl_count" and "parse error" in result["stderr"]["text"]
        return dict(terminal=True, error="invalid_json")
    stream = result["stdout"]
    assert not stream["truncated"] and not stream["lossy_utf8"]
    return dict(
        complete=True,
        **({"text": stream["text"]} if mode == "read" else json.loads(stream["text"])),
    )
