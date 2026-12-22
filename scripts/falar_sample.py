"""Explicit online preparation of a bounded FalAR research sample. No inference."""

import hashlib
import json
import subprocess
from pathlib import Path

REVISION = "2a48bad7c7a2248fbb38fdaddceb55a0c0f20d56"
FOLDER = Path(__file__).resolve().parents[1] / "artifacts/falar"


def get(url):
    return subprocess.check_output(
        [
            "curl",
            "-fsS",
            "--retry",
            "3",
            "--max-time",
            "45",
            "--max-filesize",
            "4000000",
            url,
        ]
    )


def prepare():
    FOLDER.mkdir(parents=True, exist_ok=True)
    records = []
    speakers = set()
    for split, size in [("dev", 7337), ("test", 16376)]:
        for i in range(6):
            offset = size * (i * 2 + 1) // 12
            url = f"https://datasets-server.huggingface.co/rows?dataset=inesc-id%2FFalAR&config=default&split={split}&offset={offset}&length=2"
            rows = json.loads(get(url))["rows"]
            if len(rows) != 2:
                raise ValueError("Incomplete FalAR slice")
            for item in rows:
                row = item["row"]
                idx = item["row_idx"]
                if idx not in (offset, offset + 1) or not row["wrd"].strip():
                    raise ValueError("Missing or unexpected reference")
                speakers.add(row["speaker_id"])
                path = FOLDER / f"{split}-{idx}.wav"
                src = row["wav"][0]["src"]
                if not src.startswith(
                    "https://datasets-server.huggingface.co/cached-assets/inesc-id/FalAR/--/"
                    + REVISION
                    + "/"
                ):
                    raise ValueError("Unexpected FalAR source revision")
                if not path.exists():
                    audio = get(src)
                    if not audio.startswith(b"RIFF") or audio[8:12] != b"WAVE":
                        raise ValueError("Expected WAV")
                    path.write_bytes(audio)
                records.append(
                    {
                        "split": split,
                        "index": idx,
                        "seconds": row["duration"],
                        "ref": row["wrd"],
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    }
                )
            print(split, i, flush=True)
    (FOLDER / "sample.json").write_text(
        json.dumps(
            {"revision": REVISION, "speakers": len(speakers), "records": records}
        )
    )


if __name__ == "__main__":
    prepare()
