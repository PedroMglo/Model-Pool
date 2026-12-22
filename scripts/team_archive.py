"""Reconcile a bilingual index of edit briefs with unlabelled parliamentary recordings.

The human briefs are derived from public FalAR references. The rendering and
the lost associations are simulated. Answers come only from the OCR image and
the WAV, never the reference words, filenames, original order or target IDs.
"""

import asyncio
import itertools
import json
import math
import os
import random
import statistics
import tempfile
import textwrap
from pathlib import Path

from falar_sample import FOLDER, REVISION
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image, ImageDraw, ImageFont
from qualify import distance, normalize
from scipy.optimize import linear_sum_assignment
from team_speech import index

from model_pool_mcp.references import grant, revoke

BRIEFS = {
    611: "A resposta começa por retomar as perguntas de Francisco Lopes.",
    612: "The Communist Party is efficient at projecting its own view of society.",
    1834: "Uma resposta a Mariana Aiveca devolve a acusação de mentir ao partido dela.",
    1835: "Denying that the proposed rules encourage insecure jobs or mandatory expiry.",
    3057: "Como mudou o contacto das empresas com a Segurança Social através da tecnologia?",
    3058: "Commitment to cooperate with MPs on implementation difficulties with QREN funds.",
    4279: "Pedido à presidência para circular um documento pelos grupos e pelo Governo.",
    4280: "The previous legislature's record on corporate taxation shows no Socialist U-turn.",
    5502: "Abertura dirigida a Rita Rato sobre o fim da validade de uma medida.",
    5503: "We agree on the destination but take different routes to get there.",
    6725: "As vulnerabilidades reveladas pela emergência sanitária mundial em Portugal.",
    6726: "Recognition of frontline carers, firefighters, cleaners and school staff.",
    1364: "A diferença entre votar uma norma isolada e votar a revisão no seu conjunto.",
    1365: "Congratulations to Paulo Rangel on his new responsibilities within his party.",
    4094: "Recuperar a economia da Madeira e as condições de vida depois da catástrofe.",
    4095: "A national solidarity law illustrates collective mobilisation in a disaster.",
    6823: "Defesa das fontes renováveis num país sem petróleo que rejeita a opção nuclear.",
    6824: "Converting water mills and weirs to generate electricity needs regulation.",
    9552: "O dilema de proteger a democracia de quem explora as suas próprias liberdades.",
    9553: "Criticism of newspaper headlines and coffee-shop wisdom about political reform.",
    12282: "Porque é que o software não mostra quantos requerimentos foram submetidos?",
    12283: "Political expediency and the far left are blamed for breaking the consensus.",
    15011: "O papel da pluralidade cultural contra uma visão única, com uma alusão musical.",
    15012: "A speaker complains about being interrupted before starting a debate with PSD.",
}


def render(text, path, i):
    # Re-create a compressed export of a bilingual production brief.
    image = Image.new("RGB", (1220, 220), (247, 246, 240))
    draw = ImageDraw.Draw(image)
    draw.multiline_text(
        (38, 39),
        textwrap.fill(text, 52),
        font=ImageFont.load_default(size=36),
        spacing=15,
        fill="#302d2b",
    )
    image.save(path, quality=43 + (i * 7) % 41)


async def read_briefs(session, folder, briefs, metrics):
    texts = []
    errors = 0
    count = 0
    for i, brief in enumerate(briefs):
        path = folder / f"card-{i}.jpg"
        await asyncio.to_thread(render, brief, path, i)
        token = grant(path, 600)["file_ref"]
        try:
            r = await session.call_tool(
                "ask",
                {
                    "instruction": "Para reconstruir o índice de edição, lê o texto visível na imagem e conta as palavras sem identificar objetos.",
                    "file_ref": token,
                    "presentation": "diagnostic",
                },
            )
            assert not r.isError
            out = r.structuredContent
            assert token not in str(out) and str(path) not in str(out)
            assert out["status"] == "ok", out.get("issues")
            trace = out["execution"]
            assert trace["generative_calls"] == 0 and trace["models_loaded"] == 1
            metrics["ocr_ms"] += trace["elapsed_ms"]
            metrics["revisions"]["ocr"] = out["operations"][0]["provenance"]["revision"]
            metrics["max_kib"] = max(metrics["max_kib"], trace["peak_tree_rss_kib"])
            raw = out["result"]["ocr"]["pages"][0]["text"]
            assert len(raw.split()) == out["result"]["count"]["words"]
            texts.append(" ".join(raw.split()))
            truth = normalize(brief)
            errors += round(distance(truth, normalize(raw)) * len(truth))
            count += len(truth)
        finally:
            revoke(token)
    metrics["brief_cer"] = errors / count
    return texts


