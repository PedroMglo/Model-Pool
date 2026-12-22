"""Descriptive post-hoc R02 overlap and error attribution. No new predictions."""

import json
from pathlib import Path

from check import HERE, digest, require
from crossner import DATA, DOMAINS, examples, inventory, measure


def attribution(rows):
    def counts(name):
        tp = fp = fn = 0
        for r in rows:
            tp += len(r[name] & r["gold"])
            fp += len(r[name] - r["gold"])
            fn += len(r["gold"] - r[name])
        return measure(tp, fp, fn)

    delta = {}
    for name in ("model", "dictionary", "joint"):
        delta[name] = counts(name)
    for name in ("dictionary", "model"):
        keys = [
            "recovered",
            "lost",
            "both_missed",
            "new_false",
            "removed_false",
            "shared_false",
        ]
        sums = dict.fromkeys(keys, 0)
        for r in rows:
            a, b, g = r[name], r["joint"], r["gold"]
            for key, spans in zip(
                keys,
                (
                    (b - a) & g,
                    (a - b) & g,
                    g - a - b,
                    b - a - g,
                    a - b - g,
                    (a & b) - g,
                ),
                strict=True,
            ):
                sums[key] += len(spans)
        delta["joint_vs_" + name] = sums
    return {"sentences": len(rows), **delta}


def run():
    report = HERE / "results/r02-crossner.json"
    old = json.loads(report.read_text())
    require(
        inventory() == json.loads((HERE / "crossner-files.json").read_text()),
        "Inventory",
    )
    (sealed,) = [
        p for p in DATA.glob("trial-*/predictions.json") if digest(p) == old["sealed"]
    ]
    require(
        json.loads((sealed.parent / "freeze.json").read_text()) == old["receipt"],
        "Receipt",
    )
    files = json.loads(sealed.read_text())
    all_rows = []
    domains = {}
    for domain in DOMAINS:
        train = {t for t, _ in examples(domain, "train")}
        test = list(examples(domain, "test", labels=True))
        items = []
        for name in sorted(k for k in files if k.startswith(domain + "-")):
            path = sealed.parent / name
            require(digest(path) == files[name], "Chunk drift")
            chunk = json.loads(path.read_text())
            require(chunk["start"] == len(items), "Sequence")
            for i in range(len(chunk["model"])):
                text, spans = test[len(items)]
                row = {
                    v: set(map(tuple, chunk[v][i]))
                    for v in ("dictionary", "model", "joint")
                }
                items.append(dict(row, gold=set(spans), seen=text in train))
        require(len(items) == len(test), "Count")
        all_rows.extend(items)
        domains[domain] = attribution(items)
    result = attribution(all_rows)
    for name, m in old["metrics"].items():
        require(result[name] == m["micro"], "Reproduction")
    return {
        "source": digest(report),
        "adapter": digest(Path(__file__)),
        "all": result,
        "domains": domains,
        "unseen_sentences": attribution([r for r in all_rows if not r["seen"]]),
        "seen_sentences": attribution([r for r in all_rows if r["seen"]]),
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
