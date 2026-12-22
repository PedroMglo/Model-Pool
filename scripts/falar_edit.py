"""Edit a Portuguese parliamentary compilation through the installed MCP launcher."""

import asyncio
import hashlib
import json
import os
import tempfile
import wave
from pathlib import Path

from falar_sample import FOLDER, REVISION
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from qualify import distance, normalize

from model_pool_mcp.references import grant, revoke

TERM = "energética"
LAUNCHER = Path(__file__).with_name("model-pool-pt").resolve()


def assemble(path):
    manifest = json.loads((FOLDER / "sample.json").read_text())
    assert manifest["revision"] == REVISION
    reference = []
    windows = []
    with wave.open(str(path), "wb") as target:
        target.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        for row in manifest["records"]:
            if row["split"] != "test":
                continue
            src = FOLDER / f"test-{row['index']}.wav"
            assert hashlib.sha256(src.read_bytes()).hexdigest() == row["sha256"]
            with wave.open(str(src)) as part:
                assert part.getparams()[:3] == target.getparams()[:3]
                if reference:
                    target.writeframes(b"\0\0" * 8000)
                start = target.tell() / 16000
                target.writeframes(part.readframes(part.getnframes()))
                reference.append(row["ref"])
                if TERM in normalize(row["ref"]).split():
                    windows.append((start, target.tell() / 16000))
        seconds = target.tell() / 16000
    assert len(reference) == 12 and len(windows) == 2 and 290 < seconds < 300
    return seconds, normalize(" ".join(reference)).split(), windows


async def edit(path, expected, limit, seconds, words, windows, *, strict=False):
    env = {
        **os.environ,
        "HF_HUB_OFFLINE": "1",
        "MODEL_POOL_PT_RESEARCH": "0",
        "MODEL_POOL_MAX_ESTIMATED_MIB": str(limit),
        "MODEL_POOL_MIN_TRANSCRIBE_PT": "experimental" if expected else "qualified",
    }
    cfg = StdioServerParameters(command=str(LAUNCHER), args=["mcp"], env=env)
    instruction = (
        "Para editar o debate, mede a duração, transcreve o áudio em português europeu "
        f'com marcas de tempo e procura "{TERM}" na transcrição sem OCR nem objetos.'
    )
    if strict:
        instruction = instruction.replace("procura", "procura literalmente")
    async with stdio_client(cfg) as pipes, ClientSession(*pipes) as session:
        await session.initialize()
        token = grant(path, 600)["file_ref"]
        try:
            response = await asyncio.wait_for(
                session.call_tool(
                    "ask",
                    {
                        "instruction": instruction,
                        "file_ref": token,
                        "presentation": "diagnostic",
                    },
                ),
                440,
            )
        finally:
            revoke(token)
    assert not response.isError
    out = response.structuredContent
    assert token not in str(out) and str(path) not in str(out)
    result = out["result"]
    trace = out["execution"]
    assert trace["generative_calls"] == 0
    assert abs(result.get("duration", result)["duration_seconds"] - seconds) < 0.05
    report = {"budget_mib": limit, "status": out["status"], "ms": trace["elapsed_ms"]}
    if not expected:
        errors = [issue["code"] for issue in out["issues"]]
        assert out["status"] == "partial" and "quality_threshold" in errors
        assert trace["models_loaded"] == 0
        assert "transcribe" not in result and "literal" not in result
        return {**report, "issues": errors}
    assert out["status"] == "ok" and trace["models_loaded"] == 1
    assert trace["steps"] == ["media_info", "transcribe", "literal"]
    provenance = next(
        op["provenance"] for op in out["operations"] if op["provenance"].get("model")
    )
    assert provenance["model"] == expected
    assert provenance["profile"]["quality"]["words"] == 615
    segments = result["transcribe"]["segments"]
    assert all(0 <= s["start"] <= s["end"] <= seconds + 0.05 for s in segments)
    transcript = normalize(" ".join(s["text"] for s in segments)).split()
    hits = [h["at"] for h in result["literal"]["matches"]]
    assert hits == [s["start"] for s in segments for _ in range(s["text"].count(TERM))]
    assert len(hits) == result["literal"]["count"]
    variants = result["literal"].get("suggestions", [])
    if strict:
        assert "suggestions" not in result["literal"]
    for candidate in variants:
        assert TERM not in candidate["recognized"]
        assert any(
            candidate["at"] == s["start"] and candidate["recognized"] in s["text"]
            for s in segments
        )
    suggestions = [h["at"] for h in variants]

    def covered(times):
        # Allow a five-second lead-in without assigning one segment to two clips.
        return len(
            {
                max(
                    i for i, (start, end) in enumerate(windows) if start - 5 <= ts < end
                )
                for ts in times
                if any(start - 5 <= ts < end for start, end in windows)
            }
        )

    if not strict:
        assert covered(hits + suggestions) == len(windows)
    return {
        **report,
        "model": expected,
        "wer": distance(words, transcript),
        "segments": len(segments),
        "hits": hits,
        "strict": strict,
        "suggestions": suggestions,
        "source_clips_exact": covered(hits),
        "source_clips_for_review": covered(hits + suggestions),
    }


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["XDG_RUNTIME_DIR"] = tmp
        path = Path(tmp) / "compilation.wav"
        source = await asyncio.to_thread(assemble, path)
        print(
            json.dumps(
                {"seconds": source[0], "words": len(source[1]), "windows": source[2]}
            ),
            flush=True,
        )
        review_hits = {}
        for expected, limit, strict in [
            (None, 6000, False),
            ("whisper-base", 2100, False),
            ("whisper-small", 2300, False),
            ("whisper-small", 2300, True),
        ]:
            report = await edit(path, expected, limit, *source, strict=strict)
            if strict:
                assert report["hits"] == review_hits[expected]
            elif expected:
                review_hits[expected] = report["hits"]
            print(json.dumps(report), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
