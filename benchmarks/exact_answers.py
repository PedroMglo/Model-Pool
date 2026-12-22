"""Audit rendered critical answers. Reuse sealed Q07 outcomes without reranking."""

import asyncio
import json
from collections import Counter
from pathlib import Path

from check import HERE, LOCK, call, digest, require, server, verify
from selection_review import greedy, inventory
from selection_stdio import LIMITS, ORIGINAL, PROMPTS, WORK, validate

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.presentation import render


def totals():
    groups, _, seal = inventory()
    previous = json.loads(ORIGINAL.read_text())["groups"]
    report = json.loads((HERE / "results/q07-stdio.json").read_text())
    require(
        report["receipt"]["inventory"] == seal
        and report["receipt"]["previous"] == digest(ORIGINAL),
        "Inventory",
    )
    require(report["sealed"] == digest(WORK / "sealed.json"), "Observations")
    pins = json.loads((WORK / "sealed.json").read_text())
    require(len(pins) == 4752, "Cases")
    for j, (group, items) in enumerate(sorted(groups.items())):
        cases = sorted(items)
        first = previous[group]
        require(
            first["verified"] == len(cases) == 100
            and first["stdio"]["id"] == cases[0][0],
            "First",
        )
        gaps = []
        for i, (name, _, _) in enumerate(cases[1:]):
            path = WORK / f"case-{j:02}-{i:02}.json"
            require(digest(path) == pins[path.name], "Case")
            key, identity, row = json.loads(path.read_text())
            require(
                (group, name, "ok") == (key, identity, row["status"])
                and int(row["gap"]) == row["gap"],
                "Gap",
            )
            gaps.append(int(row["gap"]))
        require(sum(gaps) == report["groups"][group]["gap_sum"], "Subtotal")
        # Only the mean over the 100 integral gaps survived the original component run.
        total = 100 * first["mean_greedy_gap"]
        require(abs(total - round(total)) < 1e-6 and round(total) >= sum(gaps), "Group")
        gaps.insert(0, round(total) - sum(gaps))
        for i, ((_, capacity, items), gap) in enumerate(zip(cases, gaps, strict=True)):
            fields = {
                "values": items[::2],
                "weights": items[1::2],
                "capacity": capacity,
            }
            value = greedy(capacity, fields["values"], fields["weights"]) + gap
            require(0 <= value <= sum(fields["values"]), "Range")
            yield i, fields, value


def replay():
    projections = Counter(cases=0, changed_value=0, largest_error=0)
    sample = []
    for i, fields, value in totals():
        answer = render(
            "optimize",
            {"selected": [], "total_value": float(value)},
            lambda pt, en: en,
            None,
            rank_fusion=False,
        )
        error = abs(float(answer.split()[-1]) - value)
        projections["cases"] += 1
        projections["changed_value"] += error != 0
        projections["largest_error"] = max(projections["largest_error"], int(error))
        if i == 0:
            sample.append((fields, value))
    require(len(sample) == 48 and projections["cases"] == 4800, "Coverage")
    return projections, sample


async def run():
    verify()
    projection, sample = replay()
    counts = Counter()
    policy = {**LIMITS, "risk": "critical"}
    async with server() as (session, _):
        for fields, value in sample:
            for language, prompt, word, stats in zip(
                ("pt", "en"),
                PROMPTS,
                ("valor", "value"),
                ("Calcula a média", "Calculate the mean"),
                strict=True,
            ):

                async def ask(prompt, fields):
                    return await call(
                        session,
                        "ask",
                        {
                            "instruction": prompt,
                            "inputs": fields,
                            "policy": policy,
                            "presentation": "diagnostic",
                        },
                    )

                out = await ask(prompt, fields)
                require(
                    out["status"] == "ok" and validate(out, fields) == value, "Optimum"
                )
                counts["selection_verified"] += 1
                counts["selection_exact"] += float(out["answer"].split()[-1]) == value
                counts["selection_language"] += word in out["answer"].split()
                values = fields["values"]
                out = await ask(stats, {"values": values})
                if out["status"] == "abstain":
                    require(
                        out["error"]["code"] == "independent_verification_unavailable"
                        and not out["execution"]["steps"],
                        "Abstention",
                    )
                    counts["stats_abstained"] += 1
                    continue
                require(out["status"] == "ok", "Statistics")
                result = out["result"]
                source, proof = out["evidence"]
                ex = out["execution"]
                require(
                    result["verification"]
                    == {"method": "integer_moments", "verified": True}
                    and source["capability"] == "stats"
                    and proof["capability"] == "integer_moments"
                    and proof["depends_on"] == [source["id"]]
                    and proof["id"] in out["result_evidence"]["stats"]
                    and ex["models_loaded"] == ex["generative_calls"] == 0
                    and ex["steps_used"] == 2,
                    "Trace",
                )
                require(
                    result["count"] == len(values)
                    and result["sum"] == sum(values)
                    and result["mean"] == sum(values) / len(values),
                    "Statistics values",
                )
                counts["stats_verified"] += 1
                label, mean, *_ = out["answer"].split()
                counts["stats_exact"] += float(mean) == result["mean"]
                counts["stats_language"] += label == (
                    "Média" if language == "pt" else "Mean"
                )
    return {
        "adapter": digest(Path(__file__)),
        "protocol": LOCK,
        "engine": fingerprint(),
        "source": digest(HERE / "results/q07-stdio.json"),
        "projection": projection,
        "stdio": counts,
        "scope": "Presentation replay only for 4800 totals. First per group (48) via critical ask in PT and EN for selection and mean. Known cases, no promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2, sort_keys=True))
