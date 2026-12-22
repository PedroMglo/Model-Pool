"""Private acceptance over stdio. Never persist or print a path, grant or response."""

import argparse
import asyncio
import collections
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from model_pool_mcp.references import grant, revoke


async def run(skip_video=False):
    counts = collections.Counter()
    root = Path.home() / "Downloads/Model-Pool-Tests"
    assert root.is_dir() and not root.is_symlink()
    with tempfile.TemporaryDirectory() as runtime, open(os.devnull, "w") as err:  # noqa: ASYNC230
        os.environ["XDG_RUNTIME_DIR"] = runtime
        config = StdioServerParameters(
            command=sys.executable,
            args=["-m", "model_pool_mcp.server"],
            env=dict(os.environ),
        )
        async with (
            stdio_client(config, errlog=err) as pipes,
            ClientSession(*pipes) as session,
        ):
            await session.initialize()
            for path in sorted(root.rglob("*")):
                if path.is_symlink() or not path.is_file() or path.resolve() != path:
                    continue
                ext = path.suffix.lower()
                if ext == ".mp4" and skip_video:
                    continue
                if ext not in (".pdf", ".mp4", ".jpg", ".jpeg"):
                    continue
                counts[ext] += 1
                token = grant(path, 600)["file_ref"]

                async def call(question, token=token, path=path):
                    out = await session.call_tool(
                        "ask",
                        {
                            "instruction": question,
                            "file_ref": token,
                            "presentation": "diagnostic",
                        },
                    )
                    if out.isError or not out.structuredContent:
                        raise ValueError()
                    r = out.structuredContent
                    assert token not in str(r) and str(path) not in str(r)
                    return r

                try:
                    if ext == ".pdf":
                        raw = await asyncio.to_thread(
                            subprocess.check_output,
                            ["pdfinfo", path],
                            stderr=err,
                            timeout=15,
                            env={**os.environ, "LC_ALL": "C"},
                        )
                        n = int(re.search(rb"Pages:\s*(\d+)", raw)[1])
                        result = await call(
                            f"Para indexar o arquivo, quantas páginas tem este PDF e lê a página {n} sem usar OCR nem extrair tabelas."
                        )
                        content = result["result"]
                        counts["page_count_match"] += int(
                            content.get("page_count", content).get("pages") == n
                        )
                        counts["native_read"] += int("read" in content)
                        counts["excluded_loaded"] += int(
                            bool(result["execution"]["models_loaded"])
                        )
                        if "read" not in content:
                            result = await call(
                                f"Recupera a última folha para revisão. Lê a página {n} e conta as palavras, sem analisar o layout."
                            )
                            counts["recovered"] += int(result["status"] == "ok")
                        # Mixed documents, with no known invoice labels. Measure
                        # abstention and support for arithmetic, never accuracy.
                        audit = await call(
                            f'Para a revisão de despesas, na página {n} qual é o total da fatura e quais são os campos? Procura também a expressão literal "Total" sem extrair tabelas.'
                        )
                        counts["generations"] += audit["execution"]["generative_calls"]
                        detail = audit.get("result", {})
                        counts["fields"] += int(bool(detail.get("fields")))
                        amount = detail.get("invoice")
                        if amount:
                            counts["amount_labels"] += 1
                            counts["arithmetic_checked"] += int(
                                amount["arithmetic_checked"]
                            )
                            assert (
                                amount["arithmetic_checked"]
                                or audit["status"] == "partial"
                            )
                        else:
                            counts["no_amount"] += 1
                            assert audit["status"] != "ok"
                    elif ext == ".mp4":
                        duration = float(
                            await asyncio.to_thread(
                                subprocess.check_output,
                                [
                                    "ffprobe",
                                    "-v",
                                    "error",
                                    "-show_entries",
                                    "format=duration",
                                    "-of",
                                    "csv=p=0",
                                    path,
                                ],
                                stderr=err,
                                timeout=15,
                            )
                        )
                        result = await call(
                            "Para planear a montagem, quanto tempo dura este vídeo e onde há mudanças de cena? Sem transcrição, OCR ou deteção de objetos."
                        )
                        counts["duration_match"] += int(
                            abs(
                                result["result"]["duration"]["duration_seconds"]
                                - duration
                            )
                            < 0.02
                        )
                        counts["decoded"] += result["result"]["cuts"]["decoded"]
                        counts["excluded_loaded"] += int(
                            bool(result["execution"]["models_loaded"])
                        )
                    else:
                        result = await call(
                            "Lê o texto da imagem para o índice e conta as palavras sem identificar objetos."
                        )
                        counts["recognized"] += int(
                            result["status"] == "ok"
                            and result["result"]["count"]["words"] > 0
                        )
                    counts["generations"] += result["execution"]["generative_calls"]
                    counts["max_kib"] = max(
                        counts["max_kib"], result["execution"]["peak_tree_rss_kib"]
                    )
                    counts[result["status"]] += 1
                except (
                    KeyError,
                    ValueError,
                    OSError,
                    subprocess.SubprocessError,
                ) as exc:
                    counts[type(exc).__name__] += 1
                finally:
                    revoke(token)
                denied = await call(
                    "Reabre o documento e lê a página 1 para atualizar o índice sem OCR."
                )
                counts["revocation_denied"] += int(
                    denied["status"] == "error" and not denied["execution"]["steps"]
                )
    print(dict(counts))
    total = counts[".pdf"] + counts[".jpg"] + counts[".jpeg"] + counts[".mp4"]
    if not (
        total
        and counts["revocation_denied"] == total
        and counts["ok"] == total
        and counts["page_count_match"] == counts[".pdf"]
        and counts["duration_match"] == counts[".mp4"]
        and not counts["generations"]
        and not counts["excluded_loaded"]
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-video", action="store_true")
    asyncio.run(run(parser.parse_args().skip_video))
