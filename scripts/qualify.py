"""Reproducible, offline real-weight experiments. Prints JSONL, no request contents."""

import base64
import json
import platform
import re
import subprocess
import tempfile
import time
from pathlib import Path

import psutil
from PIL import Image, ImageDraw, ImageFont

if __package__:
    from .make_test_documents import make_documents
else:
    from make_test_documents import make_documents
from model_pool_mcp.catalog import catalog, root
from model_pool_mcp.contracts import Request
from model_pool_mcp.diagnostics import doctor
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.resources import gpu
from model_pool_mcp.service import execute


def emit(**data):
    print(json.dumps(data), flush=True)


def run(cap, language="en", **data):
    req = Request(capabilities=[cap], language=language, inputs=data)
    for _ in range(6000):
        response = execute(req)
        if response.get("error", {}).get("code") != "busy":
            break
        time.sleep(0.1)
    if response["status"] == "error":
        emit(failure=cap, code=response["error"]["code"])
        return {}
    op = response["operations"][0]
    result = op.pop("result")
    emit(
        **op,
        language=language,
        status=response["status"],
        input_bytes=len(req.model_dump_json().encode()),
        requests_per_s=1000 / max(1, op["elapsed_ms"]),
    )
    return result


def distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        new = [i]
        for j, y in enumerate(b, 1):
            new.append(min(new[-1] + 1, row[j] + 1, row[j - 1] + int(x != y)))
        row = new
    return row[-1] / max(1, len(a))


def normalize(s):
    return " ".join(re.findall(r"\w+", s.lower()))


def invoice_fixture(folder):
    font = ImageFont.load_default(size=38)
    invoice = Image.new("RGB", (1150, 920), "white")
    draw = ImageDraw.Draw(invoice)
    draw.text((40, 32), "INVOICE 2026-002", font=font, fill="black")
    for i, row in enumerate(
        [
            ("Item", "Units", "Price", "Amount"),
            ("Adapter", "3", "12.50", "37.50"),
            ("Cable", "2", "5.00", "10.00"),
            ("Delivery", "1", "8.00", "8.00"),
            ("Total", "", "", "55.50"),
        ]
    ):
        for j, cell in enumerate(row):
            x, y = 40 + j * 265, 170 + i * 110
            draw.rectangle((x, y, x + 265, y + 110), outline="black", width=2)
            draw.text((x + 10, y + 20), cell, font=font, fill="black")
    invoice.save(folder / "invoice.pdf", resolution=125)
    return invoice


