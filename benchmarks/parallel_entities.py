"""Exact GLiNER mention and source-coordinate study on the two public UNER PUD tests.

Only aggregate scores and revision identifiers belong in the repository.
The local retrieval cache is a separate, optional artifact of this client.
"""

import argparse
import asyncio
import hashlib
import json
import time
from pathlib import Path

from benchmarks.campaign_report import timing
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.parallel_qa import checked_call, groups
from benchmarks.resource_probe import measured

# UniversalNER, Mayhew et al., NAACL 2024, original files CC BY-SA 3.0.
RELEASES = {
    "pt": (
        "Portuguese-PUD",
        "cda2cf86b68d45e896aab97ceca5e91d43a86db7",
        "e91d2e88c4e0b8007f2db01fbea8f101e83e6756ba21256aaf420e8af65fda8a",
    ),
    "en": (
        "English-PUD",
        "07ea0553144e3fcf3d6633efe2a075b725a0d262",
        "71fc0e18011e930f9a1a2fb68089d732eb2035a5840677d300626c8a1dedd2fb",
    ),
}
LABELS = {
    "en": {"person": "PER", "organization": "ORG", "location": "LOC"},
    "pt": {"pessoa": "PER", "organização": "ORG", "localização": "LOC"},
}
POLICY = {"max_threads": 2, "max_mib": 5200, "max_seconds": 150}


def release(lang):
    name, revision, digest = RELEASES[lang]
    return {
        "url": f"https://github.com/UniversalNER/UNER_{name}/blob/{revision}/{lang}_pud-ud-test.iob2",
        "sha256": digest,
        "license": "CC BY-SA 3.0",
        "credit": "UniversalNER, Mayhew et al. (2024)",
    }


def decode(block):
    lines = block.splitlines()

    def header(tag):
        marker = f"# {tag} = "
        (value,) = [s[len(marker) :] for s in lines if s.startswith(marker)]
        return value

    text = header("text")
    cursor = 0
    spans = []
    active = None
    for i, line in enumerate((s for s in lines if not s.startswith("#")), 1):
        order, form, tag, _, _ = line.split("\t")
        while cursor < len(text) and text[cursor].isspace():
            cursor += 1
        end = cursor + len(form)
        if not form or order != str(i) or text[cursor:end] != form:
            raise ValueError("Token does not match the released source text")
        if tag == "O":
            active = None
        elif tag[2:] in LABELS["en"].values() and tag.startswith("B-"):
            active = tag[2:]
            spans.append((cursor, end, active))
        elif tag.startswith("I-") and tag[2:] == active:
            spans[-1] = (spans[-1][0], end, active)
        else:
            raise ValueError("Unexpected IOB2 transition")
        cursor = end
    if not text or text[cursor:].strip():
        raise ValueError("Incomplete token coverage")
    return header("sent_id"), text, set(spans)


def documents(folder):
    corpora = {}
    for lang in RELEASES:
        path = folder / f"{lang}_pud-ud-test.iob2"
        if (
            path.stat().st_size > 1_000_000
            or hashlib.sha256(path.read_bytes()).hexdigest() != release(lang)["sha256"]
        ):
            raise ValueError("Unexpected dataset revision")
        corpus = {}
        offset = 0
        for block in path.read_text().strip().split("\n\n"):
            key, text, gold = decode(block)
            if key in corpus:
                raise ValueError("Repeated sentence")
            corpus[key] = {"text": text, "gold": gold, "start": offset}
            offset += len(text) + 1
        if len(corpus) != 1000:
            raise ValueError("Incomplete release")
        corpora[lang] = corpus
    if corpora["en"].keys() != corpora["pt"].keys():
        raise ValueError("Not a parallel release")
    return corpora


def scores(predictions, reference):
    hits = len(predictions & reference)
    p = hits / len(predictions) if predictions else 0
    r = hits / len(reference) if reference else 0
    return {
        "matches": hits,
        "predicted": len(predictions),
        "reference": len(reference),
        "precision": round(p, 6),
        "recall": round(r, 6),
        "f1": round((2 * p * r) / (p + r), 6) if p + r else 0,
    }


def metrics(observations, corpus):
    if observations.keys() != corpus.keys():
        raise ValueError("Incomplete prediction set")
    gold = {(k, *v) for k, row in corpus.items() for v in row["gold"]}
    found = {(k, *v) for k, spans in observations.items() for v in spans}
    negative = [k for k, row in corpus.items() if not row["gold"]]
    return {
        "sentences": len(corpus),
        "negative_sentences": len(negative),
        "false_positives_on_negatives": sum(bool(observations[k]) for k in negative),
        "exact_sentences": sum(
            obs == corpus[k]["gold"] for k, obs in observations.items()
        ),
        "typed": scores(found, gold),
        "boundaries": scores({x[:3] for x in found}, {x[:3] for x in gold}),
        "classes": {
            label: scores(
                {x for x in found if x[-1] == label},
                {x for x in gold if x[-1] == label},
            )
            for label in sorted(LABELS["en"].values())
        },
    }


def span(entity, labels, text):
    a, b = entity["start"], entity["end"]
    if not 0 <= a < b <= len(text) or text[a:b] != entity["text"]:
        raise ValueError("Entity offset drift")
    return (a, b, labels[entity["label"]])