async def operation(session, tool, metrics, **inputs):
    result = await session.call_tool(tool, inputs)
    assert not result.isError
    out = result.structuredContent
    assert out["status"] == "ok" and len(out["operations"]) == 1
    op = out["operations"][0]
    assert op["capability"] == tool
    metrics[tool + "_ms"] += op["elapsed_ms"]
    metrics["max_kib"] = max(metrics["max_kib"], op["peak_tree_rss_kib"])
    metrics["revisions"][tool] = op["provenance"]["revision"]
    return op["result"]


def normalized(rows):
    # Within-query z-scores avoid adding incomparable logits and cosines.
    out = []
    for row in rows:
        center = statistics.fmean(row)
        scale = statistics.pstdev(row) or 1
        out.append([(x - center) / scale for x in row])
    return out


async def rank(session, questions, clips, metrics):
    query = (await operation(session, "embed", metrics, texts=questions, role="query"))[
        "vectors"
    ]
    passages = (
        await operation(session, "embed", metrics, texts=clips, role="passage")
    )["vectors"]
    dot = [
        [sum(x * y for x, y in zip(q, p, strict=True)) for p in passages] for q in query
    ]
    cross = []
    for q in questions:
        hits = (await operation(session, "rerank", metrics, query=q, passages=clips))[
            "ranking"
        ]
        assert sorted(h["index"] for h in hits) == list(range(len(clips)))
        cross.append([h["score"] for h in sorted(hits, key=lambda h: h["index"])])

    def words(text):
        return {word for word in normalize(text).split() if len(word) >= 4}

    overlap = [
        [
            len(words(q) & words(c)) / math.sqrt(max(1, len(words(q)) * len(words(c))))
            for c in clips
        ]
        for q in questions
    ]
    labels = []
    for clip in clips:
        items = (
            await operation(
                session, "classify", metrics, text=clip, labels=questions, language="pt"
            )
        )["labels"]
        scores = {item["label"]: item["score"] for item in items}
        assert len(scores) == len(questions)
        labels.append([scores[q] for q in questions])
    nli = list(map(list, zip(*labels, strict=True)))
    return {
        "lexical": [overlap],
        "e5": [dot],
        "mmarco": [cross],
        "classify": [nli],
        "fusion": [dot, cross],
        "fusion_with_labels": [dot, cross, nli],
    }


def combine(sources, available):
    signals = [
        normalized([[row[j] for j in available] for row in source])
        for source in sources
    ]
    return [
        [statistics.fmean(col) for col in zip(*rows, strict=True)]
        for rows in zip(*signals, strict=True)
    ]


def assign(scores):
    rows, cols = linear_sum_assignment(scores, maximize=True)
    assert list(rows) == list(range(len(scores)))
    return list(map(int, cols))


def incomplete(sources, available):
    # Recompute normalization after removing clips. Dummy columns allow abstention.
    partial = normalized(combine(sources, available))
    selected = assign([row + [1.5] * len(partial) for row in partial])
    return [available[j] if j < len(available) else None for j in selected]


def outcomes(picked, gold, missing):
    right = sum(x == y for x, y in zip(picked, gold, strict=True))
    return {
        "correct_links": right,
        "wrong_links": len(gold) - picked.count(None) - right,
        "abstentions": picked.count(None),
        "absences_detected": sum(
            pred is None and target in missing
            for pred, target in zip(picked, gold, strict=True)
        ),
    }