def media(folder):
    make_documents(folder)

    def file(cap, path, lang="en", **kwargs):
        return run(
            cap,
            lang,
            file_b64=base64.b64encode(path.read_bytes()).decode(),
            file_type=path.suffix[1:],
            **kwargs,
        )

    font = ImageFont.load_default(size=38)
    invoice_fixture(folder)
    for name in ("native", "scanned", "invoice"):
        r = file("analyze_document", folder / (name + ".pdf"))
        expected = (
            ["123.45", "MODEL POOL TEST"]
            if name != "invoice"
            else ["Adapter", "37.50", "10.00", "8.00", "55.50"]
        )
        if name == "invoice":
            cells = [value for table in r.get("cell_evidence", []) for row in table["rows"] for value in row]
            emit(fixture="invoice_grid", field_recall=sum(x in cells for x in expected) / len(expected))
        emit(
            fixture=name,
            tables=r.get("tables"),
            field_recall=sum(x in r.get("markdown", "") for x in expected) / len(expected),
        )
    r = file("ocr", folder / "ocr.png", "multilingual")
    emit(
        fixture="ocr",
        cer=distance(
            normalize("MODEL POOL TEST Documento de teste Total: 123.45 EUR"), normalize(r.get("text", ""))
        ),
    )
    for lang, text in [
        ("pt", "A reunião foi marcada para sexta feira às dez horas da manhã."),
        ("en", "Please send the invoice to the office before Friday morning."),
    ]:
        subprocess.run(["espeak-ng", "-v", lang, "-s", "140", "-w", folder / "speech.wav", text], check=True)
        r = file("transcribe", folder / "speech.wav", lang)
        emit(
            fixture="speech_" + lang,
            wer=distance(
                normalize(text).split(), normalize(" ".join(s["text"] for s in r.get("segments", []))).split()
            ),
        )
    for i, color in enumerate(("white", "navy", "yellow")):
        img = Image.new("RGB", (640, 360), color)
        ImageDraw.Draw(img).text(
            (60, 140), ["INVOICE", "DELIVERY", "TOTAL"][i], font=font, fill="white" if i == 1 else "black"
        )
        img.save(folder / f"slide{i}.png")
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-framerate",
            "1/2",
            "-i",
            folder / "slide%d.png",
            "-i",
            folder / "speech.wav",
            "-r",
            "8",
            "-t",
            "6",
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            folder / "slides.mp4",
        ],
        check=True,
    )
    r = file("analyze_video", folder / "slides.mp4", query="yellow background")
    emit(
        fixture="video",
        cuts=r.get("cuts"),
        detected=sum(any(abs(t - x) <= 0.3 for t in r.get("cuts", [])) for x in (2, 4)),
        rank=r.get("ranking"),
        ocr_hits=sum(bool(e.get("ocr")) for e in r.get("events", [])),
        segments=len(r.get("transcribed", [])),
        errors=r.get("errors"),
    )
    public = Path("artifacts/astronaut.png")
    if public.exists():
        import hashlib
        if hashlib.sha256(public.read_bytes()).hexdigest()!="88431cd9653ccd539741b555fb0a46b61558b301d4110412b5bc28b5e3ea6cb5":
            raise ValueError("Unexpected public fixture")
        r = file("detect_objects", public)
        emit(fixture="person", hit=any(obj["label"] == "person" for obj in r.get("objects", [])))
        scores = [
            file("embed_image", public, query=q).get("similarity")
            for q in ["an astronaut", "a blue car", "a dog"]
        ]
        emit(fixture="clip", similarities=scores)


def language():
    for lang, sentence, city in [
        ("pt", "Ana trabalha na Acme em Lisboa.", "Lisboa"),
        ("en", "Ana works at Acme in Lisbon.", "Lisbon"),
    ]:
        truth = {
            (sentence.index(x), sentence.index(x) + len(x), label)
            for x, label in zip(["Ana", "Acme", city], ["person", "organization", "location"])
        }
        r = run("extract_entities", lang, text=sentence, labels=["person", "organization", "location"])
        found = {(x["start"], x["end"], x["label"]) for x in r.get("entities", [])}
        hits = len(found & truth)
        emit(
            fixture="ner_" + lang,
            precision=hits / max(1, len(found)),
            recall=hits / len(truth),
            f1=2 * hits / (len(found) + len(truth)),
        )
        for label, claim in zip(
            ["entailment", "neutral", "contradiction"],
            [sentence, "Ana likes tea.", "Ana does not work at Acme."]
            if lang == "en"
            else [sentence, "Ana gosta de chá.", "Ana não trabalha na Acme."],
        ):
            r = run("verify_claim", lang, claim=claim, evidence=sentence)
            emit(fixture="nli_" + lang, expected=label, observed=r.get("relation"))
        q = "Where does Ana work?" if lang == "en" else "Onde trabalha a Ana?"
        passages = ["A entrega está atrasada.", sentence, "The train arrives at noon."]
        r = run("rerank", lang, query=q, passages=passages)
        emit(
            fixture="rerank_" + lang,
            rr=next((1 / i for i, x in enumerate(r.get("ranking", []), 1) if x["index"] == 1), 0),
        )
        r = run("classify", lang, text=sentence, labels=["employment", "sports", "weather"])
        emit(fixture="classify_" + lang, correct=r.get("labels", [{}])[0].get("label") == "employment")
        for text, expected in [
            (
                "Encontrar as entidades num contrato"
                if lang == "pt"
                else "Extract the named entities in this contract",
                "extract entities",
            ),
            ("Please help" if lang == "en" else "Ajuda", None),
        ]:
            r = run(
                "classify_intent",
                lang,
                text=text,
                labels=["extract entities", "classify text", "analyze a document"],
            )
            emit(
                fixture="intent_" + lang,
                expected=expected,
                selection=r.get("selection"),
                margin=r.get("margin"),
            )
    for cap, q, items in [
        (
            "embed",
            "Where can I reset my password?",
            ["How to return a package", "Alterar a palavra-passe nas definições", "O gato dorme"],
        ),
        (
            "embed_code",
            "add two integers",
            ["def square(x): return x*x", "fn add(a:i32,b:i32)->i32 {a+b}", "SELECT COUNT(*) FROM users"],
        ),
    ]:
        a = run(cap, texts=[q], embedding_role="query")
        b = run(cap, texts=items, embedding_role="passage")
        if a and b:
            assert a["representation_id"] == b["representation_id"]
            scores = [sum(x * y for x, y in zip(a["vectors"][0], v)) for v in b["vectors"]]
            emit(fixture=cap, rr=1 / (1 + sum(s > scores[1] for s in scores)), dim=a["dimension"])


