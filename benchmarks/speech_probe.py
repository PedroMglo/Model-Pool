"""Repeat a synthetic acceptance prompt, separating decoder settings and thread caps."""

import base64
import json
import subprocess
from collections import Counter
from pathlib import Path

from check import LOCK, digest, require
from disconnected_trial import network

from model_pool_mcp.contracts import Request
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.service import execute


def probe():
    isolated = network()
    wav = subprocess.check_output(
        [
            "espeak-ng",
            "-s",
            "140",
            "--stdout",
            "Please send the invoice to the office before Friday morning.",
        ]
    )
    audio = base64.b64encode(wav).decode()
    outcomes = []
    for i in range(5):
        for threads in (16, 1):
            for mode in ("adaptive", "fixed") if i % 2 == 0 else ("fixed", "adaptive"):
                req = Request(
                    capabilities=["transcribe"],
                    language="en",
                    inputs={
                        "file_type": "wav",
                        "file_b64": audio,
                        "speech_decoding": mode,
                    },
                    policy={"max_threads": threads},
                )
                out = execute(req)
                ex = out["execution"]
                segments = (out.get("result") or {}).get("segments", [])
                text = " ".join(s["text"] for s in segments).casefold()
                require(
                    ex["generative_calls"] == 0 and ex["models_loaded"] in (1, None),
                    "Speech",
                )
                outcomes.append(
                    {
                        "mode": mode,
                        "max_threads": threads,
                        "status": out["status"],
                        "error": (out.get("error") or {}).get("code"),
                        "traced": bool(out.get("result_evidence")),
                        "contains_target": "invoice" in text,
                        "has_alphanumeric": any(c.isalnum() for c in text),
                        "length": len(text),
                        "signature": seal(segments),
                        "elapsed_ms": ex["elapsed_ms"],
                    }
                )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "engine": fingerprint(),
        "isolation": isolated,
        "input": seal(audio),
        "scope": "Diagnostic repetitions on the same synthetic phrase in fresh workers. No independent quality estimate.",
        "outcomes": outcomes,
        "statuses": dict(Counter(r["status"] for r in outcomes)),
    }


if __name__ == "__main__":
    print(json.dumps(probe(), indent=2, allow_nan=False))
