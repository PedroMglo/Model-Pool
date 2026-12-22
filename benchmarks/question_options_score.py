"""Audit disaggregated, sealed option predictions, without rerunning inference."""

import json
from pathlib import Path

import question_options as q
from belebele_score import classify
from check import HERE, digest, require
from paired import interval

b = q.b
MODES = ("question", *q.MODES, "agreement", "rotated")


def same_passage(a, c, links, passages):
    return sum(a[i] != c[j] and passages[a[i]] == passages[c[j]] for i, j in links)


def compare(a, c, prior, options, combined, passages):
    question, choices, together = (r["links"] for r in (prior, options, combined))
    for row in (prior, options, combined):
        require(not row.get("error") and all(row.get("parity", [])), "Invalid run")
        classify(a, c, row["links"])
    pairs = set(map(tuple, question))
    shared = pairs.intersection(map(tuple, choices))
    rotated = pairs.intersection((i, (j + 1) % len(c)) for i, j in choices)
    result = {}
    for mode, links, rows in (
        ("question", question, [prior]),
        ("options", choices, [options]),
        ("combined", together, [combined]),
        ("agreement", shared, [prior, options]),
        ("rotated", rotated, [prior, options]),
    ):
        stats = classify(a, c, links)[0]
        result[mode] = {
            **stats,
            "same_passage_errors": same_passage(a, c, links, passages),
            **{k: sum(r[k] for r in rows) for k in ("seconds", "steps", "loads")},
        }
    return result


def summarize(blocks):
    result = {}
    for arm in q.ARMS:
        result[arm] = {}
        for mode in MODES:
            parts = [r[arm][mode] for r in blocks]
            totals = {k: sum(r[k] for r in parts) for k in parts[0]}
            n = totals["accepted"]
            savings = [
                (
                    i,
                    r[arm]["question"]["loss"] - r[arm][mode]["loss"],
                    r[arm][mode]["sources"],
                )
                for i, r in enumerate(blocks)
            ]
            result[arm][mode] = {
                **totals,
                "coverage": n / totals["sources"],
                "precision": totals["correct"] / n if n else None,
                "recall": totals["correct"] / totals["available"]
                if totals["available"]
                else None,
                "saved": sum(x for _, x, _ in savings),
                "saved_per_source_interval": interval(savings),
            }
    return result


def score():
    plan = b.read(q.PLAN)
    groups, data = q.inputs()
    require(
        plan["study"] == digest(HERE / "question_options.py")
        and plan["protocol"] == b.LOCK
        and plan["control"] == digest(q.ORIGINAL)
        and plan["data"] == b.seal(data)
        and plan["partition"] == b.seal(groups)
        and q.original() == b.read(q.ORIGINAL)
        and b.read(q.WORK / "seal") == q.receipt(),
        "Integrity",
    )
    counts = {"calls": 0, "controls": 0, "parity": 0}
    passages = {}
    for line in (b.BASE / "eng.raw").read_text().splitlines():
        item = json.loads(line)
        passage = b.seal(item["link"])
        passages[b.seal([passage, item["question_number"]])] = passage
    siblings = {v: dict.fromkeys(b.ARMS, 0) for v in q.VIEWS}
    reports = {v: [] for v in q.VIEWS}
    elapsed = []
    for i, group in enumerate(groups):
        old = b.read(b.WORK / f"{i}.json")
        new = b.read(q.WORK / f"{i}.json")
        require(
            0 < new["seconds"] < b.LIMIT
            and new["protocol"] == old["protocol"]
            and set(new["cases"]) == set(q.VIEWS),
            "Block",
        )
        elapsed.append(new["seconds"])
        for v in q.VIEWS:
            rows = new["cases"][v]
            require(
                set(rows) == set(q.MODES)
                and all(set(r) == set(q.ARMS) for r in rows.values()),
                "Methods",
            )
            comparisons = {}
            for name, record in old["cases"][v].items():
                siblings[v][name] += same_passage(*group[v], record["links"], passages)
            for arm in q.ARMS:
                calls = [rows[m][arm] for m in q.MODES]
                for r in calls:
                    require(
                        r["controls"] == (4 if arm == "margin" else 1)
                        and len(r.get("parity", []))
                        == (3 if arm == "margin" and v == "partial" and i == 0 else 0),
                        "Controls",
                    )
                    counts["calls"] += 1
                    counts["controls"] += r["controls"]
                    counts["parity"] += len(r.get("parity", []))
                comparisons[arm] = compare(
                    *group[v], old["cases"][v][arm], *calls, passages
                )
            reports[v].append(comparisons)
    return {
        "protocol": b.LOCK,
        "plan": digest(q.PLAN),
        "scorer": digest(Path(__file__)),
        "seal": digest(q.WORK / "seal"),
        "elapsed": elapsed,
        **counts,
        "question_same_passage_errors": siblings,
        "results": {v: summarize(rows) for v, rows in reports.items()},
        "blocks": reports,
        "scope": plan["analysis"],
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
