"""Reconcile the public AMI report without access to recordings or words."""

import hashlib
import json

import ami_asr as asr
from additional_records import case_budget, trial
from ami_center import MODES, REPORT, SECONDS, layout
from ami_center_score import summary
from check import HERE, LOCK, digest, require
from media_inventory import AMI_HASH

from model_pool_mcp.qualification import Resources, Scope, seal


def audit(data):
    pin = data["receipt"]
    items = layout()
    raw = (
        json.dumps({**pin, "items": items}, indent=2, sort_keys=True, allow_nan=False)
        + "\n"
    )
    require(
        pin["protocol"] == LOCK
        and pin["index"] == digest(asr.INDEX)
        and pin["annotations"] == AMI_HASH
        and pin["seconds"] == SECONDS
        and pin["policy"] == asr.POLICY
        and pin["prompts"] == asr.PROMPTS
        and pin["archive"]
        == json.loads((HERE / "results/delivery-sessiontime.json").read_bytes())[
            "archive"
        ]
        and pin["network"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and data["population"] == seal(items)
        and data["plan"]
        == hashlib.sha256(raw.encode()).hexdigest()
        == "1b9df8624a2a35cf7d594204ad408feeda0650f2e23b568918463118567ba6ac"
        and data["scoring"]
        == {
            k: digest(HERE / k)
            for k in ("ami_center_score.py", "ocw_score.py", "paired.py")
        }
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "AMI source drift",
    )
    rows = data["rows"]
    require(
        data["events"] == {"started": 83, "cli": 10, "worker": 70, "server": 3}
        and len(rows) == len(items),
        "AMI sample",
    )
    for i, row in enumerate(rows):
        require(
            row["group"] == str(i // 4) and row["untimed_in_recording"] >= 0,
            "AMI group",
        )
        for mode in MODES:
            r = row[mode]
            extra = {"pt", "en", "cli"} if i % 4 == 0 else set()
            c = r["counts"]
            require(
                set(r["statuses"]) == extra | {"analyze"}
                and r["status"] == r["statuses"]["analyze"]
                and set(r["parity"]) == extra
                and all(
                    v in (0, 1) and (not v or r["statuses"][k] == r["status"] == "ok")
                    for k, v in r["parity"].items()
                )
                and 0
                < r["seconds"]
                <= r["elapsed"]
                <= asr.POLICY["max_seconds"] * (1 + len(extra))
                and r["seconds"] <= asr.POLICY["max_seconds"]
                and 0 < r["peak_kib"] <= asr.POLICY["max_mib"] * 1024
                and (r["status"] == "ok" or c["heard"] == 0)
                and c["words"] == row["adaptive"]["counts"]["words"]
                and all(
                    abs(c["words"] - c["heard"]) <= c[k] <= max(c["words"], c["heard"])
                    for k in ("edits", "onset_edits")
                ),
                "AMI measurements",
            )
    require(
        summary(rows) == {k: data[k] for k in ("methods", "paired")}, "AMI aggregate"
    )


def records():
    data = json.loads(REPORT.read_bytes())
    audit(data)
    pin = data["receipt"]
    scope = Scope(
        protocol=LOCK,
        dataset=seal([pin["index"], pin["annotations"]]),
        partition=data["population"],
        origin="ami",
        split="diagnostic",
        capability="transcribe",
        language="en",
        domain="mixed-headset",
        difficulty="3-5",
        risk="standard",
        hardware=None,
        channel="analyze",
        budget=case_budget(pin["policy"], None),
        universe=20,
        eligible=20,
    )
    for mode in MODES:
        row = data["methods"][mode]
        yield trial(
            REPORT,
            {**pin, "lock": LOCK, "scoring": data["scoring"]},
            scope,
            "whisper-base." + mode,
            "WER",
            row["wer"],
            direction="min",
            resources=Resources(
                p50_ms=row["p50"] * 1000,
                p95_ms=row["p95"] * 1000,
                total_ms=row["wall_sum"] * 1000,
                max_rss_kib=row["peak_kib"],
            ),
        )
