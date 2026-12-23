"""Static vocabulary study with real MCP controls and the installed CPU ASR."""

import argparse
import asyncio
import json
import re
import subprocess
import time
from pathlib import Path

from benchmarks import complex_sources as inputs
from benchmarks.campaign_report import timing
from benchmarks.complex_inputs import granted
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.multimodal_derivatives import (
    english_clips,
    portuguese_clips,
    word_error,
)
from benchmarks.multimodal_pilot import POLICY
from benchmarks.resource_probe import measured

CITIES = {
    "en": [
        "London",
        "Paris",
        "Tokyo",
        "Boston",
        "Madrid",
        "Dublin",
        "Lima",
        "Berlin",
        "Rome",
        "Prague",
        "Dover",
        "Vienna",
    ],
    "pt": [
        "Lisboa",
        "Porto",
        "Paris",
        "Braga",
        "Madrid",
        "Faro",
        "Viseu",
        "Coimbra",
        "Évora",
        "Beja",
        "Tomar",
        "Guarda",
    ],
}
GATES = {
    "en": ["blue", "green", "red", "white", "black"],
    "pt": ["azul", "verde", "vermelha", "branca", "preta"],
}
VOICES = {
    "en": ("en-us", "en-gb", "rms", "slt"),
    "pt": ("pt", "pt-br"),
}
REVISION = "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"


def cases(folder, assets):
    for lang, voices in VOICES.items():
        for j, voice in enumerate(voices):
            for i, city in enumerate(CITIES[lang]):
                gate = GATES[lang][(i + j + 2) % 5]
                text = (
                    f"The train to {city} leaves from the {gate} gate."
                    if lang == "en"
                    else f"O comboio para {city} parte da porta {gate}."
                )
                path = folder / f"record-{lang}-{j}-{i}.wav"
                if not path.exists():
                    cmd = (
                        ["flite", "-voice", voice, "-t", text, "-o", str(path)]
                        if voice in ("rms", "slt")
                        else [
                            "espeak-ng",
                            "-v",
                            voice,
                            "-s",
                            "150",
                            "-w",
                            str(path),
                            text,
                        ]
                    )
                    subprocess.run(cmd, check=True, timeout=10)
                yield {
                    "case": "included" if i < 8 else "excluded",
                    "language": lang,
                    "city": city,
                    "gate": gate,
                    "truth": text,
                    "path": path,
                }
    for i, text in enumerate(inputs.ANNOUNCEMENTS, 1):
        path = folder.parent / "transfer" / f"radio-{i}.wav"
        yield {
            "case": "pilot",
            "language": "en",
            "city": text.split()[1].rstrip(","),
            "gate": text.split()[-2],
            "truth": text,
            "path": path,
        }
    for lang, key, _, text, raw, _ in (
        *english_clips(assets),
        *portuguese_clips(assets),
    ):
        path = folder / f"{key}.wav"
        if path.exists() and path.read_bytes() != raw:
            raise ValueError("Reference audio mismatch")
        if not path.exists():
            path.write_bytes(raw)
        yield {
            "case": "unrelated",
            "language": lang,
            "truth": text,
            "path": path,
            "city": None,
            "gate": None,
        }


def terms(lang):
    return CITIES[lang][:8]


def normalize(text):
    return re.findall(r"[^\W_]+", text.casefold())


def score(row, observed):
    tokens = set(normalize(observed))
    lang = row["language"]
    names = tokens & {s.casefold() for s in CITIES[lang]}
    gates = tokens & set(GATES[lang])
    origin = set(normalize(row["truth"]))
    expected = row["city"]
    return {
        **word_error(row["truth"], observed),
        "invented_in_list": int(
            bool((tokens - origin) & {s.casefold() for s in terms(lang)})
        ),
        "city": int(bool(expected) and names == {expected.casefold()}),
        "gate": int(bool(row["gate"]) and gates == {row["gate"]}),
        "unusable": int(not tokens),
    }


async def baseline(rows):
    async with registered_mcp_session() as session:
        for index, row in enumerate(rows):
            with granted(row["path"]) as token:
                for mode in ("adaptive", "fixed"):
                    request = {
                        "source": {
                            "source_id": f"record-{index}",
                            "modality": "audio",
                            "revision": inputs.digest(row["path"]),
                        },
                        "analysis": {
                            "capabilities": ["transcribe"],
                            "file_ref": token,
                            "language": row["language"],
                            "policy": POLICY.model_dump(),
                            "inputs": {"speech_decoding": mode},
                        },
                    }
                    before = time.perf_counter()
                    response = await session.call_tool(
                        "observe_media_v1", {"request": request}
                    )
                    elapsed = round((time.perf_counter() - before) * 1000, 3)
                    result = response.structuredContent
                    if response.isError or not result:
                        raise ValueError("Missing MCP receipt")
                    if (
                        result["status"] == "error"
                        and result["errors"][0]["code"] == "empty_result"
                    ):
                        text = ""
                    elif result["status"] == "ok" and all(
                        c["candidate"]["model_revision"] == REVISION
                        for c in result["items"]
                    ):
                        text = " ".join(c["candidate"]["text"] for c in result["items"])
                    else:
                        raise ValueError("Unexpected ASR outcome")
                    row[mode] = {
                        "tokens": normalize(text),
                        "ms": elapsed,
                        **score(row, text),
                    }
            if (index + 1) % 10 == 0:
                print("Audio baseline", index + 1, flush=True)


