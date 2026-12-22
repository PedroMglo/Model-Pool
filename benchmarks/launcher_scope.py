"""Offline acceptance probe for two resident launchers sharing both encoders."""

import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import bitext
from check import HERE, LOCK, digest, require, verify
from delivery import payload, read, tree
from disconnected_trial import network
from isolation_probe import connect, request

import model_pool_mcp
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

LEFT = [
    "O arquivo municipal fecha à sexta-feira.",
    "Substituir a bateria do telefone.",
    "O comboio parte às nove horas.",
]
RIGHT = [
    "Replace the phone battery.",
    "The train leaves at nine o'clock.",
    "The municipal archive closes on Friday.",
]
EXPECTED = [[0, 2], [1, 0], [2, 1]]
BUDGET = {
    "max_seconds": 60,
    "max_mib": 3500,
    "max_steps": 3,
    "max_threads": 1,
    "exclude_models": [],
}


def refusal(out, code):
    charged = ["align", "embed"] if code == "model_excluded" else []
    require(
        out["error"]["code"] == code
        and not out.get("result")
        and not out.get("result_evidence")
        and out["execution"]["models_loaded"] == 0
        and out["execution"]["generative_calls"] == 0
        and out["failure_trace"]["charged_steps"] == charged,
        code,
    )
    return {"code": code, "charged_steps": charged, "loads": 0}


async def exercise(session, refs, foreign, allowed, denied):
    info = await session.tool("capabilities")
    role = info["families"]["retrieval"]["embed"]
    require(
        set(role["providers"]) == set(bitext.ENCODERS)
        and role["ready"] == [allowed]
        and info["admission"]["exclude_models"] == [denied],
        "Discovery",
    )
    args = {"file_refs": refs, "inputs": {}, "policy": BUDGET}
    req = {"capabilities": ["align"], **args}
    plan = await session.tool("preview", request=req)
    require(
        plan["status"] == "preview"
        and not plan["execution"]["models_loaded"]
        and [
            n["provider"]["id"]
            for n in plan["planning"]["graph"]
            if n["capability"] == "embed"
        ]
        == [allowed, allowed],
        "Preview",
    )
    outputs = [await session.tool("analyze", request=req)]
    for prompt in bitext.PROMPTS:
        outputs.append(
            await session.tool(
                "ask", instruction=prompt, presentation="diagnostic", **args
            )
        )
    outputs.append(await asyncio.to_thread(bitext.cli, req))
    checked = [bitext.check(o, LEFT, RIGHT, [allowed], "reciprocal") for o in outputs]
    require(all(row["links"] == EXPECTED for row in checked), "Unexpected alignment")
    blocked = {**req, "policy": {**BUDGET, "exclude_models": [allowed]}}
    denials = [
        refusal(await session.tool("analyze", request=blocked), "model_excluded"),
        refusal(await asyncio.to_thread(bitext.cli, blocked), "model_excluded"),
        refusal(
            await session.tool("analyze", request=request(foreign)), "invalid_reference"
        ),
    ]
    count = await session.tool("analyze", request=request(refs[0]))
    require(
        count["status"] == "ok"
        and count["result"]["words"] == len(" ".join(LEFT).split())
        and count["result_evidence"]
        and not count["execution"]["models_loaded"]
        and not count["execution"]["generative_calls"],
        "Deterministic count",
    )
    return {
        "engine": fingerprint(),
        "blocked": denied,
        "ready": allowed,
        "revision": bitext.PINS[allowed],
        "matches_per_call": len(EXPECTED),
        "interfaces": ["analyze", "ask-pt", "ask-en", "cli"],
        "loads": [row["loads"] for row in checked],
        "refused_before_inference": denials,
        "words": count["result"]["words"],
    }


async def run(home):
    scopes = [
        {"MODEL_POOL_CONSUMER": f"review-{i}", "MODEL_POOL_EXCLUDE_MODELS": denied}
        for i, denied in enumerate(reversed(bitext.ENCODERS))
    ]
    refs = [[], []]
    try:
        for i, settings in enumerate(scopes):
            with patch.dict(os.environ, **settings):
                for j, lines in enumerate([LEFT, RIGHT]):
                    path = home / f"{i}-{j}.txt"
                    path.write_text("\n".join(lines))
                    refs[i].append(grant(path, ttl=600)["file_ref"])
        private = [str(home), *refs[0], *refs[1]]
        rows = []
        async with connect(scopes[0], private) as a, connect(scopes[1], private) as b:
            for i, session in enumerate((a, b)):
                with patch.dict(os.environ, **scopes[i]):
                    rows.append(
                        await exercise(
                            session,
                            refs[i],
                            refs[1 - i][0],
                            bitext.ENCODERS[i],
                            bitext.ENCODERS[1 - i],
                        )
                    )
        require(rows[0]["engine"] != rows[1]["engine"], "Scope fingerprints")
        return rows
    finally:
        for tokens, settings in zip(refs, scopes, strict=True):
            with patch.dict(os.environ, **settings):
                for token in tokens:
                    revoke(token)


def main(wheel):
    initial = network()
    verify()
    package = Path(model_pool_mcp.__file__).parent
    receipt = read(HERE / "results/offline-launchpolicy.json")
    require(
        package.is_relative_to(Path(sys.prefix))
        and digest(wheel) == receipt["installation"]["candidate"]["wheel"]
        and tree(package)
        == {
            k.removeprefix("model_pool_mcp/"): v
            for k, v in payload(wheel).items()
            if k.startswith("model_pool_mcp/")
        },
        "Installed package",
    )
    with (
        bitext.store(bitext.ENCODERS) as home,
        patch.dict(os.environ, XDG_RUNTIME_DIR=str(home)),
    ):
        for name in bitext.ENCODERS:
            info = verify_artifacts(name)
            require(
                info["status"] == "ok" and info["revision"] == bitext.PINS[name],
                "Weights",
            )
        results = asyncio.run(run(home))
    require(initial == network(), "Network")
    return {
        "scope": "Two local stdio processes, sequential calls, shared store, synthetic PT/EN input. Product regression only.",
        "protocol": LOCK,
        "wheel": digest(wheel),
        "network": initial,
        "cases": seal([LEFT, RIGHT, EXPECTED]),
        "budget": BUDGET,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "launcher_scope.py",
                "isolation_probe.py",
                "bitext.py",
                "olm_review.py",
                "retrieval_diagnostic.py",
                "disconnected_trial.py",
                "delivery.py",
                "rebuild_wheel.py",
                "check.py",
            )
        },
        "consumers": results,
    }


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1])), indent=2, sort_keys=True))
