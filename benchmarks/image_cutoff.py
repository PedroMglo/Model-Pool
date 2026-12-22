"""Audit exact prefixes and the number of analyses for a single uncached query."""

import asyncio
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import image_example as baseline
from check import HERE, digest, require, server

from examples import selective_image_search as client

study = baseline.study
trial = study.trial


def replay(descriptors):
    n = len(descriptors)
    rows = {}
    for k in (1, 3, 10, 16):
        costs = []
        for i in range(n):
            sample = [descriptors[(i + j) % n] for j in range(17)]
            expected = baseline.order(sample)[:k]
            selected = client.groups([d[2] for d in sample], k)
            indices = client.needed(selected)
            require(len(indices) == len(set(indices)), "Repeated analysis")
            vectors = {j: sample[j][:2] for j in indices}
            require(client.resolve(selected, vectors, k) == expected, "Wrong prefix")
            costs.append(len(indices))
        rows[k] = {
            "matched": len(costs),
            "detections": n * 17,
            "embeddings": sum(costs),
            "no_embedding": costs.count(0),
            "all_embeddings": costs.count(17),
            "saved": n * 17 - sum(costs),
            "exhaustive": n * 34,
        }
    return rows


async def probe(session, home, archive, descriptors, start, budget, expected_status):
    refs = []
    try:
        for i in range(start, start + 5):
            name, sha = study.population()[i]
            path = home / f"{i}.jpg"
            path.write_bytes(archive.read("val2017/" + name))
            require(digest(path) == sha, "Image")
            refs.append(trial.grant(path)["file_ref"])
        output = await client.search(session, refs, k=1, max_analyses=budget)
        require(output["status"] == expected_status, "Unexpected decision")
        require(all(s not in json.dumps(output) for s in (str(home), *refs)), "Leak")
        trace = output["trace"]
        require(len(trace) <= budget, "Budget")
        require(
            all(e.get("evidence") or e.get("reason") == "empty_result" for e in trace),
            "Evidence",
        )
        if expected_status == "ok":
            expected = baseline.order(descriptors[start : start + 5])[:1]
            require(output["ranking"] == expected, "Live ranking")
        else:
            require(
                "ranking" not in output and output["reason"] == "budget",
                "Budget refusal",
            )
        trial.revoke(refs[0])
        denied = await client.search(session, refs)
        require(denied["status"] == "abstain" and "ranking" not in denied, "Revocation")
        return {
            "start": start,
            "budget": budget,
            "status": expected_status,
            "ranking": output.get("ranking"),
            "revoked": denied["status"],
            "calls": len(trace),
            "empty": sum(e.get("reason") == "empty_result" for e in trace),
            "embedded": [e["image"] for e in trace if e["operation"] == "embed_image"],
        }
    finally:
        for ref in refs:
            trial.revoke(ref)


async def main():
    network = trial.network()
    descriptors = baseline.replay()
    rows = replay(descriptors)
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
        async with server() as (session, version):
            with ZipFile(trial.coco.checked(trial.coco.IMAGES)) as archive:
                live = [
                    await probe(session, home, archive, descriptors, *case)
                    for case in [
                        (5, 5, "ok"),
                        (0, 8, "ok"),
                        (0, 7, "abstain"),
                        (43, 10, "ok"),
                    ]
                ]
    require([r["calls"] for r in live] == [5, 8, 5, 10], "Analysis count")
    require(live[1]["embedded"] == [0, 1, 4] and live[-1]["empty"] >= 1, "Ties")
    result = {
        "source": digest(HERE / "results/image-ties.json"),
        "files": {
            f: digest(HERE.parent / f)
            for f in (
                "benchmarks/image_cutoff.py",
                "benchmarks/image_example.py",
                "examples/offline_image_search.py",
                "examples/selective_image_search.py",
            )
        },
        "engine": trial.fingerprint(),
        "network": network,
        "protocol": version,
        "scope": "Post hoc. Each query against the next 16 images in circular hash order, no cache. Per-query call counts only. No timing or new quality estimate. Live controls use four candidates.",
        "replay": rows,
        "live": live,
        "promotion": False,
    }
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    asyncio.run(main())
