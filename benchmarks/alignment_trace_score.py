"""Independently reconstruct the expected evidence graph from the two input files."""

import json
from collections import Counter, defaultdict

import alignment_trace as t
from check import digest, require
from delivery import read


def batches(arm, cols, reviewed):
    a, b = t.bitext.ENCODERS
    name = arm.split(".")[0]
    if name == "record_review":
        jobs = [(a, "heading"), (a, "field")]
        if reviewed:
            jobs.append((b, "field"))
    else:
        jobs = [(m, None) for m in ((a, b) if name == "consensus" else [name])]
    primary = []
    for model, role in jobs:
        extra = list(primary) if role and model == b else []
        for side, col in enumerate(cols):
            lines = [
                i + 1
                for i in range(len(col))
                if not role or (i % 5 == 0) == (role == "heading")
            ]
            for at in range(0, len(lines), 128):
                if model == a:
                    primary.append(f"e{2 + len(primary)}")
                yield model, role, side, lines[at : at + 128], extra


def verify(record, arm, cols):
    row = record["row"]
    layout = list(batches(arm, cols, row.get("reason") == "reviewed"))
    steps = 1 + sum((len(lines) + 15) // 16 for _, _, _, lines, _ in layout)
    require(
        row["loads"] == len(layout)
        and record["steps"] == row["steps"] == steps <= 64
        and 0 < row["peak"] <= 3500 * 1024,
        "Costs",
    )
    nodes = record["nodes"]
    if record["status"] == "abstain":
        fail = record["failure"]
        require(
            not nodes
            and not record["ids"]
            and not record["operations"]
            and not row["links"]
            and fail["code"] == row["reason"] == "insufficient_alignment_support"
            and fail["charged_steps"] == ["align"] + ["embed"] * (steps - 1)
            and fail["worker_attempts"] == len(layout)
            and not fail["worker_errors"],
            "Refusal",
        )
        return
    require(
        record["status"] == "ok"
        and not record["failure"]
        and row["links"]
        and len(nodes) == 3 + len(layout),
        "Completeness",
    )
    ids = [f"e{i}" for i in range(len(nodes))]
    require(
        [n["id"] for n in nodes] == ids
        and record["ids"] == {"align": ids[2:]}
        and record["operations"]
        == [["embed", k] for k in ids[2:-1]] + [["align", ids[-1]]],
        "Bindings",
    )
    for i, origin in enumerate(nodes[:2]):
        require(
            origin["capability"] == "text"
            and origin["depends_on"] == []
            and type(origin["source"]) is int
            and origin["source"] == i,
            "Roots",
        )
    for n, (model, role, side, lines, extra) in zip(nodes[2:-1], layout, strict=True):
        loc = n["location"]
        require(
            n["capability"] == "embed"
            and n["depends_on"] == [ids[side], *extra]
            and n["model"] == model
            and n["revision"] == t.bitext.PINS[model]
            and loc["first_line"] == lines[0]
            and loc["passages"] == len(lines) == len(loc["fragment_counts"])
            and all(type(x) is int and 1 <= x <= 16 for x in loc["fragment_counts"])
            and loc.get("role") == role
            and (not role or loc["lines"] == lines),
            "Provider",
        )
        if extra:
            require(n["source"] is None and loc["sources"] == [0, 1], "Escalation")
        else:
            require(
                type(n["source"]) is int
                and n["source"] == side
                and "sources" not in loc,
                "Source",
            )
    last = nodes[-1]
    require(
        last["capability"] == "align"
        and last["depends_on"] == ids[2:-1]
        and last["source"] is None
        and last["location"]["sources"] == [0, 1],
        "Delivery",
    )


def comparable(r):
    return {
        k: v for k, v in r.items() if k not in ("peak", "seconds", "denials", "parity")
    }


def audit(case, old, arm, cols):
    current = case["main"]
    verify(current, arm, cols)
    row = current["row"]
    require(
        case["denials"] == ["independent_verification_unavailable", "step_budget"]
        and 0 < case["seconds"] <= 120
        and 0 < case["required"] <= row["steps"]
        and len(case["others"]) == old["parity"],
        "Control",
    )
    for repeat in case["others"]:
        verify(repeat, arm, cols)
        require(
            comparable(repeat["row"]) == comparable(row)
            and repeat["nodes"] == current["nodes"],
            "Interface",
        )
    return Counter(
        calls=1,
        denials=2,
        parity=len(case["others"]),
        links=len(row["links"]),
        suggestions=len(row.get("suggestions", [])),
        traced=int(current["status"] == "ok"),
        refusals=int(current["status"] == "abstain"),
        changed=int(comparable(row) != comparable(old)),
        loads=row["loads"],
        steps=row["steps"],
        seconds=case["seconds"],
    )


def report():
    conf = t.pin()
    done = read(t.DONE)
    require(conf == read(t.PLAN) and done["plan"] == digest(t.PLAN), "Plan")
    items = t.groups()
    require(set(done["hashes"]) == {str(i) for i in range(len(items))}, "Population")
    totals = defaultdict(Counter)
    measurements = set()
    maximum = 0
    for j, item in enumerate(items):
        path = t.ROOT / f"block-{j}.json"
        require(digest(path) == done["hashes"][str(j)], "Receipt")
        block = read(path)
        old = read(t.prior.WORK / str(j))
        name = item["name"]
        require(
            block["protocol"] == old["protocol"]
            and set(block["cases"]) == set(item["views"])
            and 0 < block["seconds"] <= t.TIME,
            "Block",
        )
        for view, cols, arms in t.order(item, j):
            runs = block["cases"][view]
            require(
                runs["revoked"] == "invalid_reference"
                and runs["order"] == arms
                and set(runs["rows"]) == set(arms) == set(old["cases"][view]),
                "View",
            )
            totals[name]["revoked"] += 1
            for arm, case in runs["rows"].items():
                totals[name].update(audit(case, old["cases"][view][arm], arm, cols))
                maximum = max(maximum, case["main"]["row"]["peak"])
                if name != "accounting":
                    measurements.add((name, view, arm))
    overall = sum(totals.values(), Counter())
    require(
        len(measurements) == 36
        and overall["calls"] == 64
        and overall["parity"] == 9
        and overall["revoked"] == 12,
        "Totals",
    )
    return {
        "plan": digest(t.PLAN),
        "seal": digest(t.DONE),
        "measurements": len(measurements),
        "results": dict(totals),
        "total": overall,
        "worker_peak_kib": maximum,
        "passed": overall["changed"] == 0,
        "promotion": False,
        "scope": "Replay of 36 previously measured conditions plus four separate record-review calls. Refusals counted separately. No retrospective modification, new population or independent qualification.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
