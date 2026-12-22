"""Audit selective review on existing paired decisions without invoking inference."""

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from statistics import median

import paired
from additional_records import passage_routes, science_retrieval, scifact
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

from model_pool_mcp import marginal
from model_pool_mcp.qualification import read_record, seal

BASE = HERE.parent / "artifacts/benchmarks"
WORK = BASE / "v1/reviewgate"
PRICE = 10
POLICIES = ("fallback_on_withheld", "replace_on_accept", "require_agreement")


@dataclass(frozen=True)
class Decision:
    answer: str | int | None
    correct: bool
    steps: int
    ms: float
    grounded: bool | None = None

    @property
    def outcome(self):
        if self.answer is None:
            return "withheld"
        return "correct" if self.correct else "wrong"

    @property
    def token(self):
        return seal(self.answer) if self.answer is not None else None

    @property
    def loss(self):
        if self.answer is None:
            return 1
        return 0 if self.correct else PRICE


@dataclass(frozen=True)
class Case:
    key: str
    group: int
    labelled: bool
    first: Decision
    second: Decision


def apply(first, second, method):
    """Use only the observed answers. For agreement, retain the first rationale."""
    if method == "control":
        return first, False
    if method == "candidate":
        return second, True
    if method == "fallback_on_withheld":
        return (second, True) if first.answer is None else (first, False)
    if first.answer is None:
        return first, False
    if method == "replace_on_accept":
        return second, True
    require(method == "require_agreement", "Policy")
    if first.answer == second.answer:
        return first, True
    return Decision(None, False, 0, 0), True


def measure(cases, method, budget):
    loss = []
    results = []
    times = []
    steps = []
    calls = 0
    for case in cases:
        a, b = case.first, case.second
        result, consult = apply(a, b, method)
        calls += int(consult)
        use = [] if method == "candidate" else [a]
        if consult:
            use.append(b)
        steps.append(sum(r.steps for r in use))
        times.append(sum(r.ms for r in use))
        results.append(result)
        loss.append((case.group, -a.loss, -result.loss))
    accepted = sum(r.answer is not None for r in results)
    correct = sum(r.correct for r in results)
    require(
        min(times) > 0
        and max(times) <= 1000 * budget.seconds
        and max(steps) <= budget.steps,
        "Replay exceeds per-request bounds",
    )
    return {
        "cases": len(cases),
        "candidate_cases": calls,
        "accepted": accepted,
        "correct": correct,
        "wrong": accepted - correct,
        "withheld": len(cases) - accepted,
        "loss": sum(r.loss for r in results),
        "coverage": accepted / len(cases),
        "precision": correct / accepted if accepted else None,
        "grounded": sum(bool(r.grounded) for r in results)
        if any(c.first.grounded is not None for c in cases)
        else None,
        "max_steps": max(steps),
        "summed_service_ms": sum(times),
        "median_service_ms": median(times),
        "savings_per_case": paired.paired(loss) if method in POLICIES else None,
    }


def compare(cases, control, candidate):
    table = marginal.DecisionPairs.aggregate(
        control,
        candidate,
        (
            (c.key, c.first.outcome, c.second.outcome, c.first.token, c.second.token)
            for c in cases
        ),
    )
    path = WORK / (table.key + ".json")
    if not path.exists():
        save(path, table.model_dump(mode="json"))
    files = [BASE / "experiments" / (x.key + ".json") for x in (control, candidate)]
    require(
        all(
            read_record(p) == x
            for p, x in zip(files, (control, candidate), strict=True)
        ),
        "Ledger",
    )
    report = json.loads(
        subprocess.check_output(
            [
                sys.executable,
                "-m",
                "model_pool_mcp.cli",
                "qualification",
                "--escalation",
                str(PRICE),
                *files,
                path,
            ],
            timeout=30,
        )
    )
    require(report == marginal.escalation(control, candidate, PRICE, table), "CLI")
    options = {
        k: measure(cases, k, control.scope.budget)
        for k in ("control", "candidate", *POLICIES)
    }
    for k in POLICIES:
        require(
            all(
                report[k][field] == v
                for field, v in options[k].items()
                if field in report[k]
            ),
            "Policy",
        )
        require(
            report[k]["savings_vs_control"]
            == options["control"]["loss"] - options[k]["loss"]
            and report[k]["savings_vs_candidate"]
            == options["candidate"]["loss"] - options[k]["loss"],
            "Delta",
        )
    return {"pairs": table.model_dump(mode="json"), "cli": report, "replay": options}


