"""Matched SQuAD 2.0 questions on a single granted paragraph. Offline only."""

import argparse
import asyncio
import hashlib
import json
import math
import tempfile
import time
from pathlib import Path

from benchmarks.campaign_report import timing
from benchmarks.complex_inputs import granted
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.resource_probe import measured

DATA = {
    "en": (
        "dev-v2.0.json",
        "https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v2.0.json",
        "80a5225e94905956a6446d296ca1093975c4d3b3260f1d6c8f68bc2ab77182d8",
    ),
    "pt": (
        "dev-pt.json",
        "https://raw.githubusercontent.com/cjaniake/squad_v2.0_pt/14c1f2107cf5d81af607f1207a5c45d21da4ecdd/dev-v2.0.json",
        "c0367a8bd4ce80ee5cc08ff9c074e6d7ea5824f6a6c3bbd6dafed9140fea921d",
    ),
}
MODEL = "mmarco-minilm"
REVISION = "1427fd652930e4ba29e8149678df786c240d8825"
POLICY = {"max_threads": 2, "max_seconds": 60, "max_mib": 3200}


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def read(folder):
    result = {}
    for lang, (name, _, expected) in DATA.items():
        raw = (folder / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f"Unknown SQuAD revision for {lang}")
        result[lang] = json.loads(raw)["data"]
    return result


def spans(q, body):
    """Match labelled coordinates. A repeated string elsewhere is not evidence."""
    result = set()
    for a in q.get("answers", []):
        text = a["text"]
        start = a["answer_start"]
        if text.strip() and start >= 0 and body[start : start + len(text)] == text:
            result.add((start, start + len(text)))
    return sorted(result)


def pairs(english, translated):
    titles = sorted(english, key=lambda a: digest(a["title"]))
    calibration = {article["title"] for article in titles[:7]}
    foreign = {}
    for article in translated:
        for i, par in enumerate(article["paragraphs"]):
            for q in par["qas"]:
                if q["id"] in foreign:
                    raise ValueError("Repeated translated question ID")
                foreign[q["id"]] = (article["title"], i, par["context"], q)
    paired = []
    used = set()
    cross = {}
    for article in titles:
        subset = "calibration" if article["title"] in calibration else "test"
        for par in article["paragraphs"]:
            by_label = {False: [], True: []}
            group = set()
            for q in par["qas"]:
                key = q["id"]
                title, i, body, qt = foreign[key]
                group.add((title, i))
                if key in used or q["is_impossible"] != qt["is_impossible"]:
                    raise ValueError("Unpaired labels")
                used.add(key)
                if cross.setdefault(title, article["title"]) != article["title"]:
                    raise ValueError("Split leakage")
                if not q["is_impossible"] and (
                    not spans(q, par["context"]) or not spans(qt, body)
                ):
                    continue
                by_label[q["is_impossible"]].append(key)
            if len(group) != 1:
                raise ValueError("Translation changed context grouping")
            if not all(by_label.values()):
                continue
            keys = sorted(
                (min(items, key=digest) for items in by_label.values()), key=digest
            )
            for lang in DATA:
                body = par["context"] if lang == "en" else foreign[keys[0]][2]
                qs = {q["id"]: q for q in par["qas"]}
                labels = [qs[k] if lang == "en" else foreign[k][3] for k in keys]
                paired.append((subset, lang, body, labels))
    if used != foreign.keys():
        raise ValueError("Unpaired IDs")
    return paired


def classifier():
    from model_pool_mcp.catalog import candidate, installed, root
    from model_pool_mcp.onnx_adapter import Engine
    from model_pool_mcp.policy import verify_models

    verify_models([MODEL])
    model = candidate(MODEL)
    if installed(model)["revision"] != REVISION:
        raise ValueError("Unknown reranker revision")
    files = {f.rsplit("/", 1)[-1]: f for f in model["files"]}
    if "onnx/model_quantized.onnx" in model["files"]:
        files["model.onnx"] = "onnx/model_quantized.onnx"
    return Engine(root() / "models" / MODEL / "snapshot", 2, files)


async def compare(session, inputs, ranking, lang):
    request = {
        "capabilities": ["rerank"],
        "inputs": inputs,
        "language": lang,
        "policy": POLICY,
    }
    reply = await session.call_tool("analyze", {"request": request})
    data = reply.structuredContent
    if reply.isError or not data or data["status"] != "ok":
        raise ValueError("Missing service ranking")
    if data["operations"][0]["provenance"]["revision"] != REVISION:
        raise ValueError("Wrong service scorer")
    for a, b in zip(data["result"]["ranking"], ranking, strict=True):
        if a["index"] != b["index"] or not math.isclose(
            a["score"], b["score"], rel_tol=1e-5, abs_tol=1e-5
        ):
            raise ValueError("Native and supervised rerankers disagree")


def locate(hits, body, expected):
    covered = []
    for hit in hits:
        c = hit["candidate"]
        a, b = c["start"], c["end"]
        if (
            c["source"]["revision"] != digest(body)
            or not 0 <= a < b <= len(body)
            or body[a:b] != c["text"]
        ):
            raise ValueError("Source coordinates lost")
        covered.append(any(a <= left < right <= b for left, right in expected))
    return covered


