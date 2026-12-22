"""Synthetic dependency faults and a separate live MCP restoration test."""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from context_migration import check_install
from disconnected_trial import network

from model_pool_mcp import service
from model_pool_mcp.catalog import candidate
from model_pool_mcp.contracts import Policy, PoolError
from model_pool_mcp.families import inventory
from model_pool_mcp.provision import verify_artifacts


def check(fault):
    e5 = candidate("e5-small")
    entries = [
        {**e5, "id": "chain", "estimated_peak_mib": 300, "requires": ["parent"]},
        {**e5, "id": "standalone", "estimated_peak_mib": 600},
        {**e5, "id": "parent", "capabilities": [], "requires": ["child"]},
        {**e5, "id": "child", "capabilities": []},
    ]
    if fault == "unknown":
        entries.pop()
    elif fault == "disabled":
        entries[-1]["status"] = "disabled"
    elif fault == "cycle":
        entries[-1]["requires"] = ["parent"]
    for entry in entries:
        entry["installed"] = not (entry["id"] == "child" and fault == "absent")
    ids = {m["id"]: m for m in entries}
    policy = Policy(exclude_models=["child"] if fault == "excluded" else [])
    refused = []
    with (
        patch.object(service, "catalog", return_value=entries),
        patch.object(service, "candidate", side_effect=lambda name: ids[name]),
        patch.object(service, "available_mib", return_value=16384),
        patch.object(
            service,
            "installed",
            side_effect=lambda model: (
                {"revision": "a" * 40} if model["installed"] else None
            ),
        ),
    ):
        try:
            choice = service.resolve("embed", "pt", rejected=refused, policy=policy)[0][
                "id"
            ]
        except PoolError as exc:
            choice = exc.code
        return {
            "ready": inventory(entries)["retrieval"]["embed"]["ready"],
            "choice": choice,
            "rejected": refused,
        }


MODEL = "gliner-multi"
DEP = "gliner-backbone"
REQUEST = {
    "capabilities": ["extract_entities"],
    "language": "en",
    "inputs": {
        "text": "Ana works at Acme in Lisbon.",
        "labels": ["person", "organization", "location"],
    },
    "policy": {"max_mib": 5200, "max_threads": 2, "max_steps": 4, "max_seconds": 90},
}


async def live():
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(
            os.environ, MODEL_POOL_HOME=home, MODEL_POOL_CONSUMER="dependency-test"
        ),
    ):
        files = Path(home) / "models"
        files.mkdir()
        original = HERE.parent / "artifacts/store/models"
        (files / MODEL).symlink_to((original / MODEL).resolve(strict=True))
        revisions = {}
        cases = {}
        async with server() as (client, protocol):
            for case, error in (
                ("absent", "model_unavailable"),
                ("excluded", "model_excluded"),
                ("restored", None),
            ):
                if case == "excluded":
                    (files / DEP).symlink_to((original / DEP).resolve(strict=True))
                    for name in (MODEL, DEP):
                        row = verify_artifacts(name)
                        require(row["status"] == "ok", "Artifact")
                        revisions[name] = row["revision"]
                req = {
                    **REQUEST,
                    "policy": {
                        **REQUEST["policy"],
                        "exclude_models": [DEP] if case == "excluded" else [],
                    },
                }
                info = await call(client, "capabilities", {})
                ready = info["families"]["language"]["extract_entities"]["ready"]
                pre = await call(client, "preview", {"request": req})
                node = pre["planning"]["graph"][0]
                out = await call(client, "analyze", {"request": req})
                execution = out["execution"]
                require(
                    home not in json.dumps([info, pre, out])
                    and not execution["generative_calls"],
                    "Privacy",
                )
                require(
                    ready == ([] if case == "absent" else [MODEL])
                    and pre["status"] == "preview"
                    and not pre["execution"]["steps"]
                    and node.get("unavailable") == error,
                    "Plan",
                )
                if error:
                    require(
                        out.get("error", {}).get("code") == error
                        and not out.get("result")
                        and not execution["models_loaded"]
                        and not execution["steps"],
                        "Denial",
                    )
                else:
                    require(
                        out["status"] == "ok"
                        and node["provider"]["id"] == MODEL
                        and node["comparison"]["admissible"][0]["dependencies"]
                        == [DEP],
                        "Identity",
                    )
                    op = out["operations"][0]
                    prov = op["provenance"]
                    require(
                        prov["model"] == MODEL
                        and prov["revision"] == revisions[MODEL]
                        and prov["dependencies"] == {DEP: revisions[DEP]},
                        "Provenance",
                    )
                    require(
                        any(
                            r["text"] == "Ana"
                            and r["label"] == "person"
                            and (r["start"], r["end"]) == (0, 3)
                            for r in op["result"]["entities"]
                        ),
                        "Span",
                    )
                cases[case] = {
                    "ready": ready,
                    "status": out["status"],
                    "error": error,
                    "loads": execution["models_loaded"],
                    "steps": execution["steps_used"],
                }
        return {"protocol": protocol, "revisions": revisions, "cases": cases}


def main(stage, wheel):
    require(stage in ("eligibility", "providerdeps"), "Stage")
    verify()
    isolation = network()
    installation = HERE / f"results/offline-{stage}.json"
    expected = json.loads(installation.read_text())["installation"]["candidate"][
        "wheel"
    ]
    count = check_install(wheel, expected)
    return {
        "protocol": LOCK,
        "isolation": isolation,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in ("check.py", "disconnected_trial.py", "context_migration.py")
        },
        "installation": digest(installation),
        "wheel": expected,
        "files": count,
        "faults": {
            k: check(k)
            for k in ("ok", "absent", "disabled", "unknown", "cycle", "excluded")
        },
        "live": asyncio.run(live()),
        "scope": "Two offline builds. Three-level faults use synthetic models in-process. GLiNER uses the real two-level dependency in one stdio session per build. The exclusion is request-scoped. The positive check is a smoke test of one span and provenance, not a quality evaluation.",
    }


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1], Path(sys.argv[2])), indent=2, allow_nan=False))
