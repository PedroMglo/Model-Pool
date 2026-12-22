"""Audit an exact offline documentation bundle using public receipts only."""

from fractions import Fraction

from additional_records import RESULTS, read
from catalog_records import STAGES, audit_case, measurements
from check import HERE, LOCK, digest, require

PLAN = HERE / "interface-resume-plan.json"
ORIGINAL = HERE / "interface-pack-plan.json"
REPORT = RESULTS / "interface-pack.json"


def audit(plan, run):
    files = plan["catalogs"]
    rows = run["cases"]
    require(
        plan["protocol"] == LOCK
        and plan["stages"] == STAGES
        and len(files) == len({r[0] for r in files}) == 58
        and run["engine"] == plan["engine"]
        and run["wheel"]
        == plan["wheels"]["naturalview"]
        == read(RESULTS / "offline-naturalview.json")["installation"]["candidate"][
            "wheel"
        ]
        and run["isolation"]
        == plan["network"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and run["events"] == {"server": 1, "cli": 4, "worker": 100, "started": 105}
        and run["stderr_bytes"] > 0
        and (run["denials"], run["preview"]) == (96, 32)
        and run["plan"] == digest(PLAN)
        and [row["budget"] for row in rows] == plan["budgets"],
        "Critical study",
    )
    items = [((b + 1023) // 1024, v) for _, _, b, v in files]
    ordered = sorted(items, key=lambda pair: Fraction(pair[1], pair[0]), reverse=True)
    for i, case in enumerate(rows):
        audit_case(files, i, case, False)
        remaining = case["budget"]
        value = 0
        for weight, count in ordered:
            if weight <= remaining:
                remaining -= weight
                value += count
        require(
            value == case["greedy"]
            and all(
                route["choice"] == case["routes"]["analyze"]["choice"]
                for route in case["routes"].values()
            ),
            "Greedy or route mismatch",
        )
    return rows


def records():
    pin = read(PLAN)
    original = read(ORIGINAL)
    require(
        digest(PLAN)
        == "b216fe21f643dbab78ecc6962930e66db20368641614a16d401b71a68a2d6431"
        and digest(ORIGINAL)
        == pin["original"]
        == "93142946dad4b8ade09a0fde67f9bf27b0316139b5f1b39f01c9fe837182329d"
        and digest(REPORT)
        == "27c57334de65588f42a731a91dc3fcf655c107db87ee5556c04b7da0e431c2c1"
        and all(pin[k] == v for k, v in original.items())
        and pin["harness"] == digest(HERE / "interface_resume.py")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "Pinned study",
    )
    run = read(REPORT)
    rows = audit(pin, run)
    # First solve-only attempt touched the initial scenario. Keep it separate.
    for split, subset in (("replay", rows[:1]), ("evaluation", rows[1:])):
        yield from measurements(
            pin,
            run,
            REPORT,
            subset,
            origin="wayland-protocols",
            split=split,
            baseline=False,
            plan_path=PLAN,
        )
