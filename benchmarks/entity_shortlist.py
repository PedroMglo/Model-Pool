"""Retrospective queue audit. No model calls, new labels or deployment change."""

import json
from pathlib import Path
from unittest.mock import patch

import entity_queue as original
from check import HERE, digest, require

from examples.entity_shortlist import shortlist

RATES = (5, 10, 20)


def compare(rows, truth, reference):
    require(len(rows) == len(truth) == reference["sentences"], "Population")
    result = {}
    for rate in RATES:
        limit = len(rows) * rate // 100
        prior = original.entity_queue.suggestions(rows, limit=limit)
        textual = shortlist(rows, limit=limit, require_support=False)
        strict = shortlist(rows, limit=limit)
        require(
            strict == textual[: len(strict)]
            and all(p["supported"] for p in strict)
            and len(textual) <= limit,
            "Review capacity",
        )
        result[str(rate)] = {}
        for name, queue in (
            ("priority", prior),
            ("textual", textual),
            ("strict", strict),
        ):
            result[str(rate)][name] = {
                **original.outcome(rows, truth, queue),
                "unused": limit - len(queue),
            }
    return result


def audit():
    require(
        original.plan() == json.loads(original.PLAN.read_text()),
        "Original policy drift",
    )
    files = {}
    results = {}
    for lang, load in (("pt", original.portuguese), ("en", original.english)):
        base = HERE / f"results/entity-queue-{lang}.json"
        previous = json.loads(base.read_text())
        files[lang] = digest(base)
        with patch.object(original, "compare", compare):
            sections = dict(load())
        require(previous["sections"].keys() == sections.keys(), "Sections")
        for section, rates in sections.items():
            for rate, policies in rates.items():
                old = previous["sections"][section]["budgets"][rate]["supported"]
                require(
                    all(policies["priority"][k] == v for k, v in old.items()),
                    "Original queue drift",
                )
        totals = {}
        for rate in next(iter(sections.values())):
            totals[rate] = {}
            for name in ("priority", "textual", "strict"):
                rows = [s[rate][name] for s in sections.values()]
                totals[rate][name] = {
                    k: sum(r[k] for r in rows) for k in rows[0] if k != "order"
                }
        results[lang] = {"sections": sections, "totals": totals}
    return {
        "parent": digest(original.PLAN),
        "sources": files,
        "adapter": digest(Path(__file__)),
        "consumer": digest(HERE.parent / "examples/entity_shortlist.py"),
        "queue": digest(HERE / "entity_queue.py"),
        "results": results,
        "promotion": False,
        "scope": "Post-hoc replay after observing both corpora. Textual requires a letter or digit. Strict additionally requires training support. Reuses all original model and lexicon outputs. Review time and acceptance unknown.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2, allow_nan=False))
