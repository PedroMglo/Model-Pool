"""Evaluate the sealed PT/EN alignment links. Never emit source or target texts."""

import json
import math
from collections import Counter

from bitext import ARMS, SOURCES, TRACKS, WORK, groups, pin
from check import digest, require


def summary(rows, with_model):
    true, wrong, absent = set(), set(), set()
    n = targets = failed = 0
    seconds = []
    checks = []
    for src, dst, row in rows:
        n += len(src)
        targets += len(dst)
        failed += len(src) if row.get("error") else 0
        seconds.append(row["seconds"])
        if "parity" in row:
            checks.extend(row["parity"])
        for i, j in row["links"]:
            if src[i] == dst[j]:
                true.add(src[i])
            else:
                wrong.add(src[i])
                if src[i] not in dst:
                    absent.add(src[i])
    accepted = len(true) + len(wrong)
    require(not true & wrong and accepted + failed <= n, "Link population")
    report = {
        "eligible": n,
        "targets": targets,
        "accepted": accepted,
        "correct": len(true),
        "false_links": len(wrong),
        "false_on_missing": len(absent),
        "failed_rows": failed,
        "failure_codes": dict(
            Counter(row["error"] for _, _, row in rows if "error" in row)
        ),
        "precision": len(true) / accepted if accepted else None,
        "coverage": accepted / n,
        "recall": len(true) / targets,
        "f1": 2 * len(true) / (accepted + targets),
        "seconds": sum(seconds),
        "ms_per_correct": 1000 * sum(seconds) / len(true) if true else None,
        "p50": sorted(seconds)[math.ceil(0.5 * len(rows)) - 1],
        "p95": sorted(seconds)[math.ceil(0.95 * len(rows)) - 1],
        "max_case_seconds": max(row["elapsed"] for _, _, row in rows),
    }
    if with_model:
        require(len(checks) == 3, "Audit coverage")
        report.update(
            parity=checks,
            traced_blocks=sum("error" not in row for _, _, row in rows),
            peak_kib=max(row.get("peak", 0) for _, _, row in rows),
            loads=sum(row.get("loads", 0) for _, _, row in rows),
            steps=sum(row.get("steps", 0) for _, _, row in rows),
        )
    return report, true, wrong


def score():
    seal = WORK / "seal.json"
    hashes = json.loads(seal.read_text())
    receipt = json.loads((WORK / "receipt.json").read_text())
    require(
        receipt == pin() and all(digest(WORK / f) == h for f, h in hashes.items()),
        "Seal",
    )
    trials = {}
    expected = set()
    for name in SOURCES:
        for track in TRACKS:
            methods = {}
            hits, errors = {}, {}
            for arm in [*ARMS, "lexical"]:
                rows = []
                for k, src, dst in groups(name, track):
                    filename = f"{arm}-{k}.json"
                    expected.add(filename)
                    rows.append((src, dst, json.loads((WORK / filename).read_text())))
                methods[arm], hits[arm], errors[arm] = summary(rows, arm != "lexical")
            delta = {}
            for arm in ("dual_cosine", "consensus"):
                delta[arm] = {}
                for baseline in ("e5-small", "paraphrase-minilm", "lexical"):
                    delta[arm][baseline] = {
                        "gained": len(hits[arm] - hits[baseline]),
                        "lost": len(hits[baseline] - hits[arm]),
                        "common_errors": len(errors[arm] & errors[baseline]),
                        "new_errors": len(errors[arm] - errors[baseline]),
                        "avoided_errors": len(errors[baseline] - errors[arm]),
                        "seconds_delta": methods[arm]["seconds"]
                        - methods[baseline]["seconds"],
                    }
            trials[name + "/" + track] = {"methods": methods, "versus": delta}
    require(expected == set(hashes), "Scope")
    return {"receipt": receipt, "sealed": digest(seal), "trials": trials}


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
