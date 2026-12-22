"""Cross-check directional review, batch boundaries and the marginal human workload."""

import asyncio
import json
from collections import Counter
from pathlib import Path

import entailment_queue as trial
from check import HERE, digest, require

from examples.bilingual_entailment import assess, order

REPORT = HERE / "results/entailment-queue.json"


async def boundaries():
    batches = []

    async def predict(q):
        block = q["inputs"]["claim_pairs"]
        require(q["policy"]["max_steps"] == len(block) <= 64, "Steps")
        batches.append(len(block))
        rows = []
        for i, pair in enumerate(block):
            left = pair["evidence"]
            prob = (int(left[1:]) + 1) / 1000 + (0.5 if left.startswith("b") else 0)
            rows.append(
                {
                    "index": i,
                    "scores": {
                        "entailment": prob,
                        "contradiction": 0.0,
                        "neutral": 1 - prob,
                    },
                    "relation": "entailment" if prob > 0.5 else "neutral",
                }
            )
        result = {"relations": rows}
        proof = {
            "value": result,
            "id": "e0",
            "location": {"pair_indices": list(range(len(block)))},
            "capability": "verify_claim",
        }
        return {
            "result": result,
            "evidence": [proof],
            "result_evidence": {"verify": ["e0"]},
            "status": "ok",
        }

    pairs = [("a" + str(i), "b" + str(i)) for i in range(65)]
    rows = await assess(predict, pairs)
    require(
        batches == [64, 64, 2]
        and all(a == (i + 1) / 1000 and b == a + 0.5 for i, (a, b) in enumerate(rows)),
        "Pair order",
    )
    require(await assess(predict, []) == [], "Empty input")
    calls = batches.copy()
    for bad in ([("a", "")], [("a", "b")] * 4097, pairs + [("a", "b" * 901)]):
        try:
            await assess(predict, bad)
        except ValueError:
            continue
        raise ValueError("Malformed proposal accepted")
    require(batches == calls, "Late validation")
    for mode in ("status", "binding", "index", "probability", "evidence"):

        async def change(q, mode=mode):
            r = await predict(q)
            if len(q["inputs"]["claim_pairs"]) == 2:
                if mode == "status":
                    r["status"] = "partial"
                elif mode == "binding":
                    r["result_evidence"]["verify"] = ["e1"]
                elif mode == "index":
                    r["result"]["relations"][0]["index"] = 1
                elif mode == "probability":
                    r["result"]["relations"][0]["scores"]["neutral"] = float("nan")
                else:
                    r["evidence"][0]["location"]["pair_indices"].reverse()
            return r

        try:
            await assess(change, pairs)
        except ValueError:
            continue
        raise ValueError("Partial scores returned")
    return {"steps_per_batch": calls, "invalid_before_submit": 3, "late_failures": 5}


def audit():
    pairs = trial.inputs()
    pin = trial.plan(pairs)
    result = trial.score(pairs, pin)
    require(result == trial.read(REPORT), "Altered report")
    raw = trial.read(trial.PRED)
    requests = []

    async def reconstruct(q):
        requests.append(trial.seal(q))
        raise ValueError("Inspect only")

    for i in range(0, len(pairs), 32):
        try:
            asyncio.run(assess(reconstruct, pairs[i : i + 32]))
        except ValueError as exc:
            require(str(exc) == "Inspect only", "Failed reconstruction")
    require([c["request"] for c in raw["costs"]] == requests, "Text or order changed")
    scores = dict(zip(pairs, raw["scores"], strict=True))
    totals = Counter()
    for label, key, ranks, texts, x, y in trial.panels():
        app, _, view = key.split("/")
        methods = order(ranks, {k: scores[v] for k, v in texts.items()})
        reference = ranks["proposal"]
        weaker = sorted(reference, key=lambda k: (min(scores[texts[k]]), k))
        expected = sorted(
            reference,
            key=lambda k: (reference.index(k) + weaker.index(k), reference.index(k)),
        )
        require(methods["fused"] == expected, "Rank fusion")
        for method, seq in methods.items():
            for pct in (5, 10, 20, 50):
                n = (len(seq) * pct + 99) // 100
                missed = sum(x[i] != y[j] for i, j in seq[n:])
                for origin in (app, "all"):
                    totals[
                        label + "/" + origin + "/" + view,
                        method + "/" + str(pct),
                        "review",
                    ] += n
                    totals[
                        label + "/" + origin + "/" + view,
                        method + "/" + str(pct),
                        "residual",
                    ] += missed
    for key, cells in result["cells"].items():
        for name, c in cells.items():
            require(
                c["review"] == totals[key, name, "review"]
                and c["residual"] == totals[key, name, "residual"]
                and c["errors"] == c["residual"] + c["caught"],
                "Residual errors",
            )
    return {
        "report": digest(REPORT),
        "adapter": digest(Path(__file__)),
        "panels_including_aggregates": len(result["cells"]),
        "batch_bindings": len(requests),
        "controls": asyncio.run(boundaries()),
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
