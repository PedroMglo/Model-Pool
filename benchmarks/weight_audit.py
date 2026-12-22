"""Verify project-local model snapshots against the fixed passage and NER plans."""

import json
import os
from pathlib import Path
from unittest.mock import patch

from check import HERE, digest, require, verify
from disconnected_trial import network

from model_pool_mcp.catalog import candidate, installed
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal


def audit():
    verify()
    initial = network()
    files = {"passage-plan.json": "models", "multinerd-pt-plan.json": "pins"}
    root = HERE.parent / "artifacts"
    records = {}
    for path, field in files.items():
        for name, revision in json.loads((HERE / path).read_text())[field].items():
            research = name == "paraphrase-minilm"
            folder = root / ("benchmarks/research-store" if research else "store")
            with patch.dict(
                os.environ,
                MODEL_POOL_HOME=str(folder),
                MODEL_POOL_MINILM_RESEARCH=str(int(research)),
            ):
                model = candidate(name)
                before = installed(model)
                result = verify_artifacts(name)
                require(
                    before
                    and installed(model) == before
                    and result["status"] == "ok"
                    and result["revision"] == revision
                    and result["checks"]
                    and all(result["checks"].values()),
                    "Weight drift",
                )
                hashes = {k: before["sha256"][k] for k in model["files"]}
                records[name] = {
                    "revision": revision,
                    "store": "research" if research else "default",
                    "files": len(hashes),
                    "snapshot": seal(hashes),
                    "bytes": sum(
                        (folder / "models" / name / "snapshot" / k).stat().st_size
                        for k in hashes
                    ),
                }
    require(initial == network(), "Isolation")
    return {
        "adapter": digest(Path(__file__)),
        "plans": {k: digest(HERE / k) for k in files},
        "network": initial,
        "models": records,
        "scope": "Local snapshot files match their installation manifests and planned revisions at verification. Does not attest to upstream training or unobserved temporary changes.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2, allow_nan=False))
