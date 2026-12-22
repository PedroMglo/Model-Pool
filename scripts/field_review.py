"""End-to-end operational reviews. No prompt, user input, filename or grant in reports."""

import argparse
import ast
import asyncio
import csv
import itertools
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from model_pool_mcp.references import grant, revoke

ROOT = Path(__file__).resolve().parents[1]
PILOT = json.loads((ROOT / "docs/pilot.json").read_text())


class Review:
    def __init__(self, session, folder):
        self.session = session
        self.folder = folder
        self.records = []
        self.metrics = {}

    async def ask(self, name, instruction, path=None, **inputs):
        if os.getenv("FIELD_PROGRESS"):
            print(name, flush=True, file=sys.stderr)
        token = grant(path, 600)["file_ref"] if path else None
        try:
            response = await asyncio.wait_for(
                self.session.call_tool(
                    "ask",
                    {
                        "instruction": instruction,
                        "inputs": inputs,
                        "file_ref": token,
                        "presentation": "diagnostic",
                    },
                ),
                timeout=450,
            )
            if response.isError:
                raise RuntimeError(f"MCP failure in {name}")
            out = response.structuredContent
            if token and (token in str(out) or str(path) in str(out)):
                raise RuntimeError("Reference metadata leaked")
            trace = out["execution"]
            if trace["generative_calls"] or not out.get("answer"):
                raise RuntimeError("Missing answer or unexpected generation")
            row = {
                "case": name,
                "status": out["status"],
                "steps": trace["steps"],
                "loads": trace["models_loaded"],
                "elapsed_ms": trace.get("elapsed_ms"),
                "peak_kib": trace.get("peak_tree_rss_kib"),
                "issues": [x["code"] for x in out.get("issues", [])],
                "passed": False,
            }
            self.records.append(row)
            return out.get("result", {}), row
        finally:
            if token:
                revoke(token)

    def report(self):
        latencies = sorted(
            r["elapsed_ms"] for r in self.records if r["elapsed_ms"] is not None
        )
        if latencies:
            self.metrics["execution"] = {
                "p50_ms": statistics.median(latencies),
                "p95_ms": latencies[math.ceil(0.95 * len(latencies)) - 1],
                "max_kib": max(r["peak_kib"] or 0 for r in self.records),
                "ok": sum(r["status"] == "ok" for r in self.records),
                "generations": 0,
            }
        failed = [r["case"] for r in self.records if not r["passed"]]
        print(
            json.dumps(
                {
                    "cases": len(self.records),
                    "failed": failed,
                    "metrics": self.metrics,
                    "runs": self.records,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        return bool(failed)


async def retrieval(review):
    # Evidence is checked against the original document, independent of the model.
    topics = [
        (
            "full-profile",
            "How can I estimate the total free space needed for a first install, including temporary copies?",
            "twice the pending",
        ),
        (
            "full-profile",
            "Como confirmar se o disco externo está montado antes de usar um diretório de modelos?",
            "findmnt",
        ),
        (
            "full-profile",
            "What prevents a partial artifact from becoming an installed revision?",
            "incomplete manifest",
        ),
        (
            "operations",
            "Qual o limite de fotogramas descodificados e quantos são analisados em detalhe por vídeo?",
            "18,000",
        ),
        (
            "operations",
            "What happens to successful work if a later request hits its memory limit?",
            "Resource failures",
        ),
        (
            "operations",
            "Que pressupostos são necessários para estimar a taxa de sucesso a partir de ensaios binários?",
            "constant-rate",
        ),
        (
            "operations",
            "Which evidence does the verifier use when multiple passages are available and no direct evidence is provided?",
            "passage index",
        ),
        (
            "daily",
            "Como impedir que outra pessoa substitua o ficheiro autorizado durante uma leitura?",
            "Identity and grant",
        ),
        (
            "daily",
            "How can I raise the acceptance threshold for one language without changing every task?",
            "MODEL_POOL_MIN_VERIFY_CLAIM_PT",
        ),
        (
            "daily",
            "Which parts of a large invoice can be recovered when the PDF has no text layer?",
            "empty layers",
        ),
        (
            "evaluation",
            "How should I interpret worker memory numbers when several processes share pages?",
            "double count",
        ),
        (
            "evaluation",
            "Qual foi o erro do reconhecimento de voz portuguesa comparado com a inglesa?",
            "5/12",
        ),
    ]
    ranks = []
    for i, (doc, question, anchor) in enumerate(topics):
        path = ROOT / "docs" / (doc + ".md")
        lines = path.read_text().splitlines()
        assert any(anchor in line for line in lines), anchor
        prompt = f'Para a revisão operacional, procura passagens semanticamente semelhantes a "{question}" e conta as palavras, sem extrair entidades.'
        if question.startswith(("How", "What", "Which")):
            prompt = f'For the deployment review, find semantically similar passages for "{question}" and count words. Do not classify the document.'
        result, row = await review.ask(f"support-{i + 1}", prompt, path)
        hits = result.get("semantic", {}).get("ranking", [])
        rank = next((k for k, x in enumerate(hits, 1) if anchor in x["text"]), None)
        ranks.append(rank)
        row["rank"] = rank
        row["passed"] = bool(
            row["status"] == "ok"
            and row["loads"] <= 2
            and rank
            and rank <= 3
            and result["count"]["words"] == len(path.read_text().split())
            and all(lines[x["line"] - 1] == x["text"] for x in hits)
        )
    review.metrics["retrieval"] = {
        "mrr": statistics.mean(1 / r if r else 0 for r in ranks),
        "recall_at_1": ranks.count(1) / len(ranks),
        "recall_at_3": sum(1 for r in ranks if r and r <= 3) / len(ranks),
    }


def csv_file(path, records):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    return path


async def operations(review):
    observations = [x for x in PILOT["observations"] if "elapsed_ms" in x]
    records = [
        {
            "job": i,
            "operation": x["capability"],
            "language": x["language"],
            "elapsed_ms": x["elapsed_ms"],
            "peak_kib": x["peak_tree_rss_kib"],
            "worker_kib": x["peak_worker_rss_kib"],
        }
        for i, x in enumerate(observations, 1)
    ]
    path = csv_file(review.folder / "measurements.csv", records)
    threshold = statistics.median(r["elapsed_ms"] for r in records)
    subset = [r for r in records if r["elapsed_ms"] >= threshold]
    q = f"Filtra elapsed_ms>={threshold}, agrupa por language e calcula a média, o máximo e o percentil 95 de peak_kib. Não mostres as linhas originais."
    r, t = await review.ask("ram-by-language", q, path)

    def grouped(r):
        groups = r.get("groups", {})
        if not groups or set(groups) != {x["language"] for x in subset} or "rows" in r:
            return False
        for lang, d in groups.items():
            nums = [x["peak_kib"] for x in subset if x["language"] == lang]
            if not (
                math.isclose(d["mean"], sum(nums) / len(nums))
                and d["max"] == max(nums)
                and d.get("p95") == sorted(nums)[math.ceil(0.95 * len(nums)) - 1]
            ):
                return False
        return True

    t["passed"] = t["status"] == "ok" and grouped(r)
    q = 'For the release report, filter language="en" and elapsed_ms>500, sort by peak_kib descending and return only the top 5 rows. Do not forecast.'
    r, t = await review.ask("slow-jobs", q, path)
    en = [x for x in records if x["language"] == "en" and x["elapsed_ms"] > 500]
    expected = sorted(en, key=lambda x: -x["peak_kib"])[:5]
    t["passed"] = (
        t["status"] == "ok"
        and r.get("records") == [x["job"] for x in expected]
        and [int(x["job"]) for x in r.get("rows", [])] == r["records"]
    )
    q = "Preciso do p50 e do p95 de elapsed_ms para language=pt. Sem devolver registos individuais, sem previsões nem modelos."
    r, t = await review.ask("latency-slo", q, path)
    values = sorted(x["elapsed_ms"] for x in records if x["language"] == "pt")
    t["passed"] = (
        t["status"] == "ok"
        and r.get("median") == statistics.median(values)
        and r.get("p95") == values[-1]
        and "rows" not in r
    )
    q = "Calculate the average of missing_io_ms for language=en without showing rows. I need a storage budget."
    r, t = await review.ask("missing-measurement", q, path)
    t["passed"] = t["status"] == "clarify" and not r
    q = "Calculate the mean of elapsed_ms for language=pt or language=en without returning rows."
    r, t = await review.ask("ambiguous-filter", q, path)
    t["passed"] = t["status"] == "clarify" and not r
    q = "Qual é a média de elapsed_ms? Não filtres por language=pt nem ordenes por peak_kib e não devolvas registos."
    r, t = await review.ask("excluded-predicate", q, path)
    t["passed"] = (
        t["status"] == "ok"
        and r.get("count") == len(records)
        and math.isclose(r["mean"], statistics.mean(x["elapsed_ms"] for x in records))
    )
    q = "Filter elapsed_ms>0 and calculate the median of peak_kib without returning individual rows or using models."
    r, t = await review.ask("aggregate-privacy", q, path)
    t["passed"] = (
        t["status"] == "ok"
        and "rows" not in r
        and r.get("median") == statistics.median(x["peak_kib"] for x in records)
    )
    q = "Para levar a reunião, mostra a soma e a média de elapsed_ms apenas para language=en e identifica anomalias sem listar as linhas."
    r, t = await review.ask("tail-risk", q, path)
    nums = [x["elapsed_ms"] for x in records if x["language"] == "en"]
    lo, _, hi = statistics.quantiles(nums, method="inclusive")
    outliers = [
        x["job"]
        for x in records
        if x["language"] == "en"
        and not lo - 1.5 * (hi - lo) <= x["elapsed_ms"] <= hi + 1.5 * (hi - lo)
    ]
    t["passed"] = (
        t["status"] == "ok"
        and r.get("stats", {}).get("sum") == sum(nums)
        and "rows" not in r
        and [x["record"] for x in r["anomalies"]["anomalies"]] == outliers
    )
    q = "Estimate how long the next 8 jobs take. Forecast the next 8 values of elapsed_ms and report the mean without sorting the rows."
    r, t = await review.ask("chronology", q, path)
    t["passed"] = (
        t["status"] == "ok"
        and len(r.get("forecast", {}).get("forecast", [])) == 8
        and r["stats"]["count"] == len(records)
    )
    q = "Para a reunião de planeamento, filtra language=pt e calcula a média de elapsed_ms sem mostrar as linhas originais."
    r, t = await review.ask("aggregate-privacy-pt", q, path)
    t["passed"] = (
        t["status"] == "ok"
        and "rows" not in r
        and r.get("mean") == statistics.mean(values)
    )
    q = "Sort by peak_kib descending, give the mean of elapsed_ms and forecast its next 6 values from the original history."
    r, t = await review.ask("conflicting-order", q, path)
    t["passed"] = (
        t["status"] == "partial"
        and t["issues"] == ["chronology"]
        and "forecast" not in r
        and r["stats"]["count"] == len(records)
    )
    # The last commit in this checkout is the reference for a static surface audit.
    code_path = "src/model_pool_mcp/server.py"
    previous = await asyncio.to_thread(
        subprocess.check_output,
        ["git", "show", "HEAD:" + code_path],
        cwd=ROOT,
        text=True,
    )
    current = (ROOT / code_path).read_text()

    def surface(text):
        names = set()
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(node.name)
            elif isinstance(node, ast.Import):
                names.update(item.name for item in node.names)
            elif isinstance(node, ast.ImportFrom):
                names.add("." * node.level + (node.module or ""))
        return names

    before, after = surface(previous), surface(current)
    r, t = await review.ask(
        "release-api",
        'Compare the functions and imports for the release notes and find occurrences of "mcp.tool" without executing the application.',
        code=previous,
        text=current,
        code_language="python",
    )
    t["passed"] = (
        t["status"] == "ok"
        and r["compare"]["added"] == sorted(after - before)
        and r["compare"]["removed"] == sorted(before - after)
        and r["compare"]["unchanged"] == len(after & before)
        and r["literal"]["count"] == previous.count("mcp.tool")
    )
    assert all(
        t["loads"] == 0
        for t in review.records
        if t["case"] in ("ram-by-language", "aggregate-privacy", "release-api")
    )


async def history(review):
    # Shipped in the installed SciPy distribution. No network or private input.
    import scipy

    source = Path(scipy.__file__).parent / "signal/tests/data/GLB.Ts+dSST.csv"
    series = []
    for row in csv.DictReader(source.read_text().splitlines()[1:]):
        if row["J-D"] != "***":
            series.append({"year": int(row["Year"]), "annual": float(row["J-D"])})
    assert len(series) >= 120 and all(
        b["year"] == a["year"] + 1 for a, b in itertools.pairwise(series)
    )
    errors = []
    baseline = []
    for horizon in (3, 7):
        for stop in range(len(series) - 4 * horizon, len(series), horizon):
            train = series[:stop]
            target = series[stop : stop + horizon]
            path = csv_file(review.folder / "history.csv", train)
            q = f"Para a revisão da série anual, prevê os próximos {horizon} valores de annual, calcula a média de annual e identifica anomalias sem ordenar nem listar as linhas."
            r, t = await review.ask(
                "holdout-" + str(horizon) + "-" + str(stop), q, path
            )
            values = r.get("forecast", {}).get("forecast", [])
            t["passed"] = (
                t["status"] == "ok"
                and len(values) == horizon
                and r["stats"]["count"] == stop
                and r["anomalies"]["count"] == stop
                and t["loads"] == 0
                and "rows" not in r
            )
            if t["passed"]:
                errors.extend(abs(y["annual"] - v) for y, v in zip(target, values))
                baseline.extend(abs(y["annual"] - train[-1]["annual"]) for y in target)
    review.metrics["forecast"] = {
        "n": len(errors),
        "mae": statistics.mean(errors) if errors else None,
        "last_mae": statistics.mean(baseline) if baseline else None,
    }
    # Same source, different frequency. Reserve the final six complete years.
    months = [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ]
    monthly = [
        float(row[m])
        for row in csv.DictReader(source.read_text().splitlines()[1:])
        if row["J-D"] != "***"
        for m in months
    ][-720:]
    errors, last, seasonal = [], [], []
    for stop in range(len(monthly) - 72, len(monthly), 12):
        train = [
            {"month_index": i, "temperature": v} for i, v in enumerate(monthly[:stop])
        ]
        q = "Forecast the next 12 values of temperature, report its median and identify outliers without sorting or returning rows."
        r, t = await review.ask(
            f"monthly-{stop}",
            q,
            csv_file(review.folder / "monthly.csv", train),
            period=12,
        )
        model = r.get("forecast", {})
        predictions = model.get("forecast", [])
        t["passed"] = (
            t["status"] == "ok"
            and len(predictions) == 12
            and model.get("validation_horizon") == 12
            and "seasonal_naive" in model["validation_mae"]
            and r["stats"]["median"] == statistics.median(monthly[:stop])
            and r["anomalies"]["count"] == stop
            and "rows" not in r
            and t["loads"] == 0
        )
        if t["passed"]:
            for i, v in enumerate(predictions, stop):
                errors.append(abs(monthly[i] - v))
                last.append(abs(monthly[i] - monthly[stop - 1]))
                seasonal.append(abs(monthly[i] - monthly[i - 12]))
    if errors:
        review.metrics["monthly"] = {
            "n": len(errors),
            "mae": statistics.mean(errors),
            "last_mae": statistics.mean(last),
            "seasonal_mae": statistics.mean(seasonal),
        }
    # A missing annual observation cannot silently turn 'year' into the target.
    series[len(series) // 2]["annual"] = "***"
    r, t = await review.ask(
        "missing-observation",
        "Forecast the next 5 values of annual and give the average of annual without returning records.",
        csv_file(review.folder / "gaps.csv", series),
    )
    t["passed"] = t["status"] in ("clarify", "abstain") and not r


def pdf_report(path, pages):
    """Write simple text streams so the reference ledger is independent of PDFium."""
    items = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    kids = []
    for lines in pages:
        page = len(items) + 1
        kids.append(f"{page} 0 R")
        items.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {page + 1} 0 R >>".encode()
        )
        commands = ["BT /F1 12 Tf 42 752 Td 22 TL"]
        for line in lines:
            commands.append("<" + line.encode("latin-1").hex() + "> Tj T*")
        payload = ("\n".join(commands) + "\nET").encode()
        items.append(
            f"<< /Length {len(payload)} >>\nstream\n".encode()
            + payload
            + b"\nendstream"
        )
    items[1] = (
        f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode()
    )
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, item in enumerate(items, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{n} 0 obj\n".encode() + item + b"\nendobj\n")
    start = len(pdf)
    pdf.extend(f"xref\n0 {len(items) + 1}\n0000000000 65535 f \n".encode())
    for x in offsets:
        pdf.extend(f"{x:010d} 00000 n \n".encode())
    pdf.extend(
        f"trailer\n<< /Size {len(items) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    )
    path.write_bytes(pdf)


def ledger(pt):
    # Simulation only. Bill actual artifact MiB and observed worker times at
    # hypothetical rates. The oracle computes with integer cents throughout.
    records = PILOT["artifacts"]
    lines = []
    net = 0
    for x in records:
        units = (x["bytes"] + 1048575) // 1048576
        net += units * 27
        lines.append(f"{x['model']}   {units} MiB   {units * 27 / 100:.2f} EUR")
    for lang in ("pt", "en", "multilingual"):
        ms = sum(
            r["elapsed_ms"] for r in PILOT["observations"] if r.get("language") == lang
        )
        net += ms // 10
        lines.append(f"CPU {lang}   {ms} ms   {ms // 10 / 100:.2f} EUR")
    rebate = net // 12
    tax = ((net - rebate) * 23 + 50) // 100
    gross = net - rebate + tax
    paid = gross // 4

    def money(cents):
        s = f"{cents / 100:,.2f}"
        return (s.translate(str.maketrans(",.", ".,")) if pt else s) + " EUR"

    heading = "Fatura: PT-2026-318" if pt else "Invoice: EN-2026-421"
    totals = [
        heading,
        "Centro: Model Pool MCP",
        "Subtotal: " + money(net),
        ("Desconto: " if pt else "Discount: ") + money(rebate),
        ("IVA (23%): " if pt else "VAT (23%): ") + money(tax),
        ("Total com IVA: " if pt else "Grand total: ") + money(gross),
        ("Adiantamento: " if pt else "Amount paid: ") + money(paid),
        ("Total a pagar: " if pt else "Amount due: ") + money(gross - paid),
    ]
    return [heading, "SIMULATION / DEMO", *lines], totals, gross, paid, money


async def invoices(review):
    for pt in (True, False):
        details, totals, gross, paid, money = ledger(pt)
        q = (
            'Para fechar o mês, confirma o total da fatura e o valor a pagar após o adiantamento, extrai os campos e procura "CPU" sem OCR.'
            if pt
            else 'For the closing report, reconcile the invoice total and amount due after payment. Extract fields and search for "CPU" without OCR.'
        )
        for name in (
            "balanced",
            "one-cent",
            "mixed",
            "two-bills",
            "missing-tax",
            "duplicate-payment",
            "malformed",
        ):
            pages = [details, totals.copy()]
            if name == "one-cent":
                pages[1][-1] = totals[-1].split(":")[0] + ": " + money(gross - paid + 1)
            if name == "mixed":
                pages[1][-2] = totals[-2].replace("EUR", "USD")
            if name == "two-bills":
                pages.append([totals[0] + "-B", *totals[1:]])
            if name == "missing-tax":
                pages[1].pop(4)
            if name == "duplicate-payment":
                pages[1].append(totals[-2])
            if name == "malformed":
                pages[1][-1] = totals[-1].replace(" EUR", "0 EUR")
            path = review.folder / f"{name}.pdf"
            pdf_report(path, pages)
            r, t = await review.ask(("pt-" if pt else "en-") + name, q, path)
            amount = r.get("invoice", {})
            evidence = r.get("literal", {}).get("matches", [])
            intact = (
                t["loads"] == 0
                and len(evidence) == 3
                and all(h["page"] == 1 for h in evidence)
                and t["steps"].count("read_page") == len(pages)
            )
            if name == "balanced":
                t["passed"] = (
                    intact
                    and t["status"] == "ok"
                    and amount.get("arithmetic_checked")
                    and amount["total"] == f"{gross / 100:.2f}"
                    and amount.get("amount_due") == f"{(gross - paid) / 100:.2f}"
                    and amount["evidence"]["total"]["page"] == 2
                )
            elif name == "missing-tax":
                t["passed"] = (
                    intact
                    and t["status"] == "partial"
                    and t["issues"] == ["arithmetic_unverified"]
                    and bool(amount)
                    and not amount["arithmetic_checked"]
                )
            else:
                code = {
                    "one-cent": "balance_mismatch",
                    "mixed": "currency_mismatch",
                    "two-bills": "multiple_invoices",
                    "duplicate-payment": "duplicate_adjustment",
                    "malformed": "invalid_amount",
                }[name]
                t["passed"] = (
                    intact
                    and t["status"] == "partial"
                    and not amount
                    and t["issues"] == [code]
                )
        if review.scans:
            from PIL import Image, ImageDraw, ImageFont

            image = Image.new("RGB", (1620, 2100), "white")
            draw = ImageDraw.Draw(image)
            font = ImageFont.load_default(size=44)
            for i, line in enumerate(details + totals[1:]):
                draw.text((95, 90 + 80 * i), line, fill="black", font=font)
            path = review.folder / "billed.pdf"
            image.save(path, resolution=160)
            r, t = await review.ask(
                "scan-" + ("pt" if pt else "en"),
                q.split(" sem OCR")[0].split(" without OCR")[0],
                path,
            )
            amount = r.get("invoice", {})
            t["passed"] = bool(
                t["loads"] == 1
                and t["status"] == "ok"
                and amount.get("arithmetic_checked")
                and amount["total"] == f"{gross / 100:.2f}"
                and amount.get("amount_due") == f"{(gross - paid) / 100:.2f}"
            )


def recording(folder, lang):
    from PIL import Image, ImageDraw, ImageFont

    records = sorted(
        [x for x in PILOT["observations"] if "elapsed_ms" in x],
        key=lambda x: -x["elapsed_ms"],
    )
    jobs = list({x["capability"] for x in records})
    jobs = sorted(
        jobs,
        key=lambda key: next(
            i for i, x in enumerate(records) if x["capability"] == key
        ),
    )[:7]
    headings = [
        "Capacity",
        "Memory",
        "Latency",
        "Review",
        "Service",
        "Storage",
        "Delivery",
    ]
    narration = (
        "Na nossa reunião de hoje vamos rever os resultados da última semana. A equipa mediu o tempo de resposta de cada serviço e o consumo de memória durante o processamento. Antes de aprovar a nova versão precisamos de verificar os pedidos mais lentos. Os documentos devem ficar no computador local. A equipa de suporte vai preparar o relatório para a próxima reunião."
        if lang == "pt"
        else "At our meeting today we will review the results of the last week. The team measured the response time of each service and the amount of memory used during processing. Before we approve the new release we need to review the slowest requests. The documents must stay on the local computer. The support team will prepare the report for the next meeting."
    )
    slides = []
    for i, job in enumerate(jobs):
        record = next(x for x in records if x["capability"] == job)
        lines = [
            headings[i] + " report",
            job.replace("_", " ").title(),
            f"Peak memory   {record['peak_tree_rss_kib']} KiB",
            f"Elapsed time   {record['elapsed_ms']} ms",
        ]
        slides.append("\n".join(lines))
        colors = ["#10203b", "white"]
        img = Image.new("RGB", (1024, 576), colors[i % 2])
        draw = ImageDraw.Draw(img)
        for k, line in enumerate(lines):
            draw.text(
                (72, 70 + k * 110),
                line,
                fill=colors[1 - i % 2],
                font=ImageFont.load_default(size=48 if k == 0 else 40),
            )
        img.save(folder / f"slide{i}.png")
    track = folder / f"{lang}.wav"
    path = folder / f"{lang}.mp4"
    subprocess.run(
        ["espeak-ng", "-v", lang, "-s", "140", "-w", track, narration], check=True
    )
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-framerate",
            "1/6",
            "-i",
            folder / "slide%d.png",
            "-i",
            track,
            "-r",
            "8",
            "-t",
            str(6 * len(slides)),
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            path,
        ],
        check=True,
    )
    return path, slides, narration


async def briefing(review):
    from qualify import distance, normalize

    for lang in ("pt", "en"):
        path, slides, narration = await asyncio.to_thread(
            recording, review.folder, lang
        )
        seconds = 6 * len(slides)
        expected = list(range(6, seconds, 6))

        def timing(r, expected=expected, seconds=seconds):
            cuts = r.get("cuts", {}).get("cuts", [])
            return (
                abs(r.get("duration", {}).get("duration_seconds", 0) - seconds) < 0.2
                and len(cuts) == len(expected)
                and all(abs(x - y) <= 0.30 for x, y in zip(cuts, expected))
            )

        q = (
            "Para editar o vídeo, mede a duração, deteta as mudanças de cena e extrai fotogramas sem OCR nem transcrição nem modelos."
            if lang == "pt"
            else "For the editor, give the duration, scene changes and sample frames without models, OCR or transcription."
        )
        r, t = await review.ask("editing-" + lang, q, path)
        frames = r.get("frames", {}).get("events", [])
        t["passed"] = (
            timing(r)
            and t["status"] == "ok"
            and t["loads"] == 0
            and {int(e["at"] // 6) for e in frames} == set(range(len(slides)))
            and all(e["jpeg_b64"].startswith("/9j/") for e in frames)
        )
        q = (
            "Para indexar a gravação, mede a duração, deteta as mudanças de cena, recupera o texto no ecrã e transcreve a narração em português sem detetar objetos."
            if lang == "pt"
            else "For the meeting archive, measure duration, detect scene changes, read the on-screen text and transcribe the English narration. Do not detect objects."
        )
        r, t = await review.ask("index-" + lang, q, path)
        events = r.get("ocr", {}).get("events", [])
        segments = r.get("transcribe", {}).get("segments", [])
        cer = [
            distance(normalize(slides[int(e["at"] // 6)]), normalize(e["ocr"]))
            for e in events
        ]
        wer = distance(
            normalize(narration).split(),
            normalize(" ".join(s["text"] for s in segments)).split(),
        )
        aligned = all(
            e["speech_indices"]
            == [j for j, s in enumerate(segments) if s["start"] <= e["at"] < s["end"]]
            for e in events
        )
        seen = {int(e["at"] // 6) for e in events}
        review.metrics["briefing_" + lang] = {
            "mean_event_cer": statistics.mean(cer) if cer else None,
            "wer": wer,
            "slides_seen": len(seen),
            "expected_cuts": len(expected),
            "cuts": r.get("cuts", {}).get("cuts", []),
            "aligned_samples": sum(bool(e["speech_indices"]) for e in events),
        }
        t["passed"] = bool(
            timing(r)
            and t["status"] == "ok"
            and t["loads"] == 2
            and aligned
            and any(e["speech_indices"] for e in events)
            and len(seen) == len(slides)
            and statistics.mean(cer) < 0.10
            and wer < 0.35
            and t["steps"].count("analyze_video") == 1
        )
        q = (
            'Para montar o resumo localiza "Storage" no ecrã e indica a duração sem transcrever nem identificar objetos.'
            if lang == "pt"
            else 'For the editor, find "Memory" on screen and give the duration without transcription or object detection.'
        )
        target = "Storage" if lang == "pt" else "Memory"
        r, t = await review.ask("locate-" + lang, q, path)
        hits = r.get("literal", {}).get("matches", [])
        t["passed"] = bool(
            t["status"] == "ok"
            and t["loads"] == 1
            and hits
            and set(r) == {"duration", "literal"}
            and all(
                target in e["excerpt"]
                and target in slides[int(e["at"] // 6)].splitlines()[0]
                for e in hits
            )
        )

        q = (
            'Pesquisa "equipa" na transcrição da narração em português e indica a duração sem OCR nem objetos.'
            if lang == "pt"
            else 'Find "team" in the transcript of the English narration and give the duration without OCR or object detection.'
        )
        r, t = await review.ask("spoken-" + lang, q, path)
        hits = r.get("literal", {}).get("matches", [])
        target = "equipa" if lang == "pt" else "team"
        suggestions = r.get("literal", {}).get("suggestions", [])
        review.metrics["spoken_" + lang] = {
            "exact": len(hits),
            "variants": len(suggestions),
            "review_points": [s["at"] for s in suggestions],
        }
        t["passed"] = bool(
            t["status"] == "ok"
            and t["loads"] == 1
            and set(r) == {"duration", "literal"}
            and hits
            and all(target in e["excerpt"] and 0 <= e["at"] < seconds for e in hits)
        )
        q = 'For the release notes find "support" in this video and report the duration. Do not run any models.'
        r, t = await review.ask("uncertain-track-" + lang, q, path)
        t["passed"] = (
            t["status"] == "partial"
            and t["loads"] == 0
            and t["issues"] == ["track"]
            and abs(r["duration_seconds"] - seconds) < 0.2
        )


async def concurrency(review):
    """Simulate a revoked archive job while an editor requests the same pool."""
    from model_pool_mcp.service import PoolError, execution_slot

    # Isolate the editor's files from any earlier briefing in the same process.
    folder = Path(tempfile.mkdtemp(dir=review.folder))
    path, slides, _ = await asyncio.to_thread(recording, folder, "en")
    token = grant(path, 300)["file_ref"]
    query = "Prepare the meeting archive. Transcribe the English narration, read the on-screen text and detect scene changes without identifying objects."
    job = asyncio.create_task(
        review.session.call_tool("ask", {"instruction": query, "file_ref": token})
    )
    try:
        for _ in range(150):
            await asyncio.sleep(0.04)
            try:
                with execution_slot():
                    continue
            except PoolError as exc:
                if exc.code != "busy":
                    raise
                break
        else:
            raise RuntimeError("Archive job never obtained an execution slot")
        prompt = "For the editor, measure the duration and identify scene changes without OCR or transcription."
        preview = await review.session.call_tool(
            "ask", {"instruction": prompt, "file_ref": token, "preview": True}
        )
        info = preview.structuredContent
        preview_ok = (
            info["status"] == "preview"
            and info["execution"]["models_loaded"] == 0
            and set(info["plan"]["steps"]) == {"duration", "cuts"}
        )
        r, t = await review.ask("concurrent-editor", prompt, path)
        t["passed"] = (
            preview_ok
            and t["status"] == "error"
            and t["issues"] == ["busy"]
            and not t["steps"]
            and not r
        )
    finally:
        revoke(token)
    response = (await job).structuredContent
    protected = (
        response["status"] == "error"
        and response["issues"] == [{"code": "invalid_reference"}]
        and "result" not in response
        and token not in str(response)
        and str(path) not in str(response)
    )
    review.metrics["concurrency"] = {
        "preview_available": preview_ok,
        "withheld_revoked_result": protected,
    }
    r, t = await review.ask("editor-recovery", prompt, path)
    t["passed"] = (
        protected
        and t["status"] == "ok"
        and t["loads"] == 0
        and abs(r["duration"]["duration_seconds"] - len(slides) * 6) < 0.2
        and len(r["cuts"]["cuts"]) == len(slides) - 1
    )


async def monthly(review):
    """End-to-end spot check across the M3 holdout with no technical parameters."""
    from monthly_review import score, series

    values = []
    for i, (name, train, actual) in enumerate(series("test")):
        if i % 48:
            continue
        path = csv_file(
            review.folder / "business.csv",
            [{"sequence": n, "volume": v} for n, v in enumerate(train, 1)],
        )
        q = (
            "Para planear capacidade com a série mensal, prevê os próximos 18 meses de volume, calcula a mediana de volume e identifica anomalias sem ordenar nem listar as linhas."
            if len(values) % 2
            else "For the monthly capacity plan forecast the next 18 months of volume, report the median of volume and identify outliers without sorting or returning rows."
        )
        r, t = await review.ask("m3-" + name, q, path)
        model = r.get("forecast", {})
        pred = model.get("forecast", [])
        t["passed"] = (
            t["status"] == "ok"
            and t["loads"] == 0
            and set(r) == {"stats", "anomalies", "forecast"}
            and len(pred) == 18
            and model.get("period") == 12
            and model["method"] in model["validation_mae"]
            and math.isclose(sum(model["weights"].values()), 1)
            and r["stats"]["median"] == statistics.median(train)
            and r["anomalies"]["count"] == len(train)
            and all(math.isfinite(x) for x in pred)
        )
        if t["passed"]:
            values.append(score(actual, pred))
    review.metrics["m3"] = {
        "series": len(values),
        "smape": statistics.mean(values) if values else None,
    }


async def speech_search(review):
    """Review ASR alternatives from a full editorial brief without changing exact counts."""
    folder = Path(tempfile.mkdtemp(dir=review.folder))
    path, _, narration = await asyncio.to_thread(recording, folder, "pt")
    assert narration.count("equipa") == 2
    for ext, media in (("video", path), ("audio", folder / "pt.wav")):
        q = 'Para preparar a ata, transcreve a narração em português, confirma a duração e procura "equipa" na transcrição sem OCR nem objetos.'
        r, t = await review.ask("editing-variants-" + ext, q, media)
        segments = r["transcribe"]["segments"]
        actual = r["literal"]
        exact = sum(x["text"].count("equipa") for x in segments)
        variants = actual.get("suggestions", [])
        times = [s["at"] for s in variants]
        t["passed"] = bool(
            t["status"] == "ok"
            and t["loads"] == 1
            and actual["count"] == exact
            and len(actual["matches"]) == exact
            and (
                (exact > 0 and not variants)
                or (
                    not exact
                    and variants
                    and all(
                        h["recognized"] == "equipe"
                        and any(
                            x["start"] == h["at"] and h["recognized"] in x["text"]
                            for x in segments
                        )
                        for h in variants
                    )
                )
            )
        )
        review.metrics[ext + "_review"] = {"exact": exact, "variant_times": times}
        q = 'Procura literalmente "equipa" na transcrição da narração em português e confirma a duração sem OCR nem objetos.'
        r, t = await review.ask("editing-strict-" + ext, q, media)
        t["passed"] = bool(
            t["status"] == "ok"
            and t["loads"] == 1
            and set(r) == {"literal", "duration"}
            and r["literal"]["count"] == exact
            and "suggestions" not in r["literal"]
        )


SUITES = {
    "speech-search": speech_search,
    "monthly": monthly,
    "concurrency": concurrency,
    "briefing": briefing,
    "invoices": invoices,
    "history": history,
    "operations": operations,
    "retrieval": retrieval,
}


async def main(suites, scans):
    with tempfile.TemporaryDirectory() as tmp, open(os.devnull, "w") as err:  # noqa: ASYNC230
        os.environ["XDG_RUNTIME_DIR"] = tmp
        cfg = StdioServerParameters(
            command=sys.executable,
            args=["-m", "model_pool_mcp.server"],
            env=dict(os.environ),
        )
        async with (
            stdio_client(cfg, errlog=err) as pipes,
            ClientSession(*pipes) as session,
        ):
            await session.initialize()
            review = Review(session, Path(tmp))
            review.scans = scans
            for suite in suites:
                await SUITES[suite](review)
            return review.report()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scans", action="store_true")
    parser.add_argument("suites", nargs="+", choices=SUITES)
    args = parser.parse_args()
    sys.exit(asyncio.run(main(args.suites, args.scans)))
