"""Audit PDF addressability on the TeX Live transfer set."""

from additional_records import RESULTS, read
from check import HERE, LOCK, digest, require
from page_scope import ARMS, POLICY, PROMPTS
from page_scope_records import audit, measurements

PLAN = HERE / "typography-plan.json"
REPORT = RESULTS / "typography.json"


def records():
    require(
        digest(PLAN)
        == "6d4a13092be5f84b823ba5a9d3d137c60e05bf01bab5c51aa3b405f63578eebd"
        and digest(REPORT)
        == "3b81c7803255cb5ba1d15f49bb6d36d1aab9d3fb097b4d3e78b6f91eec26ae7b",
        "Transfer digests",
    )
    pin, data = read(PLAN), read(REPORT)
    require(
        pin["protocol"] == LOCK
        and pin["arms"] == list(ARMS)
        and pin["policy"] == POLICY
        and pin["prompts"] == PROMPTS
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and data["plan"] == digest(PLAN)
        and data["wheel"]
        == pin["wheels"]["naturalview"]
        == read(RESULTS / "offline-naturalview.json")["installation"]["candidate"][
            "wheel"
        ]
        and pin["engine"] == data["engine"]
        and data["isolation"] == pin["network"]
        and set(pin["files"]) == {"ltxcmds", "pdftexcmds", "iftex"}
        and all(
            len(f["anchors"]) == 3
            and all(1 < int(p) <= f["pages"] for p in f["anchors"])
            for f in pin["files"].values()
        ),
        "Transfer scope",
    )
    rows = audit(data, pin, "naturalview")
    parity = RESULTS / "typography-parity.json"
    proof = read(parity)
    require(
        digest(parity)
        == "d78bd5c8f110d370c9639ca76d7da2896ea366ea6b6981ff9044ee269ee46125"
        and proof["reference"] == digest(REPORT)
        and proof["adapter"] == digest(HERE / "typography_parity.py")
        and proof["checks"] == 36
        and proof["equal"]
        == {
            f"{doc}-{p}": True for doc, f in pin["files"].items() for p in f["anchors"]
        },
        "Full-text parity",
    )
    seen = {}
    for row in rows:
        channel = row["arm"].split(".")[0] if row["page"] else "count"
        key = row["doc"], row["cap"], row["page"], channel
        require(
            seen.setdefault(key, row["response"]) == row["response"],
            "Different structured results",
        )
    yield from measurements(
        pin,
        data,
        REPORT,
        rows,
        origin="texlive-commands",
        split="evaluation",
        plan_path=PLAN,
    )
