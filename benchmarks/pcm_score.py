"""Replay private outputs against the registered RIFF counts and publish aggregates."""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from check import HERE, digest, require
from faquad_score import times
from pcm_reference import grade
from pcm_trial import PLAN, POLICY, PROMPTS, SIZES, WORK, inventory, network, plan, read

from model_pool_mcp.qualification import seal

REPORT = HERE / "results/pcm-queue.json"
ORIGINS = {"minds14": ["pt-PT", "en-US"], "coraa": ["coraa"]}


def measure(samples):
    status = Counter(x["status"] for x in samples)
    accepted = len(samples) - status["refusal"]
    correct = status["correct"]
    return {
        "cases": len(samples),
        "status": dict(status),
        "accepted": accepted,
        "precision": correct / accepted if accepted else None,
        "coverage": accepted / len(samples),
        "timings": times(samples),
        "per_correct_ms": 1000 * sum(x["seconds"] for x in samples) / correct
        if correct
        else None,
    }


def partition(path, rows):
    data = [json.loads(line) for line in path.read_bytes().splitlines()]
    require(len(data) == len(rows), "Missing rows")
    samples = defaultdict(list)
    for i, (row, (identity, expected)) in enumerate(zip(data, rows, strict=True)):
        require(
            row["index"] == i
            and row["hash"] == identity
            and set(row["data"]) == set(PROMPTS),
            "Binding",
        )
        for lang, response in row["data"].items():
            status = grade(response, expected, lang)
            t = response["seconds"]
            peak = response["peak"]
            require(
                0 < t <= POLICY["max_seconds"]
                and type(peak) is int
                and 0 <= peak <= POLICY["max_mib"] * 1024
                and (
                    status == "refusal"
                    or (response["preview"] == "preview" and peak > 0)
                ),
                "Missing preview or cost",
            )
            samples[lang].append(
                {"seconds": t, "loads": 0, "peak": peak, "status": status}
            )
    return samples


def score(folder):
    network()
    expected = inventory()
    pin = read(PLAN)
    receipt = read(folder / "seal.json")
    require(pin == plan(expected) and receipt["plan"] == digest(PLAN), "Plan changed")
    logs = {k: folder / (k + ".jsonl") for k in SIZES}
    require(
        {k: digest(f) for k, f in logs.items()} == receipt["records"], "Log changed"
    )
    events = Counter((folder / "events").read_text().splitlines())
    n = sum(SIZES.values())
    require(
        receipt["events"]
        == events
        == {"started": 6 + 2 * n, "server": 6, "worker": 2 * n}
        and 0 < receipt["seconds"] <= pin["seconds"],
        "Worker or network audit",
    )
    samples = {k: partition(f, expected[k]) for k, f in logs.items()}
    skip = pin["exclude_prefix"]
    quality = {}
    for origin, locales in ORIGINS.items():
        quality[origin] = {
            lang: measure(
                [s for locale in locales for s in samples[locale][lang][skip:]]
            )
            for lang in PROMPTS
        }
    return {
        "plan": digest(PLAN),
        "protocol": pin["protocol"],
        "wheel": pin["wheel"],
        "engine": pin["engine"],
        "scorer": digest(Path(__file__)),
        "receipt": seal(receipt),
        "wall_seconds": receipt["seconds"],
        "events": receipt["events"],
        "controls": {
            "revoked": n,
            "other_consumer": n,
            "excluded": 2 * len(SIZES),
            "cli": 4 * len(SIZES),
        },
        "operations": {
            k: {lang: measure(items) for lang, items in cells.items()}
            for k, cells in samples.items()
        },
        "evaluation": quality,
        "excluded_from_evaluation": skip * len(SIZES),
        "scope": pin["scope"],
        "promotion": False,
    }


if __name__ == "__main__":
    (name,) = sys.argv[1:]
    require(name.isalnum(), "Folder")
    print(json.dumps(score(WORK / name), sort_keys=True, indent=2))
