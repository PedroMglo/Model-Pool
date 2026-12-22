"""Descriptive paired shortlist changes on the sealed full HINT3 populations."""

import json
from pathlib import Path

import hint_score
import hint_trial
import hint_vectors
from check import HERE, digest, require
from paired import paired
from squad_context import read


def review():
    report = HERE / "results/hint.json"
    frozen = read(report)
    require(frozen == hint_score.score(), "Receipt")
    proposals = read(hint_trial.FILE)["results"]["team"]
    changes = {}
    for service, part in hint_vectors.inventory().items():
        voter = hint_trial.voter_for(service, part)
        labels = hint_vectors.column(service, "query", "label")
        known = set(voter.labels)
        rows = []
        for q, label in labels.items():
            if label in known:
                hits = {
                    k: int(
                        any(
                            voter.labels[i] == label
                            for i in proposals[service][q][k][:8]
                        )
                    )
                    for k in ("lex", "dense", "pair")
                }
                rows.append((label, hits))
        original = frozen["services"][service]["full"]
        require(
            len(rows) == original["eligible"]
            and all(
                sum(h[k] for _, h in rows) == n for k, n in original["hit_at_8"].items()
            ),
            "Shortlist mismatch",
        )
        changes[service] = {
            k: paired((label, h[k], h["pair"]) for label, h in rows)
            for k in ("lex", "dense")
        }
    return {
        "adapter": digest(Path(__file__)),
        "source": digest(report),
        "changes": changes,
        "scope": "Post hoc. Full supported queries only. Binary hit among eight example positions. Group by intent within service. Descriptive 95% intervals. No independent selection or automated decision.",
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(review(), sort_keys=True, allow_nan=False, indent=2))
