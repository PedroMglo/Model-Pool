"""Cross-wheel replay of CLI selections and isolated tests on copies of aggregates."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import fitcost as f
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network

from model_pool_mcp.qualification import read_record, seal


def probe(home, mode):
    rows = []
    for group in f.groups():
        if group["study"] != "link-cost":
            continue
        for arm in ("assignment", "e5-small", "paraphrase-minilm"):
            data = read_record(f.path(group["methods"][arm])).model_dump(mode="json")
            if arm == "assignment" and mode != "complete":
                data["decisions"] = None
            if arm == "paraphrase-minilm" and mode == "mismatch":
                d = data["decisions"]
                d["unambiguous"] += 1
                d["selected_correctly"] += 1
            path = home / (seal(data) + ".json")
            path.write_text(json.dumps(data))
            rows.append(path)
    require(len(rows) == 9, "Sample")
    limits = {"minimum_coverage": 0.5, "score_limit": 0.5}
    args = json.dumps(limits) if mode != "invalid" else "null"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "model_pool_mcp.cli",
            "qualification",
            "--select",
            args,
            *rows,
        ],
        env={**os.environ, "MODEL_POOL_HOME": str(home)},
        check=False,
        capture_output=True,
        timeout=60,
    )
    require(str(home).encode() not in proc.stdout + proc.stderr, "Path disclosure")
    if proc.returncode:
        require(
            proc.returncode == 1
            and not proc.stdout
            and json.loads(proc.stderr)
            == {"error": "invalid_request", "message": "Invalid request"},
            "Error",
        )
        return {"rejected": True}
    out = json.loads(proc.stdout)["selection"]
    require(not proc.stderr and out["mode"] == "offline_only", "Selection")
    return {"rejected": False, "choice": out["choice"]}


def audit(stage, wheel):
    verify()
    require(stage in ("fitcost", "peercheck"), "Stage")
    receipt = HERE / f"results/offline-{stage}.json"
    expected = f.read(receipt)["installation"]["candidate"]["wheel"]
    count = check_install(wheel, expected)
    original = f.read(HERE / "results/fitcost.json")
    require(
        original["plan"] == digest(f.PLAN)
        and digest(f.ROOT / "choices.seal") == original["seal"]
        and f.read(f.ROOT / "choices.seal")
        == {"plan": original["plan"], "predictions": digest(f.ROOT / "choices.json")},
        "Seal",
    )
    trials = {}
    with tempfile.TemporaryDirectory() as home:
        for mode in ("complete", "missing", "mismatch", "invalid"):
            trials[mode] = probe(Path(home), mode)
        require(
            not trials["complete"]["rejected"]
            and trials["missing"]["choice"] in f.SINGLES
            and trials["invalid"]["rejected"],
            "Controls",
        )
        require(
            trials["mismatch"]["rejected"] == (stage == "peercheck"),
            "Known discrepancy",
        )
    calls = 0
    if stage == "peercheck":
        with tempfile.TemporaryDirectory() as home:
            for (held, peers), saved in zip(
                f.split(f.groups()), f.read(f.ROOT / "choices.json"), strict=True
            ):
                require(held["origin"] == saved["origin"], "Alignment")
                paths = [f.path(v) for peer in peers for v in peer["methods"].values()]
                for k, profile in f.PROFILES.items():
                    limits = {**profile, "score_limit": f.SCORES[held["metric"]]}
                    require(
                        f.invoke(paths, limits, home) == saved["predictions"][k],
                        "Drift",
                    )
                    calls += 1
    return {
        "protocol": LOCK,
        "stage": stage,
        "adapter": digest(Path(__file__)),
        "helper": digest(HERE / "fitcost.py"),
        "installation": digest(receipt),
        "wheel": expected,
        "files": count,
        "network": network(),
        "trials": trials,
        "unchanged_replays": calls,
        "original": digest(HERE / "results/fitcost.json"),
    }


if __name__ == "__main__":
    print(json.dumps(audit(sys.argv[1], Path(sys.argv[2])), indent=2, allow_nan=False))