def classical():
    for lang, code in [
        ("python", "import os\ndef value(x):\n    return x + unknown"),
        ("rust", "fn total(v: &[i32]) -> i32 { v.iter().sum() }"),
        ("sql", "SELECT c.id, SUM(amount) FROM customers c JOIN invoices i ON i.id=c.id GROUP BY c.id"),
        ("yaml", "key: [one, two]"),
        ("json", '{"id": 3}'),
    ]:
        r = run("inspect_code", code=code, code_language=lang)
        emit(
            fixture=lang,
            syntax_error=r.get("has_error"),
            tables=len(r.get("tables", [])),
            findings=len(r.get("ruff_diagnostics", [])),
        )
        if lang == "python":
            emit(fixture="ast", imports=len(run("inspect_python", code=code).get("imports", [])))
    emit(
        fixture="sympy", solution=run("solve_linear", matrix=[[2, 1], [1, -1]], values=[7, 2]).get("solution")
    )
    emit(fixture="z3", verdict=run("check_constraints", matrix=[[1], [-1]], values=[0, -1]).get("status"))
    emit(
        fixture="ortools",
        value=run("optimize_selection", weights=[2, 3, 4], values=[3, 5, 7], capacity=5).get("total_value"),
    )
    emit(fixture="bayes", mean=run("estimate_rate", values=[1, 0, 1, 1]).get("mean"))
    r = run("detect_anomalies", matrix=[[10 + i % 3] for i in range(60)] + [[100]])
    emit(fixture="anomaly", hit=60 in r.get("anomalies", []), flags=len(r.get("anomalies", [])))
    for n in (28, 280):
        series = [10, 20, 19, 30, 11, 45, 2] * (n // 7 + 1)
        r = run("forecast", values=series[:-7], period=7, horizon=7)
        if r:
            emit(
                fixture="seasonal",
                n=n,
                mae=sum(abs(x - y) for x, y in zip(r["forecast"], series[-7:])) / 7,
                **r,
            )


if __name__ == "__main__":
    import sys

    emit(host=platform.machine(), ram=psutil.virtual_memory().total, gpu=gpu(), **doctor())
    for m in catalog():
        v = verify_artifacts(m["id"])
        if v["status"]!="ok":
            raise RuntimeError("Artifact integrity check failed")
        emit(
            model=m["id"],
            revision=v["revision"],
            integrity=v["status"],
            bytes=sum((root() / "models" / m["id"] / "snapshot" / f).stat().st_size for f in m["files"]),
        )
    if "media" in sys.argv or len(sys.argv) == 1:
        with tempfile.TemporaryDirectory() as tmp:
            media(Path(tmp))
    if "language" in sys.argv or len(sys.argv) == 1:
        language()
    if "classical" in sys.argv or len(sys.argv) == 1:
        classical()
