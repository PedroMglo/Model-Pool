"""Recheck the sealed table jobs by applying edits backwards and forwards."""

import json
from collections import Counter

from check import HERE, digest, require
from zone_records import records
from zone_review import PLAN, VERSIONS, WORK, cases, pin

from model_pool_mcp.qualification import seal


def apply(source, changes, remove, insert):
    lines = source.splitlines()
    for edit in reversed(changes):
        cut = edit[remove]["lines"]
        i = edit[remove]["line"] - 1
        if not (0 <= i <= len(lines)) or lines[i : i + len(cut)] != cut:
            return None
        lines[i : i + len(cut)] = edit[insert]["lines"]
    return lines


def replay():
    require(json.loads(PLAN.read_bytes()) == pin(), "Plan drift")
    result = {
        "plan": digest(PLAN),
        "audit": digest(HERE / "zone_replay.py"),
        "records": sorted(r.key for r in records()),
    }
    for key in VERSIONS:
        path = HERE / "results" / f"zone-{key}.json"
        data = json.loads(path.read_bytes())
        work = WORK / key
        exact = Counter()
        for i, ((name, left, right, q), row) in enumerate(
            zip(cases(), data["cases"], strict=True)
        ):
            require(
                name == row["case"]
                and [left, right, right[:-1]]
                == [(work / f"private-{i}-{n}.txt").read_text() for n in range(3)],
                "Input drift",
            )
            for job, observation in row["jobs"].items():
                body = json.loads((work / f"{i}-{job}.json").read_bytes())
                require(seal(body) == observation["response"], "Output drift")
                if job == "count":
                    ok = body == {
                        "characters": len(right),
                        "words": len(right.split()),
                        "lines": len(right.splitlines()),
                    }
                elif job == "literal":
                    coords = [(m["line"], m["column"]) for m in body["matches"]]
                    locations = [
                        (j, k + 1)
                        for j, line in enumerate(right.splitlines(), 1)
                        for k in range(len(line))
                        if line.startswith(q, k)
                    ]
                    ok = coords == locations and len(coords) == body[
                        "count"
                    ] == right.count(q)
                else:
                    a, b = (left, right) if job == "compare" else (right, right[:-1])
                    edits = body["changes"]
                    ok = (
                        apply(a, edits, "before", "after") == b.splitlines()
                        and apply(b, edits, "after", "before") == a.splitlines()
                        and len(edits) == body["count"]
                        and not body["truncated"]
                    )
                require(ok == observation["correct"], "Independent verdict")
                exact[job] += int(ok)
        result[key] = {
            "report": digest(path),
            "correct": dict(exact),
            "cases": len(data["cases"]),
        }
    return result


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))
