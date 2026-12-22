"""Descriptive replay on eight local bilingual cases, no qualification."""

import asyncio
import json
import time
from pathlib import Path

from check import HERE, LOCK, call, digest, require, server, verify
from mmlong_rank import research
from olm_review import cli
from retrieval_diagnostic import BUDGET, CASE_SECONDS, CASES, PINS, measure, request

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts


def check_scores(result, n):
    require(
        result["method"] == "mean_cosine"
        and result["participants"] == ["e5-small", "paraphrase-minilm"]
        and all(
            PINS[name] in result["representations"][name]
            for name in result["participants"]
        ),
        "Signatures",
    )
    hits = result["ranking"]
    require(sorted(h["index"] for h in hits) == list(range(n)), "Permutation")
    require(
        [h["score"] for h in hits] == sorted((h["score"] for h in hits), reverse=True),
        "Order",
    )
    for h in hits:
        scores = h["cosines"]
        require(
            set(scores) == set(result["participants"])
            and all(abs(v) <= 1.00001 for v in scores.values())
            and h["score"] == sum(scores.values()) / 2,
            "Fusion",
        )
    return {
        name: max(hits, key=lambda h: h["cosines"][name])["index"]
        for name in result["participants"]
    }


async def run():
    verify()
    with research():
        for name, revision in PINS.items():
            state = verify_artifacts(name)
            require(state["status"] == "ok" and state["revision"] == revision, "Model")
        engine = fingerprint()
        report = {
            "protocol": LOCK,
            "adapter": digest(Path(__file__)),
            "helpers": {
                k: digest(HERE / k)
                for k in (
                    "check.py",
                    "retrieval_diagnostic.py",
                    "mmlong_rank.py",
                    "olm_review.py",
                )
            },
            "engine": engine,
            "policy": BUDGET,
            "models": PINS,
            "scope": "Eight synthetic bilingual cases reused after development. Compare direct rerank, adaptive and symmetric similarity under the same request ceilings. Individual cosine leaders extracted from the joint result. No qualification.",
            "cases": [],
        }
        async with server() as (client, _):
            info = await call(client, "capabilities", {})
            require(
                "dual_cosine" in info["contracts"]["rerank"]["retrieval_mode"],
                "Discovery",
            )
            for i, (lang, q, gold, passages) in enumerate(CASES):
                start = time.monotonic()
                row = {"language": lang, "gold": gold}
                for variant in ("default", "adaptive", "dual"):
                    req = request(
                        q, passages, "adaptive" if variant == "dual" else variant
                    )
                    require(req["policy"] == BUDGET, "Limits")
                    if variant == "dual":
                        req["inputs"]["retrieval_mode"] = "dual_cosine"
                    meta, result = await measure(client, req, gold)
                    row[variant] = meta
                    if variant != "dual":
                        continue
                    require(meta["steps"] == 3 and meta["models"] == 2, "Team")
                    row["single_leaders"] = check_scores(result, len(passages))
                    if i < 2:
                        for prompt in (
                            "Ordena as passagens por relevância",
                            "Rank passages by relevance",
                        ):
                            out = await call(
                                client,
                                "ask",
                                {
                                    "instruction": prompt,
                                    "inputs": req["inputs"],
                                    "policy": BUDGET,
                                },
                            )
                            require(out["result"] == result, "Ask parity")
                        require(
                            (await asyncio.to_thread(cli, req))["result"] == result,
                            "CLI parity",
                        )
                        row["parity"] = True
                row["elapsed"] = time.monotonic() - start
                require(row["elapsed"] <= CASE_SECONDS, "Case")
                report["cases"].append(row)
        require(fingerprint() == engine, "Drift")
        return report


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
