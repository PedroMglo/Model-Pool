"""Diagnostic only. Check both direct strings and granted files against known lines."""

import itertools
import json
import os
import tempfile
from pathlib import Path
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from zone_replay import apply
from zone_review import WORK, wheel

import model_pool_mcp
from model_pool_mcp.contracts import AskRequest, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import execute

BREAKS = ["\n", "\r\n", "\r", "\u2028", "\u2029", "\u0085"]
END = ["", *BREAKS]
BASE = ["Revisão", "", "東京", "café"]


def trial():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "zone-review", "Consumer")
    initial = network()
    key = "lineproof"
    installed = Path(model_pool_mcp.__file__).parent
    with ZipFile(wheel(key)) as package:
        members = [
            k
            for k in package.namelist()
            if k.startswith("model_pool_mcp/") and k.endswith((".py", ".json"))
        ]
        require(
            len(members) == 56
            and all(
                package.read(k) == (installed.parent / k).read_bytes() for k in members
            ),
            "Wheel",
        )
    stats = {"equal": 0, "blank": 0, "replace": 0}
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        for i, (sep1, sep2, tail1, tail2) in enumerate(
            itertools.product(BREAKS, BREAKS, END, END)
        ):
            a = sep1.join(BASE) + tail1
            cases = {
                "equal": (sep2.join(BASE) + tail2, BASE),
                "blank": (sep2.join(BASE) + (tail2 or sep2) * 2, BASE + [""]),
                "replace": (
                    sep2.join([*BASE[:-1], "chá"]) + tail2,
                    [*BASE[:-1], "chá"],
                ),
            }
            for name, (b, target) in cases.items():
                direct = execute(
                    Request(capabilities=["compare"], inputs={"texts": [a, b]})
                )
                refs = []
                try:
                    for side, body in enumerate([a, b]):
                        p = Path(tmp) / f"{side}.txt"
                        p.write_bytes(body.encode())
                        refs.append(grant(p)["file_ref"])
                    files = ask(
                        AskRequest(
                            instruction=(
                                "Compara os ficheiros" if i % 2 else "Compare the files"
                            ),
                            file_refs=refs,
                            inputs={},
                            presentation="diagnostic",
                        )
                    )
                finally:
                    for ref in refs:
                        revoke(ref)
                for out in (direct, files):
                    run = out["execution"]
                    require(
                        out["status"] == "ok"
                        and run["steps"] == ["compare"]
                        and run["models_loaded"] == run["generative_calls"] == 0,
                        "Execution",
                    )
                diff = files["result"]
                edits = diff["changes"]
                require(
                    diff == direct["result"]
                    and not diff["truncated"]
                    and diff["count"] == len(edits) == int(name != "equal")
                    and apply(a, edits, "before", "after") == target
                    and apply(b, edits, "after", "before") == BASE,
                    "Unexpected patch",
                )
                stats[name] += 1
    require(initial == network(), "Isolation")
    return {
        "protocol": LOCK,
        "scope": "Generated text through local Python entry points. No transport or external qualification claim.",
        "adapter": digest(HERE / "line_endings.py"),
        "replay": digest(HERE / "zone_replay.py"),
        "engine": fingerprint(),
        "wheel": digest(wheel(key)),
        "network": initial,
        "breaks": [s.encode().hex() for s in BREAKS],
        "ending_choices": len(END),
        "pairs": stats,
        "calls": 2 * sum(stats.values()),
    }


if __name__ == "__main__":
    print(json.dumps(trial(), indent=2))
