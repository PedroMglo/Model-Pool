"""Descriptive cross-source check of the same review rules, with no pooling."""

import json
from pathlib import Path

from additional_records import RESULTS, clinc_support, missing_support, spoken_requests
from check import HERE, digest, require
from clinc_transfer import group
from squad_context import read

from model_pool_mcp.open_set import open_set
from model_pool_mcp.qualification import read_record

PAIR = "bm25-e5-small.unanimous"


def cohorts():
    yield "banking77.en", group(missing_support())
    yield (
        "clinc.en",
        {
            name.removeprefix("known."): pair
            for name, pair in group(clinc_support()).items()
            if name.startswith("known.")
        },
    )
    for locale in ("pt-PT", "en-US"):
        rows = group(
            r
            for r in spoken_requests()
            if r.scope.language == locale and r.configuration.startswith("open.")
        )
        yield "minds14." + locale, {k.removeprefix("open."): v for k, v in rows.items()}


def report():
    rules = read(HERE / "banking-plan.json")["deciders"]
    results = {}
    for cohort, pairs in cohorts():
        require(set(pairs) == set(rules), "Rule coverage")
        results[cohort] = {}
        for name, (known, other) in pairs.items():
            for record in (known, other):
                path = (
                    HERE.parent
                    / "artifacts/benchmarks/experiments"
                    / (record.key + ".json")
                )
                require(
                    record == read_record(path) and bool(record.blockers()), "Record"
                )
            row = open_set(known, other, 10)
            results[cohort][name] = {
                "records": row["records"],
                **row["pooled"],
                "unsupported_false": row["unsupported"]["false"],
                "withheld_supported": row["supported"]["withheld"],
                "loss": {
                    str(w): open_set(known, other, w)["loss"]["total"]
                    for w in (1, 10, 50)
                },
                "unsupported_share_supremum_at_98": row["sensitivity"][
                    "unsupported_share_supremum_at_98"
                ],
            }
    common = [
        k
        for k in rules
        if all(methods[k]["observed_precision_ge_98"] for methods in results.values())
    ]
    gains = {
        k: {
            cohort: methods[k]["loss"]["10"] - methods[PAIR]["loss"]["10"]
            for cohort, methods in results.items()
        }
        for k in rules
        if k != PAIR
    }
    return {
        "adapter": digest(Path(__file__)),
        "inputs": {
            p: digest(RESULTS / p)
            for p in ("banking-missing.json", "clinc.json", "minds.json")
        },
        "all_above_threshold": common,
        "pair_savings_vs": gains,
        "populations": results,
        "scope": "Post hoc. Open catalogues only. CLINC uses the known arm. Two MInDS languages count as one source. No data pooled. Different engines and consumers, common price, no measured inference savings or automatic qualification.",
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, allow_nan=False, indent=2))
