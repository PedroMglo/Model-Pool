"""Audit the checkout and recorded performance over the installed MCP transport.

The split is by source, not random prompt variants. Keep the two reports separate.
No private corpus is used. Only aggregate measurements and public case IDs leave.
"""

import argparse
import ast
import asyncio
import csv
import hashlib
import json
import math
import os
import re
import statistics
import sys
import tempfile
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke

ROOT = Path(__file__).resolve().parents[1]


def tasks(final, folder):
    sources = (
        [ROOT / "tests", ROOT / "scripts"] if final else [ROOT / "src/model_pool_mcp"]
    )
    for path in sorted(p for base in sources for p in base.glob("*.py")):
        text = path.read_text()
        nodes = list(ast.walk(ast.parse(text)))
        symbols = {
            (x.name, x.lineno)
            for x in nodes
            if isinstance(x, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
        }
        imports = sum(
            len(x.names) if isinstance(x, ast.Import) else 1
            for x in nodes
            if isinstance(x, (ast.Import, ast.ImportFrom))
        )
        refs = [
            x for x in nodes if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load)
        ]
        if not symbols or not refs:
            continue
        name = max(symbols, key=lambda s: s[1])[0]
        used = max(
            {x.id for x in refs}, key=lambda k: (sum(x.id == k for x in refs), k)
        )

        def check_code(r, symbols=symbols, imports=imports):
            return {(s["name"], s["line"]) for s in r["symbols"]} == symbols and len(
                r["imports"]
            ) == imports

        def check_hits(r, term, text=text):
            positions = [
                (i, match.start() + 1)
                for i, line in enumerate(text.splitlines(), 1)
                for match in re.finditer(re.escape(term), line)
            ]
            return (
                r["count"] == len(positions)
                and r["truncated"] == (len(positions) > 500)
                and [(h["line"], h["column"]) for h in r["matches"]] == positions[:500]
            )

        def size(r, text=text):
            return (r["lines"], r["words"]) == (
                len(text.splitlines()),
                len(text.split()),
            )

        q = f'Antes de alterar {path.name}, que funções e dependências existem e onde encontro ocorrências de "{name}"? Sem executar o código.'
        if final:
            q = f'Which imports and symbols should I review in {path.name}? Find "{name}" literally without running any code.'
        yield (
            path,
            q,
            {"code", "literal"},
            "partial" if text.count(name) > 500 else "ok",
            lambda r, name=name: (
                check_code(r["code"]) and check_hits(r["literal"], name)
            ),
        )
        q = f"For the packaging review of {path.name}, list classes and imports and count lines. Do not classify or embed the source."
        if final:
            q = f"Para dimensionar a revisão de {path.name}, conta as linhas e mostra as importações e métodos, sem gerar embeddings."
        yield (
            path,
            q,
            {"code", "count"},
            "ok",
            lambda r: check_code(r["code"]) and size(r["count"]),
        )
        q = f'No ficheiro {path.name}, lista as referências e procura "{used}" sem pesquisa semântica.'
        if final:
            q = f'Find occurrences of "{used}" in {path.name} and show references for manual review. Skip semantic search.'
        yield (
            path,
            q,
            {"code", "literal"},
            "partial" if text.count(used) > 500 else "ok",
            lambda r, used=used, refs=refs: (
                check_hits(r["literal"], used)
                and sum(x["name"] == used for x in r["code"]["references"])
                == sum(x.id == used for x in refs)
            ),
        )
        q = f'Count words in {path.name} and look for "{name}" for the index, without extracting entities.'
        if final:
            q = f'Para indexar {path.name}, quantas palavras existem e onde aparece a expressão literal "{name}"? Não classifiques o módulo.'
        yield (
            path,
            q,
            {"count", "literal"},
            "partial" if text.count(name) > 500 else "ok",
            lambda r, name=name: size(r["count"]) and check_hits(r["literal"], name),
        )
        if final:
            q = f"Quero comparar as diferenças estruturais de {path.name} com a versão anterior e contar as linhas. Não acedas ao Git."
        else:
            q = f"Compare {path.name} with the previous version and count characters without reading other files."
        yield path, q, {"count", "compare"}, "partial", size
    docs = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
    for path in docs[int(final) :: 2]:
        text = path.read_text()
        for heading in [
            x for x in text.splitlines() if x.startswith("## ") and '"' not in x
        ][:5]:
            q = f'Quantas linhas vou rever em {path.name}? Localiza "{heading}" sem resumir nem classificar.'
            if final:
                q = f'For the migration notes, find the heading "{heading}" and count words in {path.name}. Skip embeddings.'
            yield (
                path,
                q,
                {"count", "literal"},
                "ok",
                lambda r, text=text, heading=heading: (
                    r["count"]["lines"] == len(text.splitlines())
                    and r["literal"]["count"] == text.count(heading)
                ),
            )
        yield (
            path,
            f"Preciso de rever {path.name} antes de publicar. Podes ajudar?",
            set(),
            "clarify",
            lambda r: not r,
        )
        yield (
            path,
            f"For {path.name}, should I count lines or extract entities before the review?",
            set(),
            "clarify",
            lambda r: not r,
        )
    pilot = json.loads((ROOT / "docs/pilot.json").read_text())
    rows = [r for r in pilot["observations"] if "elapsed_ms" in r]
    key = "peak_tree_rss_kib" if final else "elapsed_ms"
    path = folder / "pilot.csv"
    with path.open("w") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=[
                "capability",
                "language",
                "elapsed_ms",
                "peak_tree_rss_kib",
                "input_bytes",
            ],
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)
    for lang in ("pt", "en"):
        values = [x[key] for x in rows if x["language"] == lang]
        q = f"Para estimar o custo das operações, filtra language={lang} e calcula a média de {key} e identifica anomalias."
        if final:
            q = f"For memory admission, filter language={lang} and report the mean and outliers of {key}."

        def check_metrics(r, values=values):
            q1, _, q3 = statistics.quantiles(values, method="inclusive")
            expected = [
                n
                for n in values
                if n < q1 - 1.5 * (q3 - q1) or n > q3 + 1.5 * (q3 - q1)
            ]
            return (
                math.isclose(r["stats"]["mean"], sum(values) / len(values))
                and expected == [x["value"] for x in r["anomalies"]["anomalies"]]
                and len(r["rows"]["rows"]) == len(values)
            )

        yield path, q, {"stats", "rows", "anomalies"}, "ok", check_metrics
    yield (
        path,
        "Para escolher o orçamento da próxima execução, calcula a média e deteta anomalias.",
        {"stats", "anomalies"},
        "clarify",
        lambda r: not r,
    )
    for limit in statistics.quantiles([r[key] for r in rows], n=5):
        q = f"Filter {key}>{limit} and sort by {key} descending for the capacity review."
        if final:
            q = f"Para rever os picos, filtra {key}>{limit} e ordena por {key} decrescente."
        yield (
            path,
            q,
            {"rows"},
            "ok",
            lambda r, limit=limit: (
                [int(x[key]) for x in r["rows"]]
                == sorted((x[key] for x in rows if x[key] > limit), reverse=True)
            ),
        )
    for x, y in zip(rows[::2], rows[1::2]):
        a, b = x[key], y[key]
        if a == b:
            continue
        q = f"Resolve o sistema de equações para recuperar os custos de {x['capability']} e {y['capability']}: x+y={a + b}, x-y={a - b}"
        if final:
            q = f"Solve the linear system for the recorded peaks of {x['capability']} and {y['capability']}: x+y={a + b}, x-y={a - b}"
        yield (
            None,
            q,
            {"linear"},
            "ok",
            lambda r, a=a, b=b: r["solution"] == "{(" + str(a) + ", " + str(b) + ")}",
        )


