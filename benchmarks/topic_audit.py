"""Exercise topic review boundaries and reject altered public and private counts."""

import asyncio
import json
from copy import deepcopy

from check import HERE, digest, require
from topic_records import REPORT, audit, records
from topic_score import costs, counts, decide, score
from topic_trial import GROUPS, WORK

from examples.topic_review import review


def reply(cap, data, location, tag):
    return {
        "status": "ok",
        "result": data,
        "evidence": [
            {
                "id": "a",
                "value": data,
                "depends_on": [],
                "capability": cap,
                "location": location,
            }
        ],
        "result_evidence": {tag: ["a"]},
    }


async def replay(change):
    calls = []

    async def invoke(req):
        calls.append(req)
        index = len(calls)
        if index <= 2:
            role = "passage" if index == 1 else "query"
            require(req["inputs"]["embedding_role"] == role, "Role order")
            vectors = (
                [[1.0, 0.0], [0.0, 1.0]]
                if index == 1
                else [[1.0, 0.0], [2**-0.5, 2**-0.5], [0.0, 1.0]]
            )
            r = reply(
                "embed",
                {
                    "role": role,
                    "representation_id": "shared",
                    "vectors": vectors,
                    "dimension": 2,
                },
                {},
                "embed",
            )
        else:
            require(
                req["inputs"]["claim_pairs"]
                == [
                    {"evidence": text, "claim": "This text is about " + label + "."}
                    for text, label in zip(
                        ["one", "two", "three"], ["left", "left", "right"], strict=True
                    )
                ],
                "Check proposed label only",
            )
            rows = [
                {
                    "index": i,
                    "scores": {"entailment": s, "neutral": 1 - s, "contradiction": 0.0},
                    "relation": "entailment",
                }
                for i, s in enumerate([0.8, 0.9, 0.7999])
            ]
            r = reply(
                "verify_claim",
                {"relations": rows},
                {"pair_indices": [0, 1, 2]},
                "verify",
            )
        change(index, r)
        return r

    return await review(invoke, ["one", "two", "three"], ["left", "right"], "en", {})


async def controls():
    out = await replay(lambda *args: None)
    require([v["suggestion"] for v in out] == ["left", None, None], "Threshold and tie")
    rejected = []
    for name, position, mutate in (
        ("changed space", 2, lambda r: r["result"].update(representation_id="other")),
        ("wrong role", 1, lambda r: r["result"].update(role="query")),
        ("invalid vector", 2, lambda r: r["result"]["vectors"][0].clear()),
        ("short batch", 2, lambda r: r["result"]["vectors"].pop()),
        ("wrong binding", 3, lambda r: r.update(result_evidence={})),
        ("lost evidence", 3, lambda r: r["evidence"][0].update(value={})),
        ("partial review", 3, lambda r: r.update(status="partial")),
        ("pair order", 3, lambda r: r["result"]["relations"].reverse()),
        ("missing pair", 3, lambda r: r["result"]["relations"].pop()),
        (
            "pair map",
            3,
            lambda r: r["evidence"][0]["location"]["pair_indices"].reverse(),
        ),
        (
            "invalid score",
            3,
            lambda r: r["result"]["relations"][0]["scores"].update(neutral=0.8),
        ),
    ):
        try:
            await replay(
                lambda i, r, p=position, apply=mutate: apply(r) if i == p else None
            )
        except ValueError:
            rejected.append(name)
        else:
            raise ValueError(name)
    return rejected


def main():
    rejected = asyncio.run(controls())
    report = json.loads(REPORT.read_bytes())
    audit(report)
    ledger = list(records())
    require(
        len(ledger) == len({r.key for r in ledger}) == 24
        and all("no_independent_evaluation" in r.blockers() for r in ledger),
        "Development scope",
    )
    payload = json.loads((WORK / "daily-pt-0.json").read_bytes())
    labels = [r[1] for r in GROUPS["daily"][:4]]

    def panel(r):
        return r["panels"]["daily-pt"]

    def verify_private(row):
        list(decide(row, labels))
        costs([row["costs"]] * 4)

    for name, func, source, mutate in (
        (
            "changed top score",
            verify_private,
            payload,
            lambda r: r["direct"][0].__setitem__(0, -1),
        ),
        (
            "wrong preferred label",
            verify_private,
            payload,
            lambda r: r["team"][0].update(proposed="unknown"),
        ),
        (
            "wrong second check",
            verify_private,
            payload,
            lambda r: r["team"][0].update(support=-1),
        ),
        (
            "missing proposer cost",
            verify_private,
            payload,
            lambda r: r["costs"].pop(12),
        ),
        (
            "over budget",
            verify_private,
            payload,
            lambda r: r["costs"][0].__setitem__(2, 61),
        ),
        ("missing language", audit, report, lambda r: r["panels"].pop("daily-en")),
        (
            "changed denominator",
            audit,
            report,
            lambda r: panel(r)["methods"]["team"].update(coverage=2),
        ),
        (
            "impossible missing",
            audit,
            report,
            lambda r: panel(r)["methods"]["e5"].update(missing_accepted=17),
        ),
        (
            "omitted steps",
            audit,
            report,
            lambda r: panel(r)["costs"]["team"].update(steps=48),
        ),
        ("promotion", audit, report, lambda r: r.update(promotion=True)),
    ):
        altered = deepcopy(source)
        mutate(altered)
        try:
            func(altered)
        except ValueError:
            rejected.append(name)
        else:
            raise ValueError(name)
    blank = counts([0, None], [None, None])
    require(blank["precision"] is None and blank["coverage"] == 0, "Empty denominator")
    truth = [0] * 32 + [None] * 16
    answers = {
        name: 0
        for name in (
            "direct",
            "e5",
            "direct_guard",
            "e5_guard",
            "entailment_guard",
            "team",
        )
    }
    raw = {name: (0, 0.8, 0.1) for name in ("direct", "e5", "entailment")}
    matched = score(
        truth, [(answers | {"team": 0 if i == 47 else None}, raw) for i in range(48)]
    )
    require(
        matched["methods"]["team"]["missing_accepted"] == 1
        and all(
            r["accepted"] == r["correct"] == 1 for r in matched["matched"].values()
        ),
        "Score ties use frozen position",
    )
    return {
        "report": digest(REPORT),
        "checker": digest(HERE / "topic_audit.py"),
        "records": digest(HERE / "topic_records.py"),
        "development": len(ledger),
        "rejected": rejected,
    }


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