async def search(session, token, lang, question):
    request = {
        "question": question,
        "sources": [{"file_ref": token}],
        "strategy": "lexical",
        "language": lang,
        "policy": POLICY,
        "limit": 5,
    }
    started = time.perf_counter()
    reply = await session.call_tool("ask_sources_v1", {"request": request})
    cost = 1000 * (time.perf_counter() - started)
    out = reply.structuredContent
    if (
        reply.isError
        or not out
        or out["status"] not in ("ok", "insufficient_evidence")
        or out["gaps"]
        or out["execution"]["generative_calls"]
        or token in json.dumps(out)
    ):
        codes = [e.get("code") for e in (out or {}).get("errors", [])]
        raise ValueError(f"Unexpected lexical failure ({lang}, {codes})")
    return out, cost


async def call(session, token, body, lang, q, engine, *, check):
    out, cost = await search(session, token, lang, q["question"])
    hits = out["hits"]
    covered = locate(hits, body, spans(q, body))
    evidence = out["contact"]
    score = None
    review_cost = None
    top_covered = False
    if hits:
        inputs = {
            "query": q["question"],
            "passages": [hit["candidate"]["text"] for hit in hits],
        }
        begin = time.perf_counter()
        ranking = engine.run("rerank", inputs, lang)["ranking"]
        review_cost = 1000 * (time.perf_counter() - begin)
        if check:
            await compare(session, inputs, ranking, lang)
        score = ranking[0]["score"]
        top_covered = covered[ranking[0]["index"]]
    return {
        "negative": q["is_impossible"],
        "contact": not out["abstained"],
        "coverage": evidence["matched_terms"] / max(1, evidence["content_terms"]),
        "score": score,
        "cited": any(covered),
        "first": any(covered[:1]),
        "reranked": top_covered,
        "checked": bool(check and hits),
        "search_ms": cost,
        "review_ms": review_cost,
    }


async def evaluate(folder, corpus):
    engine = classifier()
    rows = []
    async with registered_mcp_session(queue_ms=10000) as session:
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            path = Path(temp) / "context.txt"
            for index, (split, lang, body, qs) in enumerate(corpus):
                path.write_bytes(body.encode("utf-8"))
                with granted(path) as token:
                    for q in qs:
                        result = await call(
                            session,
                            token,
                            body,
                            lang,
                            q,
                            engine,
                            check=index % 200 in (0, 1),
                        )
                        rows.append({"split": split, "lang": lang, **result})
                if index % 100 == 1:
                    print("Paragraphs", index + 1, "questions", len(rows), flush=True)
    return rows


def cutoff(rows):
    """Strictly above this score. Do not select any ties on the boundary."""
    thresholds = []
    for lang in DATA:
        negatives = [
            r
            for r in rows
            if r["lang"] == lang and r["split"] == "calibration" and r["negative"]
        ]
        scores = sorted(
            (r["score"] for r in negatives if r["contact"] and r["score"] is not None),
            reverse=True,
        )
        if not scores:
            raise ValueError("Missing negative scores")
        thresholds.append(scores[min(len(negatives) // 50, len(scores) - 1)])
    return max(thresholds)


def results(rows, threshold):
    gates = {
        "contact": lambda r: True,
        "half": lambda r: r["coverage"] >= 0.5,
        "three_quarters": lambda r: r["coverage"] >= 0.75,
        "all": lambda r: r["coverage"] == 1,
        "rerank": lambda r: r["score"] is not None and r["score"] > threshold,
    }
    summary = []
    for lang in DATA:
        for split in ("calibration", "test"):
            group = [r for r in rows if r["lang"] == lang and r["split"] == split]
            n = sum(r["negative"] for r in group)
            if n * 2 != len(group) or not n:
                raise ValueError("Unbalanced sample")
            for name, gate in gates.items():
                selected = [r for r in group if r["contact"] and gate(r)]
                summary.append(
                    {
                        "language": lang,
                        "split": split,
                        "method": name,
                        "pairs": n,
                        "false_contact": sum(r["negative"] for r in selected),
                        "positive_contact": sum(not r["negative"] for r in selected),
                        "correct_span": sum(r["cited"] for r in selected),
                        "lexical_first": sum(r["first"] for r in selected),
                        "reranked_first": sum(r["reranked"] for r in selected),
                    }
                )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    datasets = read(args.folder)
    corpus = pairs(datasets["en"], datasets["pt"])
    if len(corpus) != 2404 or len({digest(group[2]) for group in corpus}) != len(
        corpus
    ):
        raise ValueError("Unexpected count or repeated paragraph")
    with measured(device=args.measure_device) as resources:
        rows = asyncio.run(evaluate(args.folder, corpus))
    boundary = cutoff(rows)
    report = {
        "schema_version": 1,
        "data": {l: {"url": url, "sha256": sha} for l, (_, url, sha) in DATA.items()},
        "questions_per_language": 11873,
        "paragraphs_per_language": 1204,
        "excluded_paragraphs": 1204 - len(corpus) // 2,
        "calibration_articles": 7,
        "test_articles": 28,
        "calls": len(rows),
        "admission_queue_ms": 10000,
        "rerank_comparisons": sum(r["checked"] for r in rows),
        "review_model": MODEL,
        "revision": REVISION,
        "threshold_exclusive": boundary,
        "search_stdio": timing([r["search_ms"] for r in rows]),
        "review_offline": timing(
            [r["review_ms"] for r in rows if r["review_ms"] is not None]
        ),
        "summary": results(rows, boundary),
        "resources": resources,
    }
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
