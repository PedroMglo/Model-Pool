"""Audit paired property changes on frozen D01 outputs without new model calls."""

import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from check import HERE, digest, require
from olm_inventory import DATA, INDEX, RAW
from olm_score import interval, properties, read, verified


def compare(pair):
    old, new = pair
    a, b = properties(old), properties(new)
    totals = Counter()
    for (kind, before), (other, after) in zip(a, b, strict=True):
        require(kind == other, "Property mismatch")
        if before and after:
            totals["both_correct"] += 1
        elif not before and not after:
            totals["both_missed"] += 1
        else:
            totals["gained" if after else "lost"] += 1
    return totals


def run(candidate):
    control = "read_page"
    reports = []
    pages = []
    sources = {}
    for arm in (control, candidate):
        path = HERE / "results" / ("d01-" + arm.replace("_", "-") + ".json")
        report = read(path)
        job, content = verified(arm)
        require(
            report["receipt"] == job["receipt"]
            and report["sealed"] == job["sealed"]
            and report["scorer"] == digest(HERE / "olm_score.py"),
            "Report",
        )
        reports.append(report)
        pages.append(content)
        sources[arm] = digest(path)
    require(
        reports[0]["receipt"]["engine"] == reports[1]["receipt"]["engine"], "Engine"
    )
    groups = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for key in read(INDEX)["groups"]:
            by_name = defaultdict(list)
            for line in (RAW / f"{key}.jsonl").read_text().splitlines():
                if line.strip():
                    item = json.loads(line)
                    by_name[item["pdf"]].append(item)
            tasks = []
            for name, rows in sorted(by_name.items()):
                sha = digest(RAW / "pdfs" / name)
                tasks.append([(name, rows, p[sha]) for p in pages])
            counts = list(pool.map(compare, tasks))
            total = sum(counts, Counter())
            stats = [
                r["groups"][key][a]
                for r, a in zip(reports, (control, candidate), strict=True)
            ]
            require(
                total.total() == stats[0]["checks"] == stats[1]["checks"]
                and total["both_correct"] + total["lost"] == stats[0]["correct"]
                and total["both_correct"] + total["gained"] == stats[1]["correct"],
                "Reproduction",
            )
            deltas = [(c["gained"] - c["lost"], c.total()) for c in counts]
            groups[key] = {
                "checks": total.total(),
                **{
                    name: total[name]
                    for name in ("gained", "lost", "both_correct", "both_missed")
                },
                "rate_delta": (total["gained"] - total["lost"]) / total.total(),
                "interval": interval(deltas),
            }
    return {
        "control": control,
        "candidate": candidate,
        "sources": sources,
        "adapter": digest(Path(__file__)),
        "groups": groups,
    }


if __name__ == "__main__":
    arm = sys.argv[1]
    require(arm in ("ocr", "analyze_document"), "Variant")
    data = run(arm)
    with (DATA / f"{arm}-delta.json").open("x") as stream:
        stream.write(json.dumps(data, indent=2) + "\n")
