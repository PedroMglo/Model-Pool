"""Offline transcript review via real MCP over stdio. Aggregate and timing output only."""

import argparse
import asyncio
import hashlib
import itertools
import json
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

from falar_sample import FOLDER, REVISION
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from qualify import distance, normalize

from model_pool_mcp.references import grant, revoke


async def run(split):
    rows = []
    with tempfile.TemporaryDirectory() as tmp, open(os.devnull, "w") as err:  # noqa: ASYNC230
        if split == "synthetic":
            from speech_review import meetings

            jobs = []
            for i, (path, ref) in enumerate(meetings(Path(tmp), "pt")):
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
                    )
                )
                jobs.append({"path": path, "ref": ref, "index": i, "seconds": duration})
        else:
            data = json.loads((FOLDER / "sample.json").read_text())
            assert data["revision"] == REVISION
            jobs = [r for r in data["records"] if r["split"] == split]
        cfg = StdioServerParameters(
            command=sys.executable,
            args=["-m", "model_pool_mcp.server"],
            env={**os.environ, "XDG_RUNTIME_DIR": tmp},
        )
        os.environ["XDG_RUNTIME_DIR"] = tmp
        async with (
            stdio_client(cfg, errlog=err) as pipes,
            ClientSession(*pipes) as session,
        ):
            await session.initialize()
            for item in jobs:
                path = item.get("path", FOLDER / f"{split}-{item['index']}.wav")
                if split != "synthetic":
                    assert (
                        hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]
                    )
                token = grant(path, 600)["file_ref"]
                q = "Para preparar a ata parlamentar, mede a duração e transcreve o áudio em português europeu com marcas de tempo, sem classificação nem identificação de objetos."
                if split == "synthetic":
                    q = "Para a revisão da reunião, confirma a duração e transcreve a narração em português europeu com marcas de tempo sem identificar objetos."
                try:
                    out = await asyncio.wait_for(
                        session.call_tool(
                            "ask",
                            {
                                "instruction": q,
                                "file_ref": token,
                                "presentation": "diagnostic",
                            },
                        ),
                        timeout=440,
                    )
                    assert not out.isError
                    answer = out.structuredContent
                    trace = answer["execution"]
                    assert (
                        trace["generative_calls"] == 0
                        and trace["models_loaded"] == 1
                        and trace["steps"] == ["media_info", "transcribe"]
                    ), [x["code"] for x in answer.get("issues", [])]
                    result = answer["result"]
                    seconds = result.get("duration", result)["duration_seconds"]
                    assert abs(seconds - item["seconds"]) < 0.05
                    provenance = answer["operations"][-1]["provenance"]
                    segments = result.get("transcribe", {}).get("segments", [])
                    spoken = normalize(" ".join(s["text"] for s in segments))
                    assert bool(spoken) == (answer["status"] == "ok")
                    target = normalize(item["ref"])
                    words = target.split()
                    errors = round(distance(words, spoken.split()) * len(words))
                    row = {
                        "row": item["index"],
                        "seconds": seconds,
                        "words": len(words),
                        "edits": errors,
                        "wer": errors / len(words),
                        "empty": not spoken,
                        "ordered": all(
                            0 <= s["start"] <= s["end"] <= seconds + 0.5
                            for s in segments
                        )
                        and all(
                            a["start"] <= b["start"]
                            for a, b in itertools.pairwise(segments)
                        ),
                        "elapsed_ms": trace["elapsed_ms"],
                        "peak_kib": trace["peak_tree_rss_kib"],
                        "model": provenance["model"],
                        "revision": provenance["revision"],
                    }
                    rows.append(row)
                    print(
                        split,
                        len(rows),
                        row["model"],
                        round(row["wer"], 3),
                        flush=True,
                        file=sys.stderr,
                    )
                finally:
                    revoke(token)
    assert (
        len(rows) == (3 if split == "synthetic" else 12)
        and len({r["revision"] for r in rows}) == 1
    )
    print(
        json.dumps(
            {
                "dataset": "espeak-ng" if split == "synthetic" else REVISION,
                "split": split,
                "total_seconds": sum(r["seconds"] for r in rows),
                "total_words": sum(r["words"] for r in rows),
                "wer": sum(r["edits"] for r in rows) / sum(r["words"] for r in rows),
                "empty": sum(r["empty"] for r in rows),
                "bad_timestamps": sum(not r["ordered"] for r in rows),
                "median_ms": statistics.median(r["elapsed_ms"] for r in rows),
                "peak_kib": max(r["peak_kib"] for r in rows),
                "runs": rows,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=["dev", "test", "synthetic"])
    asyncio.run(run(parser.parse_args().split))