def challenger(rows):
    from faster_whisper import WhisperModel

    from model_pool_mcp.catalog import candidate, installed, root
    from model_pool_mcp.media import audio_samples
    from model_pool_mcp.policy import verify_models

    verify_models(["whisper-base"])
    if installed(candidate("whisper-base"))["revision"] != REVISION:
        raise ValueError("Expected the approved model revision")
    model = WhisperModel(
        str(root() / "models/whisper-base/snapshot"),
        device="cpu",
        compute_type="int8",
        cpu_threads=2,
        local_files_only=True,
    )
    for index, row in enumerate(rows):
        lang = row["language"]
        data = audio_samples(row["path"], 30, 16000)
        for arm, hints in (("replica", None), ("hinted", ", ".join(terms(lang)))):
            before = time.perf_counter()
            segments, _ = model.transcribe(
                data,
                language=lang,
                vad_filter=lang == "pt",
                temperature=0.0,
                vad_parameters={"min_silence_duration_ms": 500}
                if lang == "pt"
                else None,
                hotwords=hints,
            )
            text = " ".join(
                s.text for s in segments if s.start < len(data) / 16000 and s.end > 0
            )
            elapsed = round((time.perf_counter() - before) * 1000, 3)
            row[arm] = {"tokens": normalize(text), "ms": elapsed, **score(row, text)}
        if (index + 1) % 10 == 0:
            print("Audio diagnostic", index + 1, flush=True)


def summarize(rows):
    answer = []
    for group in ("included", "excluded", "pilot", "unrelated"):
        for lang in ("pt", "en"):
            sample = [r for r in rows if r["case"] == group and r["language"] == lang]
            if not sample:
                continue
            for arm in ("adaptive", "fixed", "replica", "hinted"):
                batch = [r[arm] for r in sample]
                counts = {
                    field: sum(item[field] for item in batch)
                    for field in (
                        "reference_words",
                        "word_edits",
                        "city",
                        "gate",
                        "invented_in_list",
                        "unusable",
                    )
                }
                answer.append(
                    {
                        "language": lang,
                        "group": group,
                        "arm": arm,
                        **counts,
                        "wer": round(
                            counts["word_edits"] / counts["reference_words"], 6
                        ),
                        "new_in_list_errors": sum(
                            r[arm]["invented_in_list"] > r["fixed"]["invented_in_list"]
                            for r in sample
                        ),
                        "gained_cities": sum(
                            r[arm]["city"] > r["fixed"]["city"] for r in sample
                        ),
                        "lost_cities": sum(
                            r[arm]["city"] < r["fixed"]["city"] for r in sample
                        ),
                        **timing([s["ms"] for s in batch]),
                    }
                )
    return answer


def run(folder, assets, output, device):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    rows = list(cases(folder, assets))
    if len(rows) != 81:
        raise ValueError("Incomplete paired materials")
    digests = [inputs.digest(r["path"]) for r in rows]
    checkpoint = folder / "baseline.json"
    if not checkpoint.exists():
        with measured(device=device) as resources:
            asyncio.run(baseline(rows))
        checkpoint.write_text(
            json.dumps(
                {
                    "resources": resources,
                    "digests": digests,
                    "revision": REVISION,
                    "records": [
                        {name: r[name] for name in ("adaptive", "fixed")} for r in rows
                    ],
                }
            )
            + "\n"
        )
    data = json.loads(checkpoint.read_text())
    if data["digests"] != digests or data["revision"] != REVISION:
        raise ValueError("Incompatible checkpoint")
    for row, observed in zip(rows, data["records"], strict=True):
        row.update(observed)
    with measured(device=device) as resources:
        challenger(rows)
    same = sum(r["replica"]["tokens"] == r["fixed"]["tokens"] for r in rows)
    report = {
        "schema_version": 1,
        "count": len(rows),
        "fixed_replica_exact": same,
        "revision": REVISION,
        "public_sources": ["AMI ES2004a", "FalAR test 1364 and 4094"],
        "vocabulary": {lang: terms(lang) for lang in CITIES},
        "voices": VOICES,
        "mcp": data["resources"],
        "diagnostic": resources,
        "summary": summarize(rows),
    }
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--asset-repo", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    run(args.folder, args.asset_repo, args.output, args.measure_device)
