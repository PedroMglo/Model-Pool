"""Preserve the interrupted prefix. No repeat, no charge of zero for unknown cost."""

import asyncio
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import image_index as trial
import image_index_score as scorer
from check import HERE, digest, require

STOP = 32
RESUME = HERE / "image-index-resume.json"
WORK = trial.WORK
ORIGINAL = trial.extract
SUMMARY = scorer.resources


def extract(out, cap, pin):
    run = out["execution"]
    if out["status"] != "ok" and run["models_loaded"] is None:
        require(
            not out.get("result")
            and not run["generative_calls"]
            and (run.get("peak_tree_rss_kib") or 0) <= trial.POLICY["max_mib"] * 1024,
            "Invalid refusal",
        )
        return {"error": out["error"]["code"], "loads_unknown": True}
    return ORIGINAL(out, cap, pin)


def receipt():
    root = WORK.parent
    log = root / "index-run.log"
    plan = root / "index-plan.json"
    require(
        digest(plan) == digest(trial.PLAN)
        and log.read_text().endswith("ValueError: Resource limits\n"),
        "Interruption",
    )
    require(
        (WORK / "31.json").stat().st_mtime <= log.stat().st_mtime
        and log.stat().st_mtime - plan.stat().st_mtime < 80,
        "First segment",
    )
    return {
        "original": digest(trial.PLAN),
        "adapter": digest(Path(__file__)),
        "log": digest(log),
        "prefix": {str(i): digest(WORK / f"{i}.json") for i in range(STOP)},
        "failed_index": STOP,
        "first_segment_seconds_bound": 80,
        "scope": "Image index 32 interrupted by the resource assertion. No persisted outputs or reliable cause for that case. No retry. Keep both arms as failures with missing times. Preserve every earlier descriptor. Resume at 33. Record null model counts on abstentions, still require one on successful calls. Charge a conservative 80 seconds to each budget for the entire original segment from plan to traceback. No exact timing for the interrupted case.",
    }


def resources(measurements):
    require(measurements[STOP]["seconds"] is None, "Unknown interrupted cost")
    stats = SUMMARY(measurements[:STOP] + measurements[STOP + 1 :])
    stats["measured"] = stats["n"]
    stats["n"] += 1
    stats["errors"]["adapter_interruption"] += 1
    stats["seconds_observed"] = stats["seconds"]
    stats["seconds"] = None
    stats["cold_seconds"] = [measurements[i]["seconds"] for i in (0, STOP + 1)]
    stats["unknown_loads_after_resume"] = sum(
        r["observed"].get("loads_unknown", False) for r in measurements[STOP + 1 :]
    )
    return stats


async def run(home):
    start = time.monotonic()
    pin = trial.plan()
    resume = receipt()
    require(
        pin == json.loads(trial.PLAN.read_text())
        and resume == json.loads(RESUME.read_text()),
        "Drift",
    )
    records = resume["prefix"].copy()
    require(
        set(p.name for p in WORK.iterdir()) == {f"{i}.json" for i in records},
        "Original prefix only",
    )
    failed = {
        k: {
            "observed": {"error": "adapter_interruption"},
            "seconds": None,
            "peak": None,
            "denied": False,
            "parity": [],
        }
        for k in trial.MODELS
    }
    failed["elapsed"] = resume["first_segment_seconds_bound"]
    with (WORK / f"{STOP}.json").open("x") as f:
        json.dump(failed, f)
    records[str(STOP)] = digest(WORK / f"{STOP}.json")
    (home / trial.MARK).touch()
    private = [trial.MARK, str(home), str(HERE.parent)]
    with (
        ZipFile(trial.coco.checked(trial.coco.IMAGES)) as archive,
        patch.object(trial, "extract", extract),
    ):
        async with trial.connect({}, private) as client:
            overhead = time.monotonic() - start
            path = home / "sample.jpg"
            for i, (name, sha) in enumerate(trial.population()):
                if i <= STOP:
                    continue
                t = time.monotonic()
                raw = archive.read("val2017/" + name)
                require(hashlib.sha256(raw).hexdigest() == sha, "JPEG drift")
                path.write_bytes(raw)
                token = trial.grant(path, ttl=pin["case_seconds"])["file_ref"]
                try:
                    row = {}
                    for key in list(trial.MODELS)[:: 1 if i % 2 == 0 else -1]:
                        row[key] = await trial.measure(
                            client, token, key, pin, i % 64 == 0, private
                        )
                finally:
                    trial.revoke(token)
                row["elapsed"] = time.monotonic() - t
                with (WORK / f"{i}.json").open("x") as f:
                    json.dump(row, f, allow_nan=False)
                records[str(i)] = digest(WORK / f"{i}.json")
    require(pin == trial.plan() and receipt() == resume, "Final drift")
    with (WORK / "seal").open("x") as f:
        json.dump(
            {
                "plan": digest(trial.PLAN),
                "hashes": records,
                "overhead": overhead + resume["first_segment_seconds_bound"],
                "resume": digest(RESUME),
            },
            f,
            sort_keys=True,
        )


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "plan":
        print(json.dumps(receipt(), indent=2))
    elif action == "run":
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "models").mkdir()
            for model in trial.MODELS.values():
                (folder / "models" / model).symlink_to(
                    (HERE.parent / "artifacts/store/models" / model).resolve(
                        strict=True
                    )
                )
            with patch.dict(os.environ, MODEL_POOL_HOME=tmp, XDG_RUNTIME_DIR=tmp):
                asyncio.run(run(folder))
    elif action == "score":
        require(
            json.loads((WORK / "seal").read_text())["resume"] == digest(RESUME)
            and json.loads(RESUME.read_text()) == receipt(),
            "Resume drift",
        )
        with patch.object(scorer, "resources", resources):
            print(
                json.dumps(
                    {**scorer.score(), "continuation": digest(RESUME)},
                    indent=2,
                    allow_nan=False,
                )
            )
    else:
        raise ValueError("Action")