def claims():
    from claim_score import evaluate, score
    from scifact import DATA, checksum
    from scifact_claims import evidence_sets, original, request
    from scifact_score import bm25, clusters

    report = read(HERE / "results/r03-claims.json")
    path = DATA / checksum(report["receipt"]) / "predictions.json"
    require(
        digest(path) == report["predictions_sha256"] and score(path) == report,
        "Prior decisions",
    )
    rows = read(path)["rows"]
    sentences, labels = original()
    ranks = bm25(sentences, {k: v["claim"] for k, v in labels.items()})
    groups = clusters({k: v["cited_doc_ids"] for k, v in labels.items()})
    units = {idx: i for i, group in enumerate(groups) for idx in group}
    data = []
    retrieval = {
        "annotated": 0,
        "complete_first": 0,
        "complete_16": 0,
        "one_sentence_in_16": 0,
        "first_complete_neutral": 0,
        "first_complete_wrong": 0,
        "first_complete_correct": 0,
    }
    for i, (key, label) in enumerate(labels.items()):
        group = evidence_sets(label)
        rank = ranks[key]
        first = any(set(g) <= {rank[0]} for g in group)
        retrieval["annotated"] += bool(group)
        retrieval["complete_first"] += first
        retrieval["complete_16"] += any(set(g) <= set(rank) for g in group)
        retrieval["one_sentence_in_16"] += any(
            len(g) == 1 and g[0] in rank for g in group
        )
        decisions = []
        for name, ids in (("single", rank[:1]), ("contrast", rank)):
            row = rows[key][name]
            req = request(name, label["claim"], [sentences[k] for k in ids])
            require(checksum(req) == row["input"], "Candidate reconstruction")
            selected = (
                ids
                if name == "single"
                else ([] if row["index"] is None else [ids[row["index"]]])
            )
            require(
                [tuple(k) for k in row["selected"]] == selected, "Selected location"
            )
            stats = evaluate(label, row)
            if first and name == "single":
                tag = (
                    "neutral"
                    if not stats["accepted"]
                    else "correct"
                    if stats["correct"]
                    else "wrong"
                )
                retrieval["first_complete_" + tag] += 1
            decisions.append(
                Decision(
                    row["relation"] if stats["accepted"] else None,
                    bool(stats["correct"]),
                    len(row["steps"]),
                    row["ms"],
                    bool(stats["grounded"]),
                )
            )
        data.append(Case(seal(key), units[i], bool(group), *decisions))
    methods = {x.configuration: x for x in scifact(True)}
    result = compare(data, methods["single"], methods["contrast"])
    result["retrieval"] = retrieval
    result["annotated"] = {
        p: measure([c for c in data if c.labelled], p, methods["single"].scope.budget)
        for p in result["replay"]
    }
    result["unlabelled_proposals"] = {
        p: r["accepted"] - result["annotated"][p]["accepted"]
        for p, r in result["replay"].items()
    }
    return result


def science():
    import sciq_trial as trial
    from sciq_score import verify_row

    pin = read(trial.PLAN)
    report = read(HERE / "results/sciq.json")
    stamp = read(trial.WORK / "seal")
    require(
        digest(trial.WORK / "seal") == report["receipts"]
        and stamp["plan"] == digest(trial.PLAN) == report["plan"],
        "Science receipt",
    )
    items = trial.tasks()
    require(
        seal(items) == pin["partition"] and len(items) == len(stamp["files"]) == 1000,
        "Science inventory",
    )
    labels = {seal(q): t for q, t in zip(*trial.source(), strict=True)}
    sources = {trial.A: "primary", trial.B: "secondary"}
    batches = {name: [] for name in ("primary", "secondary", *sources)}
    missing = 0
    for i, (key, x, leader) in enumerate(items):
        path = trial.WORK / f"{i:04}.json"
        require(digest(path) == stamp["files"][path.name], "Packet")
        row = read(path)
        require(key == row["key"] and seal(x) == row["input"], "Case")
        _, streams, guesses = verify_row(row, x, leader, pin)
        truth = labels[key]
        present = truth in x["passages"]
        missing += bool(truth) and not present
        gold = x["passages"].index(truth) if present else None
        answers = {}
        for name in ("native", *batches):
            choice = guesses[name]
            stream = streams[sources.get(name, name)]
            answers[name] = Decision(
                choice,
                choice is not None and choice == gold,
                stream["steps"],
                1000 * stream["seconds"],
            )
        for name, batch in batches.items():
            batch.append(Case(key, i, bool(truth), answers["native"], answers[name]))
    methods = {x.configuration: x for x in science_retrieval()}
    results = {}
    for name, batch in batches.items():
        result = compare(
            [c for c in batch if c.labelled], methods["native"], methods[name]
        )
        result["unlabelled_proposals"] = {
            p: sum(
                apply(c.first, c.second, p)[0].answer is not None
                for c in batch
                if not c.labelled
            )
            for p in result["replay"]
        }
        results[name] = result
    return {
        "known_absent_from_shortlist": missing,
        "arms": results,
        "dependence": shared_vote(batches, sources),
    }


