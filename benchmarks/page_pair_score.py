"""Run pinned D01 properties on sealed private texts, using D01's own reader."""

import json
from collections import Counter
from pathlib import Path

from check import HERE, digest, require
from olm_inventory import DATA, INDEX, RAW, inventory
from olm_score import properties, read

ROOT = HERE.parent / "artifacts/benchmarks/v1/docask"
PLAN = HERE / "page-pair-plan.json"
REPORT = HERE / "results/page-pair.json"


def score():
    from bs4 import BeautifulSoup
    from olmocr.bench import tests

    require(
        Path(tests.__file__).resolve() == DATA / "evaluator/olmocr/bench/tests.py"
        and BeautifulSoup("<math><mi>x</mi></math>", "xml").mi.string == "x",
        "Reader",
    )
    plan, lock = read(PLAN), read(ROOT / "page-commit.json")
    require(
        plan["score"] == digest(Path(__file__))
        and plan["official"] == digest(HERE / "olm_score.py")
        and digest(PLAN) == lock["plan"]
        and len(lock["files"]) == 28
        and all(digest(ROOT / (k + ".json")) == v for k, v in lock["files"].items()),
        "Seals",
    )
    prepared = read(ROOT / "prepared.json")
    require(
        lock == prepared["lock"]
        and inventory() == read(INDEX)
        and digest(INDEX) == plan["dataset"],
        "Inventory",
    )
    groups = {}
    for category, sha in plan["sample"].items():
        tests_by_name = {}
        for line in (RAW / (category + ".jsonl")).read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                tests_by_name.setdefault(row["pdf"], []).append(row)
        (name,) = [k for k in tests_by_name if digest(RAW / "pdfs" / k) == sha]
        by_arm = {}
        for cap in plan["prompts"]:
            by_arm[cap] = {}
            for lang in ("pt", "en"):
                key = f"{category}-{lang}-{cap}"
                meta = prepared["rows"][key]
                r = read(ROOT / (key + ".json"))["out"].get("result") or {}
                text = (
                    r.get("markdown", "")
                    if cap == "analyze_document"
                    else (r.get("pages") or [{}])[0].get("text", "")
                )
                require(bool(text.strip()) == meta["present"], "Missing text")
                checks = properties((name, tests_by_name[name], {"text": text}))
                by_arm[cap][lang] = {
                    **meta,
                    "checks": dict(Counter(k for k, _ in checks)),
                    "hits": dict(Counter(k for k, v in checks if v)),
                }
        groups[category] = by_arm
    with REPORT.open("x") as stream:
        json.dump(
            {"lock": lock, "groups": groups, "promotion": False},
            stream,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )
        stream.write("\n")
    print(digest(REPORT))


if __name__ == "__main__":
    score()