async def audit(final):
    if not __debug__:
        raise RuntimeError("Run the audit with assertions enabled")
    engine = fingerprint()
    partition = hashlib.sha256()
    elapsed = []
    failed = []
    accepted = correct = complete = resolved = routed = target = accepted_eligible = 0
    loaded = generated = peak = traced = 0
    languages = {}
    statuses = {}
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
            protocol = (await session.initialize()).protocolVersion
            for path, q, goals, status, verify in tasks(final, Path(tmp)):
                source = hashlib.sha256(path.read_bytes()).hexdigest() if path else None
                partition.update(
                    json.dumps([source, q, sorted(goals), status]).encode()
                )
                token = grant(path)["file_ref"] if path else None
                try:
                    args = {
                        "instruction": q,
                        "presentation": "diagnostic",
                        "file_ref": token,
                    }
                    start = time.monotonic()
                    response = await session.call_tool("ask", args)
                    elapsed.append((time.monotonic() - start) * 1000)
                    assert not response.isError
                    out = response.structuredContent
                    trace = out["execution"]
                    if "evidence" not in out or "plan" not in out:
                        reason = (out.get("error") or {}).get("code", "missing_trace")
                        raise RuntimeError(
                            f"Daily audit case {len(elapsed)} returned {reason} without a plan or evidence"
                        )
                    seen = set()
                    for row in out["evidence"]:
                        assert set(row["depends_on"]) <= seen
                        assert row["id"] not in seen and row["provenance"]["revision"]
                        seen.add(row["id"])
                    if out["status"] in ("ok", "partial"):
                        assert out["result_evidence"]
                        assert all(
                            ids and set(ids) <= seen
                            for ids in out["result_evidence"].values()
                        )
                        traced += 1
                    statuses[out["status"]] = statuses.get(out["status"], 0) + 1
                    assert trace["models_loaded"] is not None
                    assert not (
                        actual_excluded := set(out["plan"]["excluded"])
                        & set(out["plan"]["steps"])
                    ), actual_excluded
                    assert out["status"] != "ok" or (trace["steps"] and out["result"])
                    loaded += trace["models_loaded"]
                    generated += trace["generative_calls"]
                    peak = max(peak, trace["peak_tree_rss_kib"])
                    actual = set(out["plan"]["steps"])
                    passed = (
                        actual == goals
                        and out["status"] == status
                        and bool(out["answer"])
                        and verify(out["result"])
                    )
                    lang = languages.setdefault(
                        out["plan"]["language"],
                        {"requests": 0, "accepted": 0, "correct": 0},
                    )
                    lang["requests"] += 1
                    lang["accepted"] += int(out["status"] == "ok")
                    lang["correct"] += int(passed and out["status"] == "ok")
                    if not passed:
                        failed.append(
                            [
                                len(elapsed),
                                path.name if path else "math",
                                sorted(actual),
                                out["status"],
                            ]
                        )
                    if status == "ok":
                        target += 1
                        accepted_eligible += int(out["status"] == "ok")
                        routed += int(actual == goals)
                        resolved += int(passed and not trace["generative_calls"])
                    if out["status"] == "ok":
                        accepted += 1
                        correct += int(passed)
                    complete += int(passed)
                finally:
                    if token:
                        revoke(token)
    total = len(elapsed)
    if fingerprint() != engine:
        raise RuntimeError("Engine changed during the audit")
    print(
        json.dumps(
            {
                "receipt": {
                    "engine": engine,
                    "protocol": protocol,
                    "evaluator": hashlib.sha256(
                        Path(__file__).read_bytes()
                    ).hexdigest(),
                    "partition": partition.hexdigest(),
                },
                "split": "final" if final else "dev",
                "n": total,
                "passed": complete,
                "failed": failed,
                "supported": target,
                "selection": routed / target,
                "accepted": accepted,
                "precision": correct / accepted if accepted else None,
                "coverage_eligible": accepted_eligible / target,
                "eligibility": target / total,
                "coverage": accepted / total,
                "statuses": statuses,
                "traced_results": traced,
                "by_detected_language": languages,
                "resolved_without_generation": resolved / target,
                "p50_ms": statistics.median(elapsed),
                "total_ms": sum(elapsed),
                "p95_ms": sorted(elapsed)[math.ceil(0.95 * total) - 1],
                "requests_per_second": 1000 * total / sum(elapsed),
                "peak_tree_kib": peak,
                "loads": loaded,
                "generations": generated,
            }
        )
    )
    return int(bool(failed or loaded or generated))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=["dev", "final"])
    sys.exit(asyncio.run(audit(parser.parse_args().split == "final")))
