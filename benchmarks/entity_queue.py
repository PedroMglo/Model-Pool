"""Replay review budgets on sealed suggestions with no model or reference-based selection."""

import json
import sys
from pathlib import Path

import crossner
import entity_validation as en
import entity_validation_score as scorer
import multinerd_pt as pt
import multinerd_trial as transfer
from check import HERE, LOCK, digest, require, verify
from horizon_trial import save

from examples import entity_queue
from model_pool_mcp.qualification import seal

PLAN = HERE / "entity-queue-plan.json"
ENGLISH = HERE / "results/entity-validation.json"
PORTUGUESE = HERE / "results/multinerd-pt.json"
PRIORITIES = ("source", "supported", "spread")


def plan():
    verify()
    return {
        "protocol": LOCK,
        "inputs": {
            p.name: digest(p)
            for p in (ENGLISH, en.PLAN, transfer.PLAN, HERE / "entity-gaps-plan.json")
        },
        "adapter": digest(Path(__file__)),
        "consumer": digest(Path(entity_queue.__file__)),
        "rates_per_100": [5, 10, 20],
        "priority": list(PRIORITIES),
        "primary": "Compare supported vs source at 10 proposals per 100 sentences, rounded down separately per domain. Count correct additions under the same review budget. No model selection or changes to its evidence.",
        "secondary": "Compare spread, number of rows touched, answers corrected or damaged by blind acceptance and upper bound for a perfect reviewer. Reconcile all suggestions against fill.",
        "order": "Unseen rows only, preserving original file order and repeated occurrences inside the split. No source text in output.",
        "scope": "Consumer simulation on known CrossNER data, PT policy fixed during inference before scoring MultiNERD. No real reviewer, timing or human acceptance measured. No promotion.",
    }


def items(text, obs):
    terms = {(text[a:b], label) for a, b, label in obs["groups"]["supported_gap"]}
    return text, obs["model"], obs["dictionary"], terms


def outcome(rows, truth, chosen):
    additions = {}
    correct = 0
    for entry in chosen:
        i, span = entry["row"], entry["span"]
        require(
            0 <= i < len(rows) and span not in additions.setdefault(i, set()),
            "Duplicate proposal",
        )
        additions[i].add(span)
        correct += span in truth[i]
    restored = spoiled = upper = 0
    for i, spans in additions.items():
        base = set(map(tuple, rows[i][1]))
        gold = truth[i]
        require(not base & spans, "Repeat of model output")
        restored += base != gold and base | spans == gold
        spoiled += bool(base) and base == gold and base | spans != gold
        upper += base != gold and base | (spans & gold) == gold
    return {
        "proposed": len(chosen),
        "rows": len(additions),
        "correct": correct,
        "wrong": len(chosen) - correct,
        "restored": restored,
        "spoiled": spoiled,
        "perfect_reviewer": upper,
        "order": seal(chosen),
    }


def compare(rows, truth, reference):
    require(len(rows) == len(truth) == reference["sentences"], "Population")
    total = reference["fill"]["recovered"] + reference["fill"]["added_false"]
    queues = {
        p: entity_queue.suggestions(rows, limit=total + 1, priority=p)
        for p in PRIORITIES
    }
    expected = None
    for queue in queues.values():
        summary = outcome(rows, truth, queue)
        keys = {(r["row"], r["span"], r["supported"]) for r in queue}
        require(
            summary["proposed"] == total
            and summary["correct"] == reference["fill"]["recovered"]
            and summary["restored"] == reference["fill"]["gained_exact"]
            and summary["spoiled"] == reference["fill"]["lost_exact"]
            and (expected is None or keys == expected),
            "Queue drift",
        )
        expected = keys
    return {
        "sentences": len(rows),
        "available": total,
        "budgets": {
            str(rate): {
                p: outcome(rows, truth, q[: len(rows) * rate // 100])
                for p, q in queues.items()
            }
            for rate in json.loads(PLAN.read_text())["rates_per_100"]
        },
    }


def english():
    source = json.loads(ENGLISH.read_text())
    sealpath = en.WORK / "seal"
    require(
        digest(sealpath) == source["seal"]
        and digest(en.PLAN) == source["plan"]
        and digest(HERE / "entity_validation_score.py") == source["scorer"],
        "English receipt",
    )
    chunks = scorer.verified_chunks(
        json.loads(en.PLAN.read_text()), json.loads(sealpath.read_text())
    )
    past = {
        t
        for d in crossner.DOMAINS
        for split in ("train", "test")
        for t, _ in crossner.examples(d, split)
    }
    for d in crossner.DOMAINS:
        rows = []
        truth = []
        observations = (r for c in chunks if c["domain"] == d for r in c["rows"])
        for r, (text, spans) in zip(
            observations, crossner.examples(d, "dev", labels=True), strict=True
        ):
            if text not in past:
                rows.append(items(text, r))
                truth.append(set(spans))
        yield d, compare(rows, truth, source["domains"][d])


def portuguese():
    source = json.loads(PORTUGUESE.read_text())
    sealpath = transfer.WORK / "seal"
    stamp = json.loads(sealpath.read_text())
    require(
        digest(sealpath) == source["seal"]
        and digest(transfer.PLAN) == source["plan"] == stamp["plan"]
        and digest(HERE / "multinerd_score.py") == source["scorer"],
        "PT receipt",
    )
    spec = json.loads(pt.SPEC.read_text())
    require(
        digest(pt.SPEC) == json.loads(transfer.PLAN.read_text())["files"]
        and digest(HERE / "multinerd_pt.py") == spec["adapter"]
        and all(digest(pt.source(s)) == v["sha256"] for s, v in spec["splits"].items()),
        "PT corpus",
    )
    observations = []
    for name in sorted(stamp["files"]):
        path = transfer.WORK / name
        require(digest(path) == stamp["files"][name], "Chunk")
        c = json.loads(path.read_text())
        require(c["start"] == len(observations), "Order")
        observations.extend(c["rows"])
    past = {t for split in ("train", "val") for t, _ in pt.examples(split)}
    rows = []
    truth = []
    for r, (text, spans) in zip(
        observations, pt.examples("test", labels=True), strict=True
    ):
        if text not in past:
            rows.append(items(text, r))
            truth.append(set(spans))
    yield "pt", compare(rows, truth, source["unseen"])


def report(lang):
    require(plan() == json.loads(PLAN.read_text()), "Plan drift")
    source, load = {"en": (ENGLISH, english), "pt": (PORTUGUESE, portuguese)}[lang]
    sections = dict(load())
    totals = {}
    for rate in next(iter(sections.values()))["budgets"]:
        totals[rate] = {}
        for key in PRIORITIES:
            scores = [s["budgets"][rate][key] for s in sections.values()]
            totals[rate][key] = {
                k: sum(r[k] for r in scores) for k in scores[0] if k != "order"
            }
    return {
        "plan": digest(PLAN),
        "source": digest(source),
        "language": lang,
        "sections": sections,
        "totals": totals,
        "promotion": False,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        require(not (transfer.WORK / "seal").exists(), "PT already sealed")
        save(PLAN, plan())
    else:
        print(
            json.dumps(report(sys.argv[1]), sort_keys=True, allow_nan=False, indent=2)
        )
