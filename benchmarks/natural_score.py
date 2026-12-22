"""Evaluate sealed bilingual requests; do not export source text or individual spans."""

import sys
from collections import Counter, defaultdict
from pathlib import Path

import line_pair as line
import ner_pair as ner
from av_refs import read
from check import HERE, digest, require
from horizon_trial import save
from page_pair import trace

from examples.integer_review import review
from model_pool_mcp.qualification import seal


def verified(t, name, n):
    lock = read(t.WORK / (name + ".commit.json"))
    require(
        lock["plan"] == digest(t.PLAN)
        and len(lock["files"]) == n
        and all(
            Path(k).name == k and digest(t.WORK / k) == h
            for k, h in lock["files"].items()
        ),
        "Prediction seal",
    )
    spec = t.pin()
    require(spec == read(t.PLAN), "Plan")
    return lock, spec


def entity_counts(expected, actual):
    counts = Counter()
    for gold, found in zip(expected, actual, strict=True):
        counts.update(
            {
                "texts": 1,
                "predicted": len(found),
                "targets": len(gold),
                "correct": len(gold & found),
                "exact": int(found == gold),
                "exact_nonempty": int(found == gold and bool(found)),
                "no_hits": int(not found),
                "empty_reference": int(not gold),
                "missed_text": int(not found and bool(gold)),
                "false_alarm": int(bool(found) and not gold),
            }
        )
    denom = counts["predicted"] + counts["targets"]
    return {**counts, "f1": 2 * counts["correct"] / denom if denom else None}


def references(d, texts):
    if d == "empty":
        return [set() for _ in texts]
    source = (
        ner.pt.examples("val", labels=True)
        if d == "multi"
        else ner.en.examples(d, "dev", labels=True)
    )
    by_text = {}
    chosen = set(texts)
    for text, spans in source:
        if text in chosen:
            require(
                by_text.setdefault(text, set(spans)) == set(spans),
                "Multiple annotations",
            )
    return [by_text[text] for text in texts]


def inspect_entities(row, args, lang):
    out = row["out"]
    stats = trace(row, lang, "entities", ["extract_entities"])
    ex = out["execution"]
    texts = [s for g in args["entity_batches"] for s in g]
    sizes = list(map(len, args["entity_batches"]))
    require(stats["loads"] == 1 and ex["steps_used"] == len(sizes), "Load or steps")
    if out["status"] == "abstain":
        require(
            not out.get("result")
            and out["failure_trace"]["code"] == out["error"]["code"] == "empty_result",
            "Refusal",
        )
        (provider,) = ex["no_matches"]
        stats["trace"] = seal(out["failure_trace"])
        hits = []
    else:
        require(out["status"] == "ok", "Entity status")
        r = out["result"]
        hits = r["entities"]
        provider = out["evidence"][-1]["provenance"]
        location = out["evidence"][-1]["location"]
        seen = {h["text_index"] for h in hits}
        require(
            hits
            and r["text_count"] == len(texts) == location["texts"]
            and r["batch_sizes"] == sizes == location["batch_sizes"]
            and r["without_hits"] == sorted(set(range(len(texts))) - seen)
            and location["spans"]
            == [[h["text_index"], h["start"], h["end"]] for h in hits],
            "Scope",
        )
    require(
        provider["model"] == "gliner-multi"
        and provider["revision"] == ner.previous.PINS["gliner-multi"],
        "Provider",
    )
    for h in hits:
        i, a, b = h["text_index"], h["start"], h["end"]
        require(
            0 <= i < len(texts)
            and 0 <= a < b <= len(texts[i])
            and texts[i][a:b] == h["text"]
            and h["label"] in args["labels"],
            "Span offsets",
        )
    msg = out.get("answer", "")
    return {
        **stats,
        "batches": len(sizes),
        "mentions": len(hits),
        "structured": seal(out.get("result")),
        "visible_offsets": sum(f"[{h['start']}, {h['end']})" in msg for h in hits),
    }, hits