def stress(matrices, gold):
    # Simulated losses share the same scoring matrices. These are not new recordings.
    stats = {}
    for missing in itertools.combinations(range(len(gold)), 2):
        available = [i for i in range(len(gold)) if i not in missing]
        predictions = {
            name: incomplete(sources, available) for name, sources in matrices.items()
        }
        predictions["agreement"] = [
            a if a == b else None
            for a, b in zip(predictions["e5"], predictions["mmarco"], strict=True)
        ]
        for name, pred in predictions.items():
            measures = outcomes(pred, gold, missing)
            measures["complete_and_correct"] = int(
                measures["correct_links"] == len(available)
            )
            measures["scenarios_with_false_link"] = int(measures["wrong_links"] > 0)
            measures["scenarios"] = 1
            totals = stats.setdefault(name, {})
            for k, v in measures.items():
                totals[k] = totals.get(k, 0) + v
    for row in stats.values():
        assert row["correct_links"] + row["wrong_links"] + row["abstentions"] == row[
            "scenarios"
        ] * len(gold)
    return stats


def evaluate(sources, gold, missing):
    matrix = combine(sources, range(len(gold)))
    independent = [row.index(max(row)) for row in matrix]
    global_match = assign(matrix)

    def correct(pred):
        return sum(x == y for x, y in zip(pred, gold, strict=True))

    available = [i for i in range(len(gold)) if i not in missing]
    picked = incomplete(sources, available)
    return {
        "top1": correct(independent),
        "duplicates": len(gold) - len(set(independent)),
        "joint": correct(global_match),
        "joint_pt": sum(global_match[i] == gold[i] for i in range(0, len(gold), 2)),
        "joint_en": sum(global_match[i] == gold[i] for i in range(1, len(gold), 2)),
        "incomplete": outcomes(picked, gold, missing),
    }


async def run():
    data = json.loads((FOLDER / "sample.json").read_text())
    assert data["revision"] == REVISION
    report = {"revision": REVISION}
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["XDG_RUNTIME_DIR"] = tmp
        cfg = StdioServerParameters(
            command=str(FOLDER.parents[1] / ".venv/bin/model-pool-mcp"),
            env={
                **os.environ,
                "HF_HUB_OFFLINE": "1",
                "MODEL_POOL_HOME": str(FOLDER.parent / "full-pt"),
            },
        )
        async with stdio_client(cfg) as pipes, ClientSession(*pipes) as session:
            await session.initialize()
            for seed, split in enumerate(("dev", "test")):
                rows = [r for r in data["records"] if r["split"] == split]
                assert len(rows) == 12
                ids = [r["index"] for r in rows]
                assert sorted(ids) == [i for i in BRIEFS if i in ids]
                random.Random(543 + seed).shuffle(rows)
                metrics = {
                    "ocr_ms": 0,
                    "embed_ms": 0,
                    "rerank_ms": 0,
                    "classify_ms": 0,
                    "max_kib": 0,
                    "revisions": {},
                }
                questions = await read_briefs(
                    session, Path(tmp), [BRIEFS[i] for i in ids], metrics
                )
                transcripts = await index(rows, True)
                metrics.update(
                    asr_ms=sum(r[1] for r in transcripts),
                    max_kib=max(metrics["max_kib"], max(r[2] for r in transcripts)),
                )
                metrics["revisions"]["asr"] = transcripts[0][3]
                matrices = await rank(
                    session, questions, [" ".join(r[0]) for r in transcripts], metrics
                )
                gold = [[r["index"] for r in rows].index(i) for i in ids]
                report[split] = {
                    "measurements": metrics,
                    "all_pairs_missing": stress(matrices, gold),
                    "systems": {
                        name: evaluate(matrix, gold, {gold[2], gold[9]})
                        for name, matrix in matrices.items()
                    },
                }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(run())