def shared_vote(batches, sources):
    dependence = {}
    for encoder, arm in sources.items():
        inflation = []
        extra_unknown = 0
        for raw, mixed in zip(batches[encoder], batches[arm], strict=True):
            require(raw.key == mixed.key and raw.first == mixed.first, "Shared vote")
            independent, _ = apply(raw.first, raw.second, "require_agreement")
            fused, _ = apply(mixed.first, mixed.second, "require_agreement")
            require(
                independent.answer is None or independent.answer == fused.answer,
                "Lost consensus",
            )
            if raw.labelled:
                inflation.append((raw.group, -fused.loss, -independent.loss))
            else:
                extra_unknown += independent.answer is None and fused.answer is not None
        dependence[encoder] = {
            "savings_without_reused_vote": paired.paired(inflation),
            "extra_unlabelled_with_reused_vote": extra_unknown,
        }
    return dependence


def bilingual():
    import passage_trial as trial
    from passage_score import reconcile

    report = read(HERE / "results/passage.json")
    stamp = read(trial.WORK / "seal")
    require(
        digest(trial.WORK / "seal") == report["seal"]
        and stamp["plan"] == digest(trial.PLAN) == report["plan"],
        "Passage seal",
    )
    records = list(passage_routes())
    results = {}
    keys = []
    for source, lang in trial.LANG.items():
        methods = {r.configuration: r for r in records if r.scope.language == lang}
        sources = {trial.A: "primary", trial.B: "secondary"}
        batches = {name: [] for name in ("primary", "secondary", *sources)}
        ids = set()
        for i, (key, x, gold) in enumerate(trial.cases(source)):
            path = trial.WORK / f"{source}-{i:02}.json"
            require(digest(path) == stamp["files"][path.name], "Passage packet")
            row = read(path)
            require(
                row["key"] == key and row["input"] == seal(x), "Passage reconstruction"
            )
            ids.add(key)
            _, tops = reconcile(row["replies"])
            answers = {}
            for name in ("native", *batches):
                reply = row["replies"][sources.get(name, name)]
                top = tops[name]
                answers[name] = Decision(
                    top[0] if len(top) == 1 else None,
                    top == [gold],
                    reply["steps"],
                    1000 * reply["seconds"],
                )
            for name, batch in batches.items():
                batch.append(Case(key, i, True, answers["native"], answers[name]))
        keys.append(ids)
        results[lang] = {
            name: compare(batches[name], methods["native"], methods[name])
            for name in sources.values()
        }
        # Individual ranks are components, not direct calls. Do not mix
        # channels in a CLI comparison or attribute a latency to them.
        effect = shared_vote(batches, sources)
        for encoder, arm in sources.items():
            rows = batches[encoder]
            component = report["results"][source]["methods"][encoder]
            require(
                methods[encoder].scope.channel == "component"
                and sum(r.second.correct for r in rows) == component["hits"]
                and sum(r.second.answer is not None for r in rows)
                == component["unique"],
                "Component coverage",
            )
            proposals = [apply(r.first, r.second, "require_agreement")[0] for r in rows]
            results[lang][arm]["separate_votes"] = {
                "encoder": encoder,
                "accepted": sum(d.answer is not None for d in proposals),
                "correct": sum(d.correct for d in proposals),
                "loss": sum(d.loss for d in proposals),
                **effect[encoder],
            }
    require(keys[0] == keys[1] and len(keys[0]) == 48, "Shared population")
    return results


def run():
    verify()
    isolation = network()
    result = {
        "protocol": LOCK,
        "script": digest(Path(__file__)),
        "implementation": digest(Path(marginal.__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "paired.py",
                "claim_score.py",
                "scifact_claims.py",
                "scifact_score.py",
                "sciq_score.py",
                "sciq_trial.py",
                "passage_score.py",
                "passage_trial.py",
            )
        },
        "sources": {
            k: digest(HERE / "results" / k)
            for k in ("r03-claims.json", "sciq.json", "passage.json")
        },
        "scope": "Post hoc. Sealed historical predictions, no new inference. Add recorded call times without shared preparation. These are service-time estimates, not measured cascade latency. Same-case costs use 10 per wrong and 1 per withheld. R03 counts unlabelled proposals as wrong in the original metric, and separately scores the labelled subset. SciQ scores only labelled cases. Agreement retains the first answer and its evidence. No promotion.",
        "claims": claims(),
        "science": science(),
        "bilingual": bilingual(),
    }
    require(network() == isolation, "Network")
    return result


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True, allow_nan=False))