def entity_report():
    lock, spec = verified(ner, "ner", 18)
    _, inputs = ner.population()
    inputs["empty"] = ner.NEGATIVES
    targets = {d: references(d, rows) for d, rows in inputs.items()}
    blocks = defaultdict(list)
    predictions = {}
    for key, prompt, args in ner.jobs(spec, inputs):
        d, part, labels, lang = key
        filename = ner.label(key)
        row = read(ner.WORK / filename)
        require(
            filename in lock["files"]
            and row["key"] == key
            and row["input"] == seal([args, prompt]),
            "Identity",
        )
        stats, hits = inspect_entities(row, args, lang)
        mapping = (
            spec["translated"]
            if labels == "pt"
            else (spec["sample"][d]["labels"] if d != "empty" else {"person": "person"})
        )
        k = (d, labels, lang)
        blocks[k].append({"part": part, **stats})
        actual = predictions.setdefault(k, [set() for _ in inputs[d]])
        for h in hits:
            actual[h["text_index"]].add((h["start"], h["end"], mapping[h["label"]]))
    groups = []
    for k, found in sorted(predictions.items()):
        d, labels, lang = k
        groups.append(
            {
                "key": list(k),
                "runs": blocks[k],
                "quality": entity_counts(targets[d], found),
            }
        )
    combinations = {}
    for lang in ner.PROMPTS:
        first, second = [predictions["multi", labels, lang] for labels in ("en", "pt")]
        gold = targets["multi"]
        combinations[lang] = {
            arm: entity_counts(
                gold, [op(a, b) for a, b in zip(first, second, strict=True)]
            )
            for arm, op in (("intersection", set.intersection), ("union", set.union))
        }
    return {"lock": lock, "groups": groups, "label_comparison": combinations}


def quality(links, order, invalid):
    correct = sum(i not in invalid and order[i] == j for i, j in links)
    n = len(links)
    return {
        "n": len(order),
        "targets": len(order) - len(invalid),
        "accepted": n,
        "correct": correct,
        "wrong_on_missing": sum(i in invalid for i, _ in links),
        "f1": 2 * correct / (n + len(order) - len(invalid)),
    }


def line_report():
    lock, _ = verified(line, "line", 24)
    groups = []
    for arm in line.ARMS:
        names = line.experts(arm)
        mode = "consensus" if len(names) == 2 else "reciprocal"
        for key, left, right, prompt in line.jobs(arm):
            source, track, _, lang = key
            filename = line.label(key)
            row = read(line.WORK / filename)
            require(
                filename in lock["files"]
                and row["key"] == key
                and row["input"] == seal([left, right, prompt]),
                "Identity",
            )
            out = row["out"]
            require(out["status"] == "ok", "Alignment status")
            evidence = line.prior.check(out, left, right, names, mode)
            links = evidence["links"]
            _, _, order, changed = line.population(source)
            invalid = changed if track == "changed" else []
            filtered = review(left, right, links)
            lexical = line.prior.lexical(left, right)
            stats = trace_line(row, lang, names)
            groups.append(
                {
                    "key": key,
                    **stats,
                    "quality": quality(links, order, invalid),
                    "checked": filtered["checked"],
                    "filtered": quality(filtered["kept"], order, invalid),
                    "lexical": quality(lexical, order, invalid),
                    "lexical_filtered": quality(
                        review(left, right, lexical)["kept"], order, invalid
                    ),
                }
            )
    return {"lock": lock, "groups": groups}


def trace_line(row, lang, names):
    pre, out = row["preview"], row["out"]
    ids = [e["id"] for e in out["evidence"]]
    require(
        len(set(ids)) == len(ids)
        and all(e["provenance"]["engine"] for e in out["evidence"])
        and out["answer"].strip()
        and out["result"]["alignment_unit"] == "line",
        "Line evidence",
    )
    n = len(out["result"]["alignments"])
    return {
        "selected": pre["status"] == "preview"
        and all(r["plan"]["steps"] == ["align"] for r in (pre, out)),
        "language": all(r["plan"]["language"] == lang for r in (pre, out)),
        "loads": out["execution"]["models_loaded"],
        "steps": out["execution"]["steps_used"],
        "structured": seal(out["result"]),
        "trace": seal(out["evidence"]),
        "announced": (f"10 de {n} pares" if lang == "pt" else f"10 of {n} pairs")
        in out["answer"],
        "wall": row["wall"],
        "case": row["case"],
        "peak": row["peak"],
    }


def score(kind, stage):
    report = HERE / "results" / f"{kind}-{stage}.json"
    data = {"ner": entity_report, "line": line_report}[kind]()
    save(report, {**data, "scorer": digest(Path(__file__)), "promotion": False})
    print(digest(report))


if __name__ == "__main__":
    score(sys.argv[1], "pair")
