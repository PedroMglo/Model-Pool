"""Rebuild revision-specific experimental cards from the published pilot."""

import json
from pathlib import Path
from statistics import median

base = Path(__file__).resolve().parents[1]
src = base / "src/model_pool_mcp"
pilot = json.loads((base / "docs/pilot.json").read_text())
models = json.loads((src / "catalog.json").read_text())["models"]
revisions = {x["model"]: x["revision"] for x in pilot["artifacts"]}
samples = pilot["observations"]
cards = []
for m in models:
    if m["id"] not in revisions:
        continue
    for task in m["capabilities"]:
        for lang in m["languages"]:
            measurements = [
                x
                for x in samples
                if x.get("capability") == task and x["language"] == lang
            ]
            if not measurements:
                continue
            fixture = {
                "extract_entities": "ner_" + lang,
                "transcribe": "speech_" + lang,
                "verify_claim": "nli_" + lang,
                "classify": "classify_" + lang,
                "rerank": "rerank_" + lang,
            }.get(task, task)
            truth = [x for x in samples if x.get("fixture") == fixture]
            quality = None
            if truth:
                quality = {
                    key: truth[0][key]
                    for key in ("wer", "cer", "f1", "rr", "correct")
                    if key in truth[0]
                }
                if task == "verify_claim":
                    quality = {
                        "accuracy": sum(x["expected"] == x["observed"] for x in truth)
                        / len(truth)
                    }
            cards.append(
                {
                    "id": m["id"],
                    "task": task,
                    "language": lang,
                    "revision": revisions[m["id"]],
                    "status": "experimental",
                    "quality": quality or None,
                    "samples": len(measurements),
                    "latency_ms": median(x["elapsed_ms"] for x in measurements),
                    "peak_kib": max(x["peak_tree_rss_kib"] for x in measurements),
                }
            )
# Keep paired ASR measurements separate from the historical synthetic pilot.
speech_report = base / "docs/pt-speech-results.json"
if speech_report.exists():
    for result in json.loads(speech_report.read_text())["providers"]:
        test = result["test"]
        model_id = result["id"]
        cards = [
            c
            for c in cards
            if (c["id"], c["task"], c["language"]) != (model_id, "transcribe", "pt")
        ]
        cards.append(
            {
                "id": model_id,
                "task": "transcribe",
                "language": "pt",
                "revision": result["revision"],
                "status": "experimental",
                "quality": {
                    "wer": test["wer"],
                    "words": test["total_words"],
                    "dataset": "FalAR test sample (pt-PT)",
                },
                "samples": test["n"],
                "latency_ms": test["median_ms"],
                "peak_kib": test["peak_kib"],
            }
        )
(src / "profiles.json").write_text(json.dumps(cards, indent=2) + "\n")
