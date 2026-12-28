"""Present two authorized source versions without losing unchanged context.

The caller supplies text and controls disclosure. This module reads no files.
The optional unified view must reproduce every input line on both sides.
"""

import json
from difflib import SequenceMatcher

if __package__:
    from .route_source import physical_lines
else:
    from route_source import physical_lines

MAX_BYTES = 256 * 1024
MAX_LINES = 4096
SEPARATOR = "\n--- after ---\n"
LEGEND = (
    "Complete unified diff. A space means both versions, "
    "minus means before only and plus means after only.\n"
)


def _round_trip(patch, old, new):
    """Check every line, including prefixes in source lines that resemble a patch."""
    if len(patch) < 4 or patch[:2] != ["--- before\n", "+++ after\n"]:
        return False
    if patch[2] != f"@@ -1,{len(old)} +1,{len(new)} @@\n":
        return False
    before = []
    after = []
    for line in patch[3:]:
        if not line or line[0] not in " +-":
            return False
        if line[0] != "+":
            before.append(line[1:])
        if line[0] != "-":
            after.append(line[1:])
    return before == old and after == new


def full_text(before, after):
    """Keep the boundary unambiguous when a file contains our separator."""
    plain = "--- before ---\n" + before + SEPARATOR + after
    if plain.find(SEPARATOR) != plain.rfind(SEPARATOR):
        return json.dumps({"before": before, "after": after}, ensure_ascii=False)
    return plain


def prepare(before, after):
    """Return (presentation, text). Preserve both complete inputs in either form."""
    versions = before, after
    if not all(type(v) is str and "\0" not in v for v in versions):
        raise ValueError("supply two UTF-8 texts without NUL")
    if sum(len(v.encode("utf-8")) for v in versions) > MAX_BYTES:
        raise ValueError("combined input exceeds 256 KiB")
    plain = full_text(before, after)
    if any(not v.endswith("\n") or v.count("\n") > MAX_LINES for v in versions):
        return "both", plain
    old, new = (physical_lines(v, keepends=True) for v in versions)
    if old == new:
        return "both", plain
    patch = ["--- before\n", "+++ after\n", f"@@ -1,{len(old)} +1,{len(new)} @@\n"]
    # Preserve repeated source lines on typical files. Bound matching work on large inputs.
    matcher = SequenceMatcher(None, old, new, autojunk=max(len(old), len(new)) > 1024)
    for tag, a, b, c, d in matcher.get_opcodes():
        if tag == "equal":
            patch.extend(" " + line for line in old[a:b])
        else:
            patch.extend("-" + line for line in old[a:b])
            patch.extend("+" + line for line in new[c:d])
    if not _round_trip(patch, old, new):
        return "both", plain
    candidate = LEGEND + "".join(patch)
    if len(candidate.encode("utf-8")) * 10 > len(plain.encode("utf-8")) * 9:
        return "both", plain
    return "joined", candidate
