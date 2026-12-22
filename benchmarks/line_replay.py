"""Reconstruct line decisions and substring outcomes independently of the MCP."""

import json
import re
from collections import Counter

from check import HERE, digest, require, verify
from line_records import PLAN, REPORT, audit, read
from line_trial import cases

from model_pool_mcp.qualification import seal


def replay(lines, refs, control):
    terms = [re.compile(r"(?<![\w-])" + re.escape(t) + r"(?![\w-])") for t in refs]
    if control and any(sum(line.count(t) for line in lines) > 500 for t in refs):
        return "truncated", None, None
    rows = []
    for number, line in enumerate(lines, 1):
        if not all(t in line for t in refs):
            continue
        if control:
            rows.append((number, None))
        else:
            hits = [t.search(line) for t in terms]
            if all(hits):
                rows.append(
                    (number, [{"start": m.start(), "end": m.end()} for m in hits])
                )
    if len(rows) != 1:
        return "ambiguous_line" if rows else "no_matching_line", None, None
    number, spans = rows[0]
    if control:
        return "accept", number, None
    match = {
        "page": None,
        "line": number,
        "column": spans[0]["start"] + 1,
        "spans": spans,
    }
    result = {
        "method": "unique_line",
        "matches": [match],
        "count": 1,
        "truncated": False,
        "case_sensitive": True,
        "verification": {"verified": True, "method": "unique_line_recount"},
    }
    return "accept", number, seal(result)


def verify_source():
    verify()
    pin, data = read(PLAN), read(REPORT)
    audit(pin, data)
    source = HERE.parent / "artifacts/benchmarks/v1/linelookup/rules.txt"
    require(digest(source) == pin["dataset"], "Source drift")
    text = source.read_text()
    jobs = cases(text)
    require(seal(jobs) == pin["partition"], "Partition drift")
    counts = {}
    for job, row in zip(jobs, data["rows"], strict=True):
        require(row["key"] == seal(job), "Case drift")
        for field in ("choice", "control"):
            expected, number, proof = replay(
                text.splitlines(), job["refs"], field == "control"
            )
            correct = (
                job["gold"] == [number]
                if expected == "accept"
                else expected
                == {"missing": "no_matching_line", "ambiguous": "ambiguous_line"}.get(
                    job["group"]
                )
            )
            x = row[field]
            require(
                x["decision"] == expected
                and x["correct"] is correct
                and x.get("result") == proof,
                "Replay drift",
            )
            counts.setdefault(field, Counter())[
                expected + ("_ok" if correct else "_error")
            ] += 1
    return {"plan": digest(PLAN), "report": digest(REPORT), "outcomes": counts}


if __name__ == "__main__":
    print(json.dumps(verify_source(), sort_keys=True, indent=2))
