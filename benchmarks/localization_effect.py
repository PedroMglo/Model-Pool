"""Descriptive uncertainty and error costs for sealed UI alignment results."""

import json
from pathlib import Path

from check import HERE, LOCK, digest, require
from paired import interval, paired

SOURCE = HERE / "results/localization.json"
BASELINE = "e5-small"


def summarize(groups, arm):
    """Reward a correct link by one, abstention by zero. Penalize false links."""
    rows = []
    for name, result in groups.items():
        control, candidate = (result["methods"][k] for k in (BASELINE, arm))
        n = control["eligible"]
        require(n > 0 and candidate["eligible"] == n, "Different population")
        for item in (control, candidate):
            require(
                item["correct"] + item["false_links"] == item["accepted"] <= n
                and item["failed_rows"] == 0,
                "Incomplete method",
            )
        rows.append((name, control, candidate))
    changes = [
        (
            name,
            b["correct"] - a["correct"],
            b["false_links"] - a["false_links"],
            a["eligible"],
        )
        for name, a, b in rows
    ]
    n = sum(q for _, _, _, q in changes)
    hit = sum(h for _, h, _, _ in changes)
    error = sum(e for _, _, e, _ in changes)
    seconds = sum(b["seconds"] - a["seconds"] for _, a, b in rows)
    return {
        "cases": n,
        "net_correct": hit,
        "net_errors": error,
        "net_seconds": seconds,
        "extra_seconds_per_net_correct": seconds / hit if hit > 0 else None,
        "equal_total_utility_penalty": hit / error
        if error and hit * error >= 0
        else None,
        "delta_per_case": {
            str(p): {
                "estimate": (hit - p * error) / n,
                "interval": interval([(u, h - p * e, q) for u, h, e, q in changes]),
            }
            for p in (0, 1, 5, 10, 50)
        },
        "macro": {
            field: paired([(u, a[field], b[field]) for u, a, b in rows])
            for field in ("f1", "precision", "coverage")
        },
    }


def report():
    data = json.loads(SOURCE.read_text())
    require(
        data["receipt"]["protocol"] == LOCK
        and data["results"].keys() == data["receipt"]["sources"].keys(),
        "Plan",
    )
    return {
        "lock": LOCK,
        "adapter": digest(Path(__file__)),
        "source": digest(SOURCE),
        "paired": digest(HERE / "paired.py"),
        "baseline": BASELINE,
        "comparisons": {
            k: summarize(data["results"], k)
            for k in ("lexical", "paraphrase-minilm", "dual_cosine", "consensus")
        },
        "scope": "Post hoc. A correct link is worth one, a refusal zero, a wrong link minus the penalty. Wall time excludes ancillary audits. Macro weights each application equally. Utility pools links. Paired 95% intervals resample three entire applications, 2000 draws, seed 20261218. Shared translators possible. No promotion or tuning.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
