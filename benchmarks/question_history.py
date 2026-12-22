"""Reconcile SQuAD sampling across adapters before attributing novelty."""

import json

import global_trial
import index_trial
import paired
import reading_stop
import squad_context
import support_score
import support_trial
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network

from model_pool_mcp.qualification import seal


def distinct(batches):
    ids, texts = set(), set()
    for name, questions in batches:
        seen_ids = seen_text = repeats = 0
        fresh = []
        current = set()
        for key, text in sorted(questions.items()):
            value = " ".join(text.casefold().split())
            require(bool(key and value), "Empty question")
            seen_ids += key in ids
            seen_text += value in texts
            repeats += value in current
            if key not in ids and value not in texts and value not in current:
                fresh.append(key)
            current.add(value)
        ids.update(questions)
        texts.update(current)
        yield (
            name,
            set(fresh),
            {
                "n": len(questions),
                "prior_id": seen_ids,
                "prior_text": seen_text,
                "within_text": repeats,
                "fresh": len(fresh),
                "partition": seal(fresh),
            },
        )


def history():
    first = {k: v[0] for k, v in squad_context.sample().items()}
    stop = {k: q for _, k, q, _ in reading_stop.selected(reading_stop.population())}
    require(
        seal(list(reading_stop.selected(reading_stop.population())))
        == json.loads(reading_stop.PLAN.read_text())["sample"],
        "Stop sample",
    )
    return {
        name: (keys, info)
        for name, keys, info in distinct(
            [
                ("context", first),
                ("stop", stop),
                ("support", index_trial.population("support")[1]),
                ("index", index_trial.population("squad")[1]),
                ("global", global_trial.select()[1]),
            ]
        )
    }


def index_check(keys):
    root = index_trial.ROOT
    pin = index_trial.plan()
    require(pin == json.loads(index_trial.PLAN.read_text()), "Index plan")
    require(
        index_trial.report(pin)
        == json.loads((HERE / "results/index-trial.json").read_text()),
        "Index receipt",
    )
    pool, labels = index_trial.population("squad", labels=True)
    positions = {p: i for i, p in enumerate(pool)}
    rows = [
        json.loads((root / f"squad-{m}.json").read_text())["predictions"]
        for m in index_trial.METHODS
    ]
    out = {}
    for cutoff in (1, 8, 16):
        hits = [
            (
                labels[k][0],
                *[int(positions[labels[k][1]] in arm[k][:cutoff]) for arm in rows],
            )
            for k in sorted(keys)
        ]
        out[str(cutoff)] = {
            "words": sum(a for _, a, b in hits),
            "expanded": sum(b for _, a, b in hits),
            "paired": paired.paired(hits),
        }
    return out


def support_check(keys):
    receipt = json.loads((HERE / "results/support.json").read_text())
    require(receipt == support_score.score(), "Support receipt")
    pin = json.loads(support_trial.PLAN.read_text())
    labels = {
        seal(q["id"]): (seal(doc["title"]), p["context"].strip())
        for doc in squad_context.read(squad_context.BASE / "dev.json")["data"]
        for p in doc["paragraphs"]
        for q in p["qas"]
    }
    rows = []
    loads = [0, 0]
    for i, (k, inputs) in enumerate(support_trial.tasks()):
        if k not in keys:
            continue
        row = json.loads((support_trial.WORK / f"{i:02}.json").read_text())
        guesses = support_score.verify_row(row, pin)
        group, source = labels[k]
        passages = inputs["passages"]
        gold = passages.index(source) if source in passages else None
        rows.append(
            (
                group,
                {
                    name: support_score.peer.decision(v, gold)
                    for name, v in guesses.items()
                },
            )
        )
        loads[0] += len(row["adaptive"]["output"]["models"])
        loads[1] += row["bounded"]["output"]["loads"]
    require(len(rows) == len(keys), "Coverage")
    return {**support_score.compare(rows), "loads": loads}


def audit():
    verify()
    groups = history()
    return {
        "protocol": LOCK,
        "isolation": network(),
        "files": {
            k: digest(HERE / k)
            for k in (
                "question_history.py",
                "reading_stop.py",
                "reading-stop-plan.json",
                "squad-context-plan.json",
                "support-plan.json",
                "index-plan.json",
                "global-plan.json",
                "global_trial.py",
                "results/support.json",
                "results/index-trial.json",
            )
        },
        "history": {k: v for k, (_, v) in groups.items()},
        "support": support_check(groups["support"][0]),
        "index": index_check(groups["index"][0]),
        "scope": "Post hoc. Exclude prior IDs or case-folded whitespace-normalized queries, then keep first occurrence per batch by ID digest. Same articles. Full reports remain primary diagnostics.",
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True, allow_nan=False))
