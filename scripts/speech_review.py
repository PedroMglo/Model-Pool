"""Paired CPU precision review on the same recordings, revision and worker budget."""

import json
import statistics
import subprocess
import tempfile
from pathlib import Path

from ctranslate2 import get_supported_compute_types
from field_review import recording
from qualify import distance, normalize

from model_pool_mcp.contracts import Inputs, Request
from model_pool_mcp.service import _run_step, execution_slot


def meetings(folder, lang):
    path, _, speech = recording(folder, lang)
    yield path, speech
    scenarios = {
        "pt": [
            "A equipa de arquivo vai receber documentos digitalizados e ficheiros com várias páginas. Para fechar as contas do mês, precisamos de confirmar os descontos, o imposto e o montante já pago pelo cliente. Se o valor em dívida não bater certo com o total, deixem o pedido pendente e indiquem a página onde encontraram a divergência.",
            "Durante a montagem do vídeo, guarda apenas os instantes em que muda a imagem e procura o nome do serviço no ecrã. Não precisamos de identificar os objetos. Para proteger a informação da reunião, confirma a autorização antes de entregar a lista de resultados e interrompe o trabalho se o acesso for retirado.",
        ],
        "en": [
            "The archive team will receive scanned documents and files with several pages. To close the accounts for the month, we need to confirm the discounts, the tax and the payment already made by the customer. If the balance does not match the invoice total, leave the request pending and report the page where the discrepancy was found.",
            "When editing the video, keep only the times when the scene changes and look for the name of the service on the screen. We do not need to identify the objects. To protect the information discussed during the meeting, check the permission before returning the results and stop the job if access is withdrawn.",
        ],
    }
    for i, words in enumerate(scenarios[lang]):
        path = folder / f"review-{lang}-{i}.wav"
        subprocess.run(
            ["espeak-ng", "-v", lang, "-s", str(130 + 30 * i), "-w", path, words],
            check=True,
        )
        yield path, words


def run():
    modes = ["int8", "float32"]
    assert set(modes) <= get_supported_compute_types("cpu")
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for lang in ("pt", "en"):
            for i, (path, ref) in enumerate(meetings(Path(tmp), lang)):
                req = Request(inputs=Inputs(file_type=path.suffix[1:]), language=lang)
                for mode in modes if (i % 2 == 0) == (lang == "pt") else modes[::-1]:
                    with execution_slot(), path.open("rb") as stream:
                        out = _run_step(
                            "transcribe",
                            req,
                            stream=stream,
                            options={"speech_precision": mode},
                        )
                    text = " ".join(s["text"] for s in out["result"]["segments"])
                    # An empty transcript scores all words as deletions.
                    expected = normalize(ref).split()
                    rows.append(
                        {
                            "clip": i,
                            "language": lang,
                            "precision": mode,
                            "words": len(expected),
                            "empty": not text.strip(),
                            "wer": distance(expected, normalize(text).split()),
                            "elapsed_ms": out["elapsed_ms"],
                            "load_ms": out["timings"]["load_ms"],
                            "peak_kib": out["peak_tree_rss_kib"],
                            "revision": out["provenance"]["revision"],
                        }
                    )
    assert len({r["revision"] for r in rows}) == 1
    summary = {}
    for mode in modes:
        for lang in ("pt", "en"):
            group = [
                r for r in rows if r["language"] == lang and r["precision"] == mode
            ]
            summary[f"{lang}-{mode}"] = {
                "wer": sum(r["words"] * r["wer"] for r in group)
                / sum(r["words"] for r in group),
                "median_ms": statistics.median(r["elapsed_ms"] for r in group),
                "max_kib": max(r["peak_kib"] for r in group),
            }
    print(json.dumps({"summary": summary, "runs": rows}, indent=2))


if __name__ == "__main__":
    run()
