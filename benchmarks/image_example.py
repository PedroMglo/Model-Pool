"""Exercise the standalone consumer, checking positions against the second index."""

import asyncio
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import image_ties as study
from check import HERE, digest, require, server

from examples.offline_image_search import order, search

trial = study.trial


def replay():
    seal = json.loads((study.WORK / "seal").read_text())
    require(seal["plan"] == digest(study.PLAN), "Plan")
    descriptors = []
    for i in range(trial.SIZE):
        path = study.WORK / f"{i}.json"
        require(seal["hashes"][str(i)] == digest(path), "Snapshot")
        row = json.loads(path.read_text())
        d = row["embed_image"]["observed"]
        labels = set(row["detect_objects"]["observed"].get("labels", []))
        descriptors.append((d["id"], d["vector"], labels))
    labels = [s[2] for s in descriptors]
    cosines = [
        [
            trial.math.fsum(a * b for a, b in zip(u[1], v[1], strict=True))
            for v in descriptors
        ]
        for u in descriptors
    ]
    for i in range(trial.SIZE):
        positions = [i, *[j for j in range(trial.SIZE) if j != i]]
        ordering = order([descriptors[j] for j in positions])
        require(
            [positions[j] for j in ordering] == study.ranks(i, labels, cosines)["ties"],
            "Ranking",
        )
    return descriptors


async def run():
    network = trial.network()
    descriptors = replay()
    subset = [
        0,
        3,
        2,
        1,
        next(i for i, d in enumerate(descriptors) if not d[2] and i >= 4),
    ]
    expected = order([descriptors[i] for i in subset])
    require(expected != list(range(1, len(subset))), "Trivial example order")
    refs = []
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(os.environ, MODEL_POOL_HOME=tmp),
    ):
        home = Path(tmp)
        (home / "models").mkdir()
        for model in trial.MODELS.values():
            (home / "models" / model).symlink_to(
                (HERE.parent / "artifacts/store/models" / model).resolve(strict=True)
            )
        async with server() as (session, protocol):
            try:
                with ZipFile(trial.coco.checked(trial.coco.IMAGES)) as archive:
                    for i in subset:
                        name, sha = study.population()[i]
                        path = home / f"{i}.jpg"
                        path.write_bytes(archive.read("val2017/" + name))
                        require(digest(path) == sha, "Input")
                        refs.append(trial.grant(path)["file_ref"])
                output = await search(session, refs)
                require(
                    output["status"] == "ok"
                    and output["ranking"] == expected
                    and len(output["trace"]) == 2 * len(refs),
                    "Consumer result",
                )
                require(all(s not in json.dumps(output) for s in (tmp, *refs)), "Leak")
                trial.revoke(refs[0])
                refused = await search(session, refs)
                require(
                    refused["status"] == "abstain" and "ranking" not in refused,
                    "Revocation",
                )
            finally:
                for ref in refs:
                    trial.revoke(ref)
        return {
            "adapter": digest(Path(__file__)),
            "consumer": digest(HERE.parent / "examples/offline_image_search.py"),
            "source": digest(HERE / "results/image-ties.json"),
            "engine": trial.fingerprint(),
            "network": network,
            "protocol": protocol,
            "replayed": len(descriptors),
            "live": subset,
            "ranking": expected,
            "evidence": sum(bool(r.get("evidence")) for r in output["trace"]),
            "empty_detections": sum(
                r.get("reason") == "empty_result" for r in output["trace"]
            ),
            "revoked": refused["status"],
            "promotion": False,
        }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), sort_keys=True, indent=2))
