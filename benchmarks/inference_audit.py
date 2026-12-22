"""Recount decisions from the private MCP receipts, with English premise clusters."""

import asyncio
import hashlib
import json
import math
import re
import subprocess
import unicodedata
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path

from check import HERE, digest, require, verify
from delivery import read
from disconnected_trial import network
from textscan_check import NETWORK

from examples.paired_claims import triage

BASE = HERE.parent / "artifacts/benchmarks/v1"
OUTPUT = HERE / "results/inference-audit.json"


def clean(text):
    return " ".join(
        re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold())
    )


def checksum(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def inventory(name, spec, count):
    work = BASE / name
    source = read(HERE / spec)
    actual = {}
    for lang in ("pt", "en"):
        f = work / lang / source[lang]["file"]
        require(digest(f) == source[lang]["sha256"], "Source identity")
        if lang == "pt":
            data = list(map(json.loads, f.read_bytes().splitlines()))
        else:
            code = """import json,sys,pyarrow.parquet as pq
p=pq.ParquetFile(sys.argv[1])
for b in p.iter_batches(batch_size=512,use_threads=False):
 for item in b.to_pylist():
  print(json.dumps(item))"""
            data = list(
                map(
                    json.loads,
                    subprocess.check_output(
                        [BASE / "Q05/reader/bin/python", "-B", "-c", code, f],
                        timeout=45,
                    ).splitlines(),
                )
            )
        actual[lang] = {r["idx"]: r for r in data}
        require(len(data) == len(actual[lang]) == count, "Population")
    require(actual["pt"].keys() == actual["en"].keys(), "Paired IDs")
    return actual


def cluster_stats(items):
    groups = defaultdict(list)
    for key, hit in items:
        groups[key].append(hit)
    n = len(items)
    k = len(groups)
    success = sum(v for _, v in items)
    precision = success / n
    error = (
        math.sqrt(
            k
            / (k - 1)
            * sum((sum(g) - precision * len(g)) ** 2 for g in groups.values())
        )
        / n
    )
    return {
        "accepted": n,
        "correct": success,
        "groups": k,
        "precision": precision,
        "approximate_95": [
            max(0, precision - 1.96 * error),
            min(1, precision + 1.96 * error),
        ],
    }


def inspect(name, spec, count, previous):
    data = inventory(name, spec, count)
    report = read(HERE / "results" / (name + ".json"))
    plan = HERE / (name + "-plan.json")
    pin = read(plan)
    work = BASE / name
    require(digest(plan) == report["plan"] and pin["cases"] == count, "Design")
    receipt = read(work / "sealed.json")
    require(
        receipt["plan"] == digest(plan) and checksum(receipt) == report["seal"], "Seal"
    )
    require(report["wheel"] == pin["installed"], "Wheel")
    missing = set()
    if "recovery" in report:
        amendment = HERE / "inference-recovery-plan.json"
        require(
            digest(amendment) == report["recovery"]
            and read(amendment)["plan"] == digest(plan),
            "Amendment",
        )
        previous_files = read(work / "first-pass.json")
        require(
            len(previous_files) == 187
            and all(
                digest(work / "responses" / f) == v for f, v in previous_files.items()
            ),
            "First pass",
        )
    scores = {"pt": {}, "en": {}}
    for key, sha in receipt["receipts"].items():
        f = work / "responses" / (key + ".json")
        require(digest(f) == sha, "Batch identity")
        row = read(f)
        lang, number = key.split("-")
        group = list(data[lang])[int(number) * 64 : int(number) * 64 + 64]
        require(row["ids"] == group, "Batch IDs")
        pairs = [
            {"claim": data[lang][i]["hypothesis"], "evidence": data[lang][i]["premise"]}
            for i in group
        ]
        q = {
            "capabilities": ["verify_claim"],
            "inputs": {"claim_pairs": pairs},
            "policy": pin["policy"],
            "language": lang,
        }
        require(checksum(q) == row["request"], "Request orientation")
        invalid = [i for i, p in enumerate(pairs) if not p["evidence"].strip()]
        if invalid:
            require(
                lang == "pt"
                and row["error"] == "empty_premise"
                and row["empty_indices"] == invalid
                and len(invalid) == 1
                and not row["predictions"]
                and row["steps"] == row["loads"] == 0,
                "Malformed premise",
            )
            missing.update(group)
            continue
        require(row["steps"] == len(group) and row["loads"] == 1, "Batch cost")
        for j, (idx, pred) in enumerate(zip(group, row["predictions"], strict=True)):
            require(pred["index"] == j and idx not in scores[lang], "Batch order")
            probabilities = pred["scores"]
            require(
                set(probabilities) == set(pin["labels"])
                and abs(sum(probabilities.values()) - 1) < 1e-5,
                "Scores",
            )
            label = max(probabilities, key=probabilities.get)
            require(label == pred["relation"], "Winner")
            scores[lang][idx] = (probabilities[label], label)
    keys = sorted(data["en"])
    require(
        len(missing) == (320 if "recovery" in report else 0)
        and report["evidence_backed"] == 2 * count - len(missing)
        and set(scores["en"]) == set(keys)
        and set(scores["pt"]) == set(keys) - missing,
        "Population cost",
    )
    gold = {i: pin["labels"][data["en"][i]["label"]] for i in keys}
    stems = {i: clean(data["en"][i]["premise"]) for i in keys}
    require(
        all(data["en"][i]["label"] == data["pt"][i]["label"] for i in keys),
        "Translation",
    )
    actions = defaultdict(dict)
    for i in keys:
        for lang, predictions in scores.items():
            if i not in predictions:
                continue
            conf, label = predictions[i]
            actions[lang][i] = label
            if conf >= 0.98:
                actions[lang + "_98"][i] = label
        if actions["en"][i] == actions["pt"].get(i):
            actions["agreement"][i] = actions["en"][i]
            if i in actions["en_98"] and i in actions["pt_98"]:
                actions["agreement_98"][i] = actions["en"][i]
    size = len(actions["agreement_98"])
    for lang, predictions in scores.items():
        ranking = sorted(predictions, key=lambda i: (-predictions[i][0], i))
        actions[lang + "_same_count"] = {i: predictions[i][1] for i in ranking[:size]}
        if missing:
            common = [i for i in ranking if i not in missing]
            actions[lang + "_eligible_count"] = {
                i: predictions[i][1] for i in common[:size]
            }
            actions[lang + "_frozen"] = {
                i: v
                for i, (p, v) in predictions.items()
                if p >= pin["single_cutoffs"][lang]
            }
    summary = {}
    for method, choices in actions.items():
        stats = cluster_stats(
            [(stems[i], gold[i] == a) for i, a in sorted(choices.items())]
        )
        if method in report["scores"]:
            for field in ("accepted", "correct", "precision"):
                require(
                    stats[field] == report["scores"][method][field], "Score mismatch"
                )
        summary[method] = stats
    agreed = actions["agreement_98"]
    labels = Counter(agreed.values())
    correct = Counter(v for i, v in agreed.items() if gold[i] == v)
    absent = [
        (stems[i], a == gold[i]) for i, a in agreed.items() if stems[i] not in previous
    ]
    if "cascade" in report:
        manifests = read(work / "cascade-seal.json")
        require(checksum(manifests) == report["cascade"]["receipt"], "Cascade seal")
        for part, sha in manifests.items():
            f = work / (part + ".json")
            require(digest(f) == sha, "Cascade data")
            shard = [
                i
                for i in keys[int(part.split("-")[1]) :: pin["workers"]]
                if i not in missing
            ]
            response = read(f)
            require(
                response["answers"] == {str(i): agreed.get(i) for i in shard},
                "Consumer decisions",
            )
            calls = iter(response["requests"])
            for lang, selection in (
                ("en", shard),
                ("pt", [i for i in shard if i in actions["en_98"]]),
            ):
                for offset in range(0, len(selection), 64):
                    chunk = selection[offset : offset + 64]
                    pairs = [
                        {
                            "claim": data[lang][i]["hypothesis"],
                            "evidence": data[lang][i]["premise"],
                        }
                        for i in chunk
                    ]
                    policy = pin["policy"] | {"max_steps": len(chunk)}
                    q = {
                        "language": lang,
                        "inputs": {"claim_pairs": pairs},
                        "policy": policy,
                        "capabilities": ["verify_claim"],
                    }
                    call = next(calls)
                    require(
                        call["request"] == checksum(q) and call["steps"] == len(chunk),
                        "Consumer inputs",
                    )
            require(next(calls, None) is None, "Extra calls")
    return {
        "score_digest": digest(HERE / "results" / (name + ".json")),
        "results": summary,
        "english_groups": len(set(stems.values())),
        "overlap_rows": sum(x in previous for x in stems.values()),
        "agreement_98_unseen": cluster_stats(absent),
        "predicted": labels,
        "correct_by_prediction": correct,
    }, set(stems.values())


async def controls():
    fixtures = {
        str(i): {lang: {"claim": str(i), "evidence": "X"} for lang in ("pt", "en")}
        for i in range(66)
    }
    calls = []

    async def simulate(req):
        ids = [int(p["claim"]) for p in req["inputs"]["claim_pairs"]]
        lang = req["language"]
        calls.append((lang, ids))
        rows = []
        for j, i in enumerate(ids):
            score = 0.98 if i % 2 == 0 else 0.97
            a, b = (score, 1 - score) if lang == "en" or i != 2 else (1 - score, score)
            rows.append(
                {
                    "index": j,
                    "relation": "neutral" if a > b else "entailment",
                    "scores": {"neutral": a, "entailment": b, "contradiction": 0.0},
                }
            )
        result = {"relations": rows}
        return {
            "status": "ok",
            "result": result,
            "result_evidence": {"verify": ["e0"]},
            "evidence": [
                {
                    "id": "e0",
                    "value": deepcopy(result),
                    "capability": "verify_claim",
                    "location": {"pair_indices": list(range(len(ids)))},
                }
            ],
        }

    expected = {str(i): "neutral" if i % 2 == 0 and i != 2 else None for i in range(66)}
    require(
        await triage(simulate, fixtures) == expected
        and calls
        == [("en", list(range(64))), ("en", [64, 65]), ("pt", list(range(0, 66, 2)))],
        "Synthetic routing",
    )
    rejected = []
    for field in (
        "status",
        "binding",
        "value",
        "count",
        "index",
        "nonfinite",
        "winner",
        "sum",
    ):

        async def broken(req, kind=field):
            out = await simulate(req)
            if req["language"] == "pt":
                row = out["result"]["relations"][0]
                if kind == "status":
                    out["status"] = "partial"
                elif kind == "binding":
                    out["result_evidence"] = {}
                elif kind == "value":
                    out["evidence"][0]["value"] = {}
                elif kind == "count":
                    out["result"]["relations"].pop()
                elif kind == "index":
                    row["index"] = False
                elif kind == "nonfinite":
                    row["scores"]["neutral"] = math.nan
                elif kind == "winner":
                    row["relation"] = "contradiction"
                else:
                    row["scores"]["neutral"] = 0.8
                if kind != "value":
                    out["evidence"][0]["value"] = deepcopy(out["result"])
            return out

        try:
            await triage(broken, fixtures)
        except ValueError:
            rejected.append(field)
    require(len(rejected) == 8, "Missing refusal")
    return rejected


if __name__ == "__main__":
    verify()
    require(network() == NETWORK, "Isolation")
    report = {
        "adapter": digest(Path(__file__)),
        "negative_controls": asyncio.run(controls()),
        "scope": "Approximate normal interval with cluster-robust variance by normalized English premise. Descriptive only, same model and translated sources. Same-count comparison on the first split is retrospective.",
    }
    report["transfer"], first = inspect(
        "inference-transfer", "inference-sources.json", 9832, set()
    )
    report["matched"], _ = inspect(
        "inference-matched", "inference-matched-sources.json", 9815, first
    )
    if OUTPUT.exists():
        require(report == read(OUTPUT), "Audit drift")
    else:
        with OUTPUT.open("x") as stream:
            print(json.dumps(report, indent=2, sort_keys=True), file=stream)
    print("Verified", digest(OUTPUT))
