"""Combine paired MCP run logs. Publish aggregate metrics only."""

import json
from pathlib import Path

from falar_sample import FOLDER, REVISION

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/pt-speech-results.json"
PROVIDERS = {"trim": "whisper-base", "small": "whisper-small", "ep": "whisper-ep-x"}


def read(variant, split):
    data = json.loads((FOLDER.parent / f"{variant}-{split}.json").read_text())
    assert data["split"] == split
    assert data["dataset"] == ("espeak-ng" if split == "synthetic" else REVISION)
    assert len(data["runs"]) == (3 if split == "synthetic" else 12)
    return data


def aggregate(data):
    runs = data["runs"]
    assert len({x["row"] for x in runs}) == len(runs)
    return {
        "n": len(runs),
        **{k: v for k, v in data.items() if k not in ("dataset", "split", "runs")},
        "edits": sum(x["edits"] for x in runs),
    }


def summarize():
    sample = json.loads((FOLDER / "sample.json").read_text())
    assert sample["revision"] == REVISION
    if (FOLDER.parent / "base-test.json").is_file():
        previous = {s: aggregate(read("base", s)) for s in ("dev", "test")}
    else:
        historical = json.loads(REPORT.read_text())
        assert historical["revision"] == REVISION
        previous = historical["baseline_041"]
    report = {
        "source": "https://huggingface.co/datasets/inesc-id/FalAR",
        "revision": REVISION,
        "speakers": sample["speakers"],
        "baseline_041": previous,
        "providers": [],
    }
    for variant, name in PROVIDERS.items():
        revision = read(variant, "test")["runs"][0]["revision"]
        item = {"id": name, "revision": revision}
        for split in ("dev", "test", "synthetic"):
            data = read(variant, split)
            current = data["runs"]
            original = read("trim", split)["runs"]
            assert [(x["row"], x["words"]) for x in current] == [
                (x["row"], x["words"]) for x in original
            ]
            assert all(
                x["revision"] == revision and x["model"] == name for x in current
            )
            item[split] = {
                **aggregate(data),
                "improved_vs_base_vad": sum(
                    x["edits"] < y["edits"]
                    for x, y in zip(current, original, strict=True)
                ),
                "worse_vs_base_vad": sum(
                    x["edits"] > y["edits"]
                    for x, y in zip(current, original, strict=True)
                ),
            }
        report["providers"].append(item)
        print(name, item["test"])
    REPORT.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    summarize()
