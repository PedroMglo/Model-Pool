"""Confirm frozen bilingual review on matched genres and run a real two-stage consumer."""

import asyncio
import fcntl
import json
import os
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import inference_transfer as trial
from check import HERE, call, digest, require, server
from inference_transfer import read, save

from examples.paired_claims import triage

BASE = trial.BASE
N = 9815
WORK = BASE / "inference-matched"
PLAN = HERE / "inference-matched-plan.json"
SOURCE = HERE / "inference-matched-sources.json"
REPORT = HERE / "results/inference-matched.json"
PREVIOUS = HERE / "results/inference-transfer.json"
CUTOFF = {"en": 0.9845351576805115, "pt": 0.9922010898590088}
ORIGINAL_PLAN = trial.plan


def design():
    pin = ORIGINAL_PLAN()
    pin["population"] = (
        "All 9815 GLUE validation_matched identifiers in each language. Same corpus family, same provider, translated text. No external qualification."
    )
    pin["adapters"].update(
        {
            str(path.relative_to(HERE.parent)): digest(path)
            for path in (
                SOURCE,
                Path(__file__),
                HERE.parent / "examples/paired_claims.py",
                PREVIOUS,
            )
        }
    )
    pin.update(
        {
            "single_cutoffs": CUTOFF,
            "replication": "Same rules as mismatched. Additional thresholds fixed to match the first trial's 1636 decisions per language. Also compare best scores at identical volume on this panel, ties by integer identifier. Do not select by reference.",
            "consumer": "Fresh English pass across four equally spaced shards. Only results at score >= .98 sent for Portuguese review. Require same label with score >= .98. Compare all decisions to full paired rule. No caching across arms. No independent-verifier claim.",
            "joint_case_seconds": 480,
        }
    )
    return pin


async def evaluate(part, work):
    requests = []
    async with server() as (session, version):
        require(version == trial.PROTOCOL, "MCP version")

        async def analyze(q):
            start = time.monotonic()
            out = await call(session, "analyze", {"request": q})
            elapsed = time.monotonic() - start
            ex = out["execution"]
            require(
                ex["steps_used"] == len(q["inputs"]["claim_pairs"])
                and ex["models_loaded"] == 1
                and ex["steps"] == ["verify_claim"]
                and ex["generative_calls"] == 0
                and elapsed < 95
                and 0 < ex["peak_tree_rss_kib"] <= 3072 * 1024,
                "Consumer budget",
            )
            proof = out["evidence"][0]["provenance"]
            require(
                proof["revision"] == trial.REV and proof["model"] == trial.MODEL,
                "Provider",
            )
            requests.append(
                {
                    "request": trial.seal(q),
                    "steps": ex["steps_used"],
                    "language": q["language"],
                    "rss_kib": ex["peak_tree_rss_kib"],
                    "ms": round(1000 * elapsed, 3),
                }
            )
            return out

        answers = await triage(analyze, work)
    save(WORK / f"cascade-{part}.json", {"answers": answers, "requests": requests})


def consumer(task):
    part, work = task
    models = (trial.root() / "models").resolve()
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        (Path(tmp) / "models").symlink_to(models, target_is_directory=True)
        with patch.dict(os.environ, MODEL_POOL_HOME=tmp):
            require(trial.fingerprint() == read(PLAN)["engine"], "Worker profile")
            asyncio.run(evaluate(part, work))


def cascade_pin():
    return {
        f"cascade-{p}": digest(WORK / f"cascade-{p}.json") for p in range(trial.JOBS)
    }


def cascade():
    start = time.monotonic()
    require(
        design() == read(PLAN) and trial.receipt() == read(WORK / "sealed.json"),
        "Changed trial",
    )
    data = trial.rows()
    shards = [{} for _ in range(trial.JOBS)]
    for j, key in enumerate(sorted(data["en"])):
        shards[j % trial.JOBS][key] = {lang: group[key] for lang, group in data.items()}
    with ProcessPoolExecutor(max_workers=trial.JOBS) as pool:
        list(pool.map(consumer, enumerate(shards)))
    require(time.monotonic() - start < read(PLAN)["total_seconds"], "Consumer time")
    save(WORK / "cascade-seal.json", cascade_pin())


def summarize():
    from inference_score import compare, score, summarize

    require(cascade_pin() == read(WORK / "cascade-seal.json"), "Changed cascade")
    report = score()
    gold = trial.rows(labels=True)["en"]
    ids = sorted(gold)
    truth = [gold[i] for i in ids]
    predictions = {"en": {}, "pt": {}}
    for path in (WORK / "responses").glob("*.json"):
        row = read(path)
        lang = row["key"].split("-")[0]
        for idx, r in zip(row["ids"], row["predictions"], strict=True):
            predictions[lang][idx] = (max(r["scores"].values()), r["relation"])
    answers = {}
    requests = []
    for p in range(trial.JOBS):
        out = read(WORK / f"cascade-{p}.json")
        group = {int(i): a for i, a in out["answers"].items()}
        require(set(group) == set(ids[p :: trial.JOBS]), "Consumer shard")
        answers.update(group)
        requests.extend(out["requests"])
    accepted = [answers[i] for i in ids]
    total = sum(x is not None for x in accepted)
    for i in ids:
        a, b = (predictions[lang][i] for lang in ("en", "pt"))
        expected = a[1] if min(a[0], b[0]) >= 0.98 and a[1] == b[1] else None
        require(answers[i] == expected, "Adaptive route changed result")
    require(
        summarize(truth, accepted) == report["scores"]["agreement_98"], "Full policy"
    )
    counts = {
        lang: sum(q["steps"] for q in requests if q["language"] == lang)
        for lang in predictions
    }
    require(
        counts == {"en": N, "pt": report["scores"]["en_98"]["accepted"]},
        "Charged cascade",
    )
    report["cascade"] = {
        "receipt": trial.seal(cascade_pin()),
        "calls": len(requests),
        "steps": counts,
        "summed_ms": round(sum(q["ms"] for q in requests), 3),
        "max_rss_kib": max(q["rss_kib"] for q in requests),
        "exact_matches": len(answers),
    }
    for lang, rows in predictions.items():
        ranked = sorted(ids, key=lambda i: (-rows[i][0], i))
        keep = set(ranked[:total])
        for method, output in (
            (
                "frozen",
                [rows[i][1] if rows[i][0] >= CUTOFF[lang] else None for i in ids],
            ),
            ("same_count", [rows[i][1] if i in keep else None for i in ids]),
        ):
            key = f"{lang}_{method}"
            report["scores"][key] = summarize(truth, output)
            report["transitions"][key + "_vs_agreement_98"] = compare(
                truth, output, accepted
            )
    return report


if __name__ == "__main__":
    with (
        (WORK / ".lease").open("a") as lease,
        patch.multiple(trial, WORK=WORK, N=N, PLAN=PLAN, SOURCES=SOURCE, plan=design),
    ):
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if sys.argv[1:] == ["plan"]:
            save(PLAN, design())
        elif sys.argv[1:] == ["predict"]:
            trial.collect()
        elif sys.argv[1:] == ["cascade"]:
            cascade()
        elif sys.argv[1:] == ["score"]:
            result = summarize()
            if REPORT.exists():
                require(read(REPORT) == result, "Score drift")
            else:
                save(REPORT, result)
            print(json.dumps(result["cascade"]))
        else:
            raise ValueError("Expected plan, predict, cascade or score")