async def infer(session, corpus, lang, vocabulary):
    labels = LABELS[vocabulary]
    model = None
    found = {k: set() for k in corpus}
    costs = []
    peak = 0
    keys = list(corpus)
    for batch in groups(keys, 128):
        texts = [corpus[k]["text"] for k in batch]
        request = {
            "capabilities": ["extract_entities"],
            "language": lang,
            "policy": POLICY,
            "inputs": {
                "labels": list(labels),
                "entity_batches": list(groups(texts, 16)),
            },
        }
        started = time.perf_counter()
        out = await checked_call(session, "analyze", request)
        costs.append((time.perf_counter() - started) * 1000)
        data, execution = out["result"], out["execution"]
        receipt = out["operations"][0]["provenance"]
        identity = {k: receipt[k] for k in ("model", "revision", "dependencies")}
        if (
            model
            and model != identity
            or data["text_count"] != len(batch)
            or data["batch_sizes"]
            != list(map(len, request["inputs"]["entity_batches"]))
            or execution["models_loaded"] != 1
        ):
            raise ValueError("Inconsistent batch or producer")
        model = identity
        peak = max(peak, execution["peak_tree_rss_kib"])
        for entity in data["entities"]:
            i = entity["text_index"]
            item = span(entity, labels, texts[i])
            if item in found[batch[i]]:
                raise ValueError("Repeated model span")
            found[batch[i]].add(item)
        if data["without_hits"] != [i for i, k in enumerate(batch) if not found[k]]:
            raise ValueError("Empty sentence drift")
        print(lang, vocabulary, "batch", len(costs), len(batch), flush=True)
    return found, {
        "labels": vocabulary,
        "producer": model,
        "latency": timing(costs),
        "peak_tree_kib": peak,
        **metrics(found, corpus),
    }


async def projection(session, corpus, lang, found, producer):
    # The canonical view joins released sentence strings with a newline.
    keys = sorted(
        (k for k, r in corpus.items() if r["start"] > 0),
        key=lambda k: hashlib.sha256(k.encode()).hexdigest(),
    )[:32]
    labels = LABELS["en"]
    checked = 0
    elapsed = []
    for group in groups(keys, 16):
        entries = []
        for k in group:
            data = corpus[k]
            candidate = {
                "id": k,
                "source": {
                    "source_id": lang,
                    "segment_id": k,
                    "revision": release(lang)["sha256"],
                    "modality": "text",
                    "provenance": {"view": "sentence_lines"},
                },
                "text": data["text"],
                "start": data["start"],
                "end": data["start"] + len(data["text"]),
                "derivation": "native_text",
            }
            entries.append({"candidate": candidate})
        req = {
            "rankings": [{"id": "sentences", "channel": "lexical", "hits": entries}],
            "entity_labels": list(labels),
            "limit": 16,
            "language": lang,
            "policy": POLICY,
        }
        started = time.perf_counter()
        out = await checked_call(session, "knowledge_v1", req)
        elapsed.append((time.perf_counter() - started) * 1000)
        stage = out["stages"]["entities"]
        if stage["reviewed"] != len(group) or any(
            stage["provenance"][k] != v for k, v in producer.items()
        ):
            raise ValueError("Wrong producer or incomplete evidence projection")
        for hit, k in zip(out["hits"], group, strict=True):
            data = corpus[k]
            c = hit["candidate"]
            if (
                c["id"] != k
                or c["text"] != data["text"]
                or c["source"]["revision"] != release(lang)["sha256"]
                or {span(e, labels, c["text"]) for e in hit["entities"]} != found[k]
            ):
                raise ValueError("Batched and source-linked predictions differ")
            for entity in hit["entities"]:
                if any(
                    entity["source_" + p] != entity[p] + data["start"]
                    for p in ("start", "end")
                ):
                    raise ValueError(
                        "Projected mention is outside its original context"
                    )
                checked += 1
    return {
        "latency": timing(elapsed),
        "sentences": len(keys),
        "checked_spans": checked,
    }


async def run(folder):
    corpora = documents(folder)
    report = {
        "schema_version": 1,
        "sources": {lang: release(lang) for lang in RELEASES},
        "languages": {},
    }
    cache = {}
    async with registered_mcp_session() as session:
        for lang, corpus in corpora.items():
            found, rec = await infer(session, corpus, lang, "en")
            report["languages"][lang] = {
                "standard": rec,
                "projected": await projection(
                    session, corpus, lang, found, rec["producer"]
                ),
            }
            cache[lang] = {k: sorted(v) for k, v in found.items()}
            if lang == "pt":
                pt, card = await infer(session, corpus, lang, "pt")
                report["languages"][lang].update(
                    translated=card,
                    common=metrics({k: found[k] & pt[k] for k in corpus}, corpus),
                    union=metrics({k: found[k] | pt[k] for k in corpus}, corpus),
                )
    return report, cache


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    with measured(device=args.measure_device) as resources:
        report, cache = asyncio.run(run(args.folder))
    args.output.write_text(
        json.dumps({**report, "resources": resources}, indent=2, allow_nan=False) + "\n"
    )
    if args.cache:
        args.cache.write_text(
            json.dumps(
                {"predictions": cache, "sources": report["sources"]}, allow_nan=False
            )
        )


if __name__ == "__main__":
    main()
