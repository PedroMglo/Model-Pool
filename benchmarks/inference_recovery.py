"""Account for structurally empty source fields, without retrying failed batches."""

import fcntl
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import inference_repeat as repeat
import inference_transfer as trial
from check import HERE, digest, require
from inference_repeat import PLAN, REPORT, SOURCE, WORK, N
from inference_transfer import read, save

RECOVERY = HERE / "inference-recovery-plan.json"
ORIGINAL_VALIDATE = trial.validate_batch


def empty(q):
    return [
        i
        for i, pair in enumerate(q["inputs"]["claim_pairs"])
        if not pair["evidence"].strip()
    ]


def skipped(key, ids, q):
    # No worker measurements exist for a request rejected at schema validation.
    return {
        "key": key,
        "ids": ids,
        "request": trial.seal(q),
        "error": "empty_premise",
        "empty_indices": empty(q),
        "predictions": [],
        "worker": None,
        "sequence": -1,
        "steps": 0,
        "loads": 0,
        "rss_kib": 0,
        "ms": 0,
    }


def validate(row, key, ids, q):
    if empty(q):
        require(row == skipped(key, ids, q), "Unexpected results on malformed data")
    else:
        ORIGINAL_VALIDATE(row, key, ids, q)


def amendment():
    require(repeat.design() == read(PLAN), "Frozen design")
    faults = {k: empty(q) for k, ids, q in trial.tasks(trial.rows()) if empty(q)}
    require(
        len(faults) == 5
        and all(k.startswith("pt-") and len(v) == 1 for k, v in faults.items()),
        "Unexpected data",
    )
    return {
        "plan": digest(PLAN),
        "adapter": digest(Path(__file__)),
        "malformed": faults,
        "decision": "No threshold changes or retrials. Keep 320 missing Portuguese decisions in the denominator of 9815. English remains complete. Record zero worker cost for malformed requests without model output. Evaluate conditional review only where both full arms can run. Abstain otherwise. Compare at same count both overall and on eligible pairs.",
        "scope": "Before evaluation labels. Structural source defects stopped two collectors at schema validation. Preserve earlier receipts. Process only unsent valid batches.",
    }


def resume():
    pending = []
    for key, ids, q in trial.tasks(trial.rows()):
        path = WORK / "responses" / (key + ".json")
        if path.exists():
            validate(read(path), key, ids, q)
        elif empty(q):
            save(path, skipped(key, ids, q))
        else:
            pending.append((key, ids, q))
    print("Previously unsent valid batches", len(pending), flush=True)
    with ProcessPoolExecutor(max_workers=trial.JOBS) as pool:
        list(
            pool.map(
                trial.process,
                [(i, pending[i :: trial.JOBS]) for i in range(trial.JOBS)],
            )
        )
    save(WORK / "sealed.json", trial.receipt())


def excluded(data):
    ids = {i for _, group, q in trial.tasks(data) if empty(q) for i in group}
    require(len(ids) == 320, "Missing batch population")
    return ids


def cascade():
    require(trial.receipt() == read(WORK / "sealed.json"), "Prediction inventory")
    data = trial.rows()
    missing = excluded(data)
    shards = [{} for _ in range(trial.JOBS)]
    for j, key in enumerate(sorted(data["en"])):
        if key not in missing:
            shards[j % trial.JOBS][key] = {
                lang: group[key] for lang, group in data.items()
            }
    with ProcessPoolExecutor(max_workers=trial.JOBS) as pool:
        list(pool.map(repeat.consumer, enumerate(shards)))
    save(WORK / "cascade-seal.json", repeat.cascade_pin())


def summarize():
    from inference_score import compare, score
    from inference_score import summarize as metrics

    require(
        repeat.cascade_pin() == read(WORK / "cascade-seal.json"), "Review inventory"
    )
    report = score()
    missing = excluded(trial.rows())
    gold = trial.rows(labels=True)["en"]
    ids = sorted(gold)
    truth = [gold[i] for i in ids]
    predictions = {"en": {}, "pt": {}}
    for path in (WORK / "responses").glob("*.json"):
        row = read(path)
        if row["error"]:
            continue
        lang = row["key"].split("-")[0]
        for idx, r in zip(row["ids"], row["predictions"], strict=True):
            predictions[lang][idx] = (max(r["scores"].values()), r["relation"])
    answers = dict.fromkeys(missing)
    requests = []
    for p in range(trial.JOBS):
        out = read(WORK / f"cascade-{p}.json")
        group = {int(i): a for i, a in out["answers"].items()}
        require(set(group) == set(ids[p :: trial.JOBS]) - missing, "Consumer shard")
        answers.update(group)
        requests.extend(out["requests"])
    accepted = [answers[i] for i in ids]
    total = sum(x is not None for x in accepted)
    for i in set(ids) - missing:
        a, b = (predictions[lang][i] for lang in ("en", "pt"))
        expected = a[1] if min(a[0], b[0]) >= 0.98 and a[1] == b[1] else None
        require(answers[i] == expected, "Adaptive route changed result")
    require(metrics(truth, accepted) == report["scores"]["agreement_98"], "Full policy")
    counts = {
        lang: sum(q["steps"] for q in requests if q["language"] == lang)
        for lang in predictions
    }
    require(
        counts
        == {
            "en": N - len(missing),
            "pt": sum(predictions["en"][i][0] >= 0.98 for i in set(ids) - missing),
        },
        "Charged cascade",
    )
    report["recovery"] = digest(RECOVERY)
    report["cascade"] = {
        "receipt": trial.seal(repeat.cascade_pin()),
        "calls": len(requests),
        "steps": counts,
        "summed_ms": round(sum(q["ms"] for q in requests), 3),
        "max_rss_kib": max(q["rss_kib"] for q in requests),
        "eligible_matches": N - len(missing),
        "unavailable": len(missing),
    }
    for lang, rows in predictions.items():
        ranking = sorted(rows, key=lambda i: (-rows[i][0], i))
        for method, keep in (
            ("frozen", {i for i, row in rows.items() if row[0] >= repeat.CUTOFF[lang]}),
            ("same_count", set(ranking[:total])),
            ("eligible_count", set([i for i in ranking if i not in missing][:total])),
        ):
            output = [rows[i][1] if i in keep else None for i in ids]
            key = f"{lang}_{method}"
            report["scores"][key] = metrics(truth, output)
            report["transitions"][key + "_vs_agreement_98"] = compare(
                truth, output, accepted
            )
    return report


if __name__ == "__main__":
    with (
        (WORK / ".lease").open("a") as lease,
        patch.multiple(
            trial,
            WORK=WORK,
            N=N,
            PLAN=PLAN,
            SOURCES=SOURCE,
            plan=repeat.design,
            validate_batch=validate,
        ),
    ):
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if sys.argv[1:] == ["plan"]:
            save(RECOVERY, amendment())
        else:
            require(read(RECOVERY) == amendment(), "Amendment drift")
            if sys.argv[1:] == ["predict"]:
                resume()
            elif sys.argv[1:] == ["cascade"]:
                cascade()
            elif sys.argv[1:] == ["score"]:
                result = summarize()
                if REPORT.exists():
                    require(read(REPORT) == result, "Score drift")
                else:
                    save(REPORT, result)
                print(result["cascade"])
            else:
                raise ValueError("Expected plan, predict, cascade or score")
