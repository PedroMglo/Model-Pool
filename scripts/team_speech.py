"""Measure complementary ASR evidence in a searchable parliamentary audio archive.

Uses the installed project MCP over stdio. No transcripts, queries or grants are
persisted. The reference is opened for scoring only, never sent to recognizers.
"""

import asyncio
import hashlib
import json
import os
import tempfile

from falar_sample import FOLDER, REVISION
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from qualify import distance, normalize

from model_pool_mcp.references import grant, revoke


async def index(records, small):
    env = {
        **os.environ,
        "HF_HUB_OFFLINE": "1",
        "MODEL_POOL_PT_RESEARCH": "0",
        "MODEL_POOL_PT_UPGRADE": str(int(small)),
        "MODEL_POOL_THREADS": "2",
        "MODEL_POOL_HOME": str(FOLDER.parent / "full-pt"),
    }
    cfg = StdioServerParameters(
        command=str(FOLDER.parents[1] / ".venv/bin/model-pool-mcp"), env=env
    )
    runs = []
    async with stdio_client(cfg) as pipes, ClientSession(*pipes) as session:
        await session.initialize()
        for row in records:
            path = FOLDER / f"{row['split']}-{row['index']}.wav"
            assert hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]
            token = grant(path, 600)["file_ref"]
            try:
                request = {
                    "instruction": "Para indexar o arquivo parlamentar, confirma a duração e transcreve o áudio em português europeu com marcas de tempo, sem classificar nem identificar objetos.",
                    "presentation": "diagnostic",
                    "file_ref": token,
                }
                reply = await asyncio.wait_for(session.call_tool("ask", request), 440)
                assert not reply.isError
                out = reply.structuredContent
                assert token not in str(out) and str(path) not in str(out)
                trace = out["execution"]
                assert trace["steps"] == ["media_info", "transcribe"]
                assert trace["generative_calls"] == 0 and trace["models_loaded"] == 1
                card = out["operations"][-1]["provenance"]
                assert card["model"] == ("whisper-small" if small else "whisper-base")
                result = out["result"]
                assert (
                    abs(
                        result.get("duration", result)["duration_seconds"]
                        - row["seconds"]
                    )
                    < 0.05
                )
                segments = result.get("transcribe", {}).get("segments", [])
                assert all(
                    0 <= s["start"] <= s["end"] <= row["seconds"] + 0.05
                    for s in segments
                )
                spoken = normalize(" ".join(s["text"] for s in segments)).split()
                assert bool(spoken) == (out["status"] == "ok")
                runs.append(
                    (
                        spoken,
                        trace["elapsed_ms"],
                        trace["peak_tree_rss_kib"],
                        card["revision"],
                    )
                )
            finally:
                revoke(token)
    return runs


def terms(words):
    # One posting per (clip, word). Drop digits and short words on both sides.
    return {w for w in words if len(w) >= 6 and w.isalpha()}


def score(pred, truth):
    tp = len(pred & truth)
    return {
        "true": tp,
        "false": len(pred - truth),
        "missed": len(truth - pred),
        "precision": tp / max(1, len(pred)),
        "recall": tp / max(1, len(truth)),
        "f1": 2 * tp / max(1, len(pred) + len(truth)),
    }


def evaluate(rows, base, small):
    refs = [normalize(row["ref"]).split() for row in rows]

    def postings(clips):
        return {(i, term) for i, words in enumerate(clips) for term in terms(words)}

    truth = postings(refs)
    report = {"clips": len(rows), "reference_postings": len(truth)}
    indices = []
    for name, runs in [("base", base), ("small", small)]:
        assert len({r[3] for r in runs}) == 1
        found = postings(r[0] for r in runs)
        indices.append(found)
        edits = sum(
            round(distance(ref, r[0]) * len(ref))
            for r, ref in zip(runs, refs, strict=True)
        )
        report[name] = {
            **score(found, truth),
            "wer": edits / sum(map(len, refs)),
            "total_ms": sum(r[1] for r in runs),
            "max_kib": max(r[2] for r in runs),
            "revision": runs[0][3],
        }
    a, b = indices
    report["agreement"] = score(a & b, truth)
    report["review_queue"] = score(a ^ b, truth)
    report["union"] = score(a | b, truth)
    report["base_only"] = score(a - b, truth)
    report["small_only"] = score(b - a, truth)
    report["sequential_ms"] = report["base"]["total_ms"] + report["small"]["total_ms"]
    return report


async def main():
    data = json.loads((FOLDER / "sample.json").read_text())
    assert data["revision"] == REVISION
    report = {
        "source": "https://huggingface.co/datasets/inesc-id/FalAR",
        "revision": REVISION,
    }
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["XDG_RUNTIME_DIR"] = tmp
        for split in ("dev", "test"):
            rows = [r for r in data["records"] if r["split"] == split]
            assert len(rows) == len({r["index"] for r in rows}) == 12
            base = await index(rows, False)
            small = await index(rows, True)
            report[split] = evaluate(rows, base, small)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
