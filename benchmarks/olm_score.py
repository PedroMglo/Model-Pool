"""Evaluate sealed D01 evidence with AllenAI's pinned property tests, offline."""

import argparse
import importlib.metadata
import json
import math
import random
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from check import HERE, LOCK, digest, require
from olm_inventory import DATA, INDEX, RAW, inventory


def read(path):
    return json.loads(path.read_text())


def verified(arm):
    require(inventory() == read(INDEX), "Data drift")
    job = read(DATA / f"{arm}.json")
    pin = job["receipt"]
    folder = DATA / job["folder"]
    require(
        folder.resolve().parent == DATA and folder.name.startswith(arm + "-"),
        "Trial path",
    )
    require(
        pin["lock"] == LOCK
        and pin["arm"] == arm
        and pin == read(folder / "freeze.json"),
        "Receipt",
    )
    require(
        pin["adapter"]
        == (
            digest(DATA / "initial.py")
            if arm == "read_page"
            else digest(HERE / "olm_review.py")
        )
        and pin["inventory"] == digest(INDEX),
        "Adapter",
    )
    manifest = folder / "predictions.json"
    require(job["sealed"] == digest(manifest), "Seal")
    files = read(manifest)
    require(
        set(files)
        == {key for g in read(INDEX)["groups"].values() for key in g["pdf_sha256"]},
        "Coverage",
    )
    pages = {}
    for key, sha in files.items():
        path = folder / f"{key}.json"
        require(sha == digest(path), "Output changed")
        pages[key] = read(path)
    return job, pages


def interval(pairs):
    """Descriptive percentile interval over PDFs, preserving all checks on each."""
    rng = random.Random(20261218)
    samples = []
    for _ in range(2000):
        hits, total = zip(*rng.choices(pairs, k=len(pairs)), strict=True)
        samples.append(sum(hits) / sum(total))
    samples.sort()
    return [samples[49], samples[1949]]


def properties(args):
    from olmocr.bench.tests import BaselineTest, load_single_test

    name, rows, page = args
    tests = [load_single_test(x) for x in rows]
    if not any(t.type == "baseline" for t in tests):
        tests.append(
            BaselineTest(id=f"{name}_baseline", pdf=name, page=1, type="baseline")
        )
    text = page["text"]
    return [(t.type, bool(text.strip() and t.run(text)[0])) for t in tests]


def summarize(results, pages, native):
    counts = Counter()
    correct = Counter()
    pairs = []
    empty = 0
    for page, checks in zip(pages, results, strict=True):
        present = bool(
            page["text"].strip() and (not native or page["method"] == "pdfium_text")
        )
        empty += not present
        for kind, ok in checks:
            counts[kind] += 1
            correct[kind] += int(ok and present)
        pairs.append((sum(ok and present for _, ok in checks), len(checks)))
    n = counts.total()
    hits = correct.total()
    return {
        "pdfs": len(pages),
        "empty": empty,
        "checks": n,
        "correct": hits,
        "rate": hits / n,
        "pdf_interval": interval(pairs),
        "properties": {
            k: {"checks": v, "correct": correct[k]} for k, v in sorted(counts.items())
        },
    }


def summarize_calls(pages):
    rows = list(pages.values())
    durations = sorted(row["analyze"] for row in rows)
    parity = defaultdict(Counter)
    for row in rows:
        for name, other in row["parity"].items():
            parity[name].update(
                {
                    "checks": 1,
                    "equal": int(other["match"]),
                    "traced": int(other["traced"]),
                }
            )
    return {
        "statuses": Counter(r["status"] for r in rows),
        "errors": Counter(r["error"] for r in rows if r["error"]),
        "preview": Counter(r["preview"] for r in rows),
        "methods": Counter(r["method"] for r in rows if r["text"]),
        "known_loads": sum(r["models"] for r in rows if r["models"] is not None),
        "unknown_loads": sum(r["models"] is None for r in rows),
        "traced": sum(r["traced"] for r in rows),
        "truncated": sum(r["truncated"] for r in rows),
        "peak_kib": max(r["peak_kib"] or 0 for r in rows),
        "seconds": {
            "p50": durations[math.ceil(0.5 * len(rows)) - 1],
            "p95": durations[math.ceil(0.95 * len(rows)) - 1],
            "sum": sum(durations),
            "max_case": max(r["seconds"] for r in rows),
        },
        "parity": dict(parity),
    }


def run(arm):
    job, pages = verified(arm)
    scorer = digest(Path(__file__))
    from bs4 import BeautifulSoup
    from olmocr.bench import tests

    require(
        BeautifulSoup("<math><mi>x</mi></math>", "xml").mi.string == "x",
        "MathML reader",
    )

    require(
        Path(tests.__file__).resolve() == DATA / "evaluator/olmocr/bench/tests.py",
        "Wrong evaluator",
    )
    start = time.monotonic()
    report = {
        "receipt": job["receipt"],
        "sealed": job["sealed"],
        "wall": job["seconds"],
        "scorer": scorer,
        "versions": {d.name: d.version for d in importlib.metadata.distributions()},
        "calls": summarize_calls(pages),
        "groups": {},
    }
    with ThreadPoolExecutor(max_workers=6) as pool:
        for key, spec in read(INDEX)["groups"].items():
            tests_by_pdf = defaultdict(list)
            for line in (RAW / f"{key}.jsonl").read_text().splitlines():
                if line.strip():
                    item = json.loads(line)
                    tests_by_pdf[item["pdf"]].append(item)
            tasks = [
                (name, checks, pages[digest(RAW / "pdfs" / name)])
                for name, checks in sorted(tests_by_pdf.items())
            ]
            results = list(pool.map(properties, tasks))
            subset = [t[2] for t in tasks]
            group = {arm: summarize(results, subset, False)}
            if arm == "read_page":
                group["native"] = summarize(results, subset, True)
            require(
                group[arm]["checks"]
                == sum(spec["properties"].values()) + spec["extra_baselines"],
                "Count",
            )
            report["groups"][key] = group
            print(key, "complete", file=sys.stderr, flush=True)
    require(
        scorer == digest(Path(__file__)) and verified(arm)[0] == job, "Trial changed"
    )
    report["scoring_seconds"] = time.monotonic() - start
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["read_page", "ocr", "analyze_document"])
    arm = parser.parse_args().arm
    payload = json.dumps(run(arm), indent=2, allow_nan=False)
    with (DATA / f"{arm}-results.json").open("x") as stream:
        stream.write(payload + "\n")
