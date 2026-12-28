"""Optional host-side checks for verbatim scalar claims from Praxis route.

Pass only trusted bindings from the caller's output contract. The verifier does
not execute a model or a command, invent a mapping or provide missing answers.
"""


def conflicts(receipt, candidate, bindings):
    """Return names of inconsistent claims; None means no usable proof.

    Bindings map required answer keys to 'count', 'error' or a JSON Pointer
    present in the returned fields. Untested answer keys remain unverified.
    """
    if not bindings:
        return None
    if receipt.get("terminal") is True and isinstance(receipt.get("error"), str):
        source = {"error": receipt["error"]}
    elif receipt.get("complete") is True:
        # The empty JSON Pointer selects the root, distinct from the key at "/".
        source = {
            p: v for p, v in receipt.get("fields", {}).items() if p == "" or p.startswith("/")
        }
        if type(receipt.get("count")) is int:
            source["count"] = receipt["count"]
    else:
        return None
    bad = []
    for key, pointer in bindings.items():
        if pointer not in source or type(source[pointer]) not in (str, int, bool, type(None)):
            return None
        if (
            not isinstance(candidate, dict)
            or key not in candidate
            or type(candidate[key]) is not type(source[pointer])
            or candidate[key] != source[pointer]
        ):
            bad.append(key)
    return bad


def render_error(receipt):
    """Keep terminal control flags in the host. No task or answer template needed."""
    if receipt.get("terminal") is True and isinstance(receipt.get("error"), str):
        return "本地工具已结束，输入检查报错。错误码为 " + receipt["error"] + "。"
    return None
