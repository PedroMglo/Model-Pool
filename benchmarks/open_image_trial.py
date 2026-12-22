"""Evaluate the frozen COCO retrieval methods on held-out Open Images photographs."""

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import image_ties as study
import open_image_source as source
from check import HERE, digest, require
from horizon_trial import save

trial = study.trial
PLAN = HERE / "open-image-plan.json"
WORK = source.ROOT / "predictions"


def population():
    return sorted(
        json.loads(source.FILES.read_text())["images"].items(), key=lambda item: item[1]
    )


def plan():
    info = source.inventory()
    require(info == json.loads(source.FILES.read_text()), "Inventory drift")
    with patch.object(trial, "population", population):
        pin = study.plan()
    for name in (
        "open_image_source.py",
        "open_image_score.py",
        "open_image_trial.py",
        "image_cutoff_score.py",
        "image_cutoff.py",
        "image_example.py",
    ):
        pin["helpers"][name] = digest(HERE / name)
    pin.update(
        consumers={
            name: digest(HERE.parent / "examples" / name)
            for name in ("offline_image_search.py", "selective_image_search.py")
        },
        eligible=info["eligible"],
        dataset=digest(source.FILES),
        license=source.LICENSE,
        scope="Supplementary transfer to Open Images validation. First 256 distinct author profiles after eligibility and hash ordering. Rank JPEG hashes ascending. Every image queried against the other 255. No visual annotations until all outputs are sealed. Shared candidates, single source. No automatic promotion.",
        truth="Positive human-verified image labels for boxable classes. Jaccard on distinct classes, zero credit if no relevant candidate. Sensitivity drops Person only from truth and person only from detections. No matching between label spaces.",
        short="Also compare the first result against the next 16 images in circular order, charge per-query extraction counts without cache at k=1,3,10,16. Compare labels with abstention and filling empty rankings with first input. No latency extrapolation.",
        trace="Record linked evidence on delivery and matching failure code and phase on abstention. Preserve unknown model loads. Missing embedding invalidates the selective equivalence comparison.",
    )
    return pin


class Observer:
    def __init__(self, client):
        self.client = client
        self.trace = None

    async def tool(self, name, **args):
        reply = await self.client.tool(name, **args)
        if name == "analyze" and not args["request"]["policy"].get("exclude_models"):
            cap = args["request"]["capabilities"][0]
            if reply["status"] == "ok":
                refs = reply["result_evidence"]
                ids = {e["id"] for e in reply["evidence"] if e["capability"] == cap}
                self.trace = bool(
                    len(refs) == 1 and all(v and set(v) <= ids for v in refs.values())
                )
            else:
                failure = reply.get("failure_trace", {})
                self.trace = bool(
                    failure.get("phase")
                    and failure.get("code") == reply["error"]["code"]
                )
        return reply


async def run(home):
    start = time.monotonic()
    pin = plan()
    require(pin == json.loads(PLAN.read_text()), "Plan drift")
    WORK.mkdir()
    (home / trial.MARK).touch()
    private = [trial.MARK, str(home), str(HERE.parent)]
    records = {}
    async with trial.connect({}, private) as client:
        caps = (await client.tool("capabilities"))["contracts"]
        require(set(trial.MODELS) <= set(caps), "Capabilities")
        overhead = time.monotonic() - start
        path = home / "sample.jpg"
        for index, (key, sha) in enumerate(population()):
            before = time.monotonic()
            path.write_bytes((source.ROOT / "photos" / (key + ".jpg")).read_bytes())
            require(digest(path) == sha, "Image drift")
            token = trial.grant(path, ttl=pin["case_seconds"])["file_ref"]
            try:
                row = {}
                for cap in list(trial.MODELS)[:: 1 if index % 2 == 0 else -1]:
                    watched = Observer(client)
                    result = await trial.measure(
                        watched, token, cap, pin, index % 64 == 0, private
                    )
                    row[cap] = {**result, "trace": watched.trace}
            finally:
                trial.revoke(token)
            row["elapsed"] = time.monotonic() - before
            target = WORK / f"{index}.json"
            save(target, row)
            records[str(index)] = digest(target)
            if index % 16 == 0:
                print(index + 1, source.SIZE, flush=True)
    require(pin == plan(), "Final drift")
    save(WORK / "seal", {"plan": digest(PLAN), "hashes": records, "overhead": overhead})


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "models").mkdir()
        for name in trial.MODELS.values():
            (folder / "models" / name).symlink_to(
                (HERE.parent / "artifacts/store/models" / name).resolve(strict=True)
            )
        with (
            patch.dict(os.environ, MODEL_POOL_HOME=tmp, XDG_RUNTIME_DIR=tmp),
            patch.object(trial, "extract", study.resume.extract),
        ):
            if sys.argv[1:] == ["pin"]:
                save(PLAN, plan())
            else:
                require(sys.argv[1:] == ["run"], "pin | run")
                asyncio.run(run(folder))
