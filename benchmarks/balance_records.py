"""Only diagnostic consumer and reference outcomes enter the public ledger."""

from additional_records import RESULTS, read, trial
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Scope, seal

AUDIT = RESULTS / "balance-audit.json"


def audit_cell(cell, size, available, methods, primary):
    rows = cell["methods"]
    diffs = cell["contrasts"]
    require(
        set(rows) == methods and set(diffs) == methods - {primary},
        "Missing comparisons",
    )
    for name, row in rows.items():
        n, c, w, u = [row[k] for k in ("accepted", "correct", "wrong", "on_missing")]
        require(
            all(type(i) is int for i in (n, c, w, u))
            and row["sources"] == size
            and row["available"] == available
            and 0 <= u <= size - available
            and 0 <= c <= available
            and 0 <= w - u <= available - c
            and n == c + w
            and row["skipped"] == available - n + u
            and row["loss"] == 10 * w + row["skipped"]
            and row["coverage"] == n / size
            and row["precision"] == (c / n if n else None),
            "Link accounting",
        )
        if name != primary:
            d = diffs[name]
            candidate = rows[primary]
            require(
                set(d) == {"gained", "lost", "introduced", "avoided"}
                and all(type(v) is int and v >= 0 for v in d.values())
                and d["gained"] - d["lost"] == candidate["correct"] - c
                and d["introduced"] - d["avoided"] == candidate["wrong"] - w
                and d["lost"] <= min(c, size - candidate["correct"])
                and d["avoided"] <= min(w, size - candidate["wrong"]),
                "Unpaired differences",
            )


def records():
    proof = read(AUDIT)
    require(
        digest(AUDIT)
        == "d1dfe36d13d3e8d5c108cf87d596721e30d51176a4e1af316c1c3cd3f4fa91d0"
        and digest(HERE / "balance_audit.py") == proof["audit"],
        "Assignment audit",
    )
    for group, stem, path, blocks, arms in (
        ("initial", "balance", RESULTS / "balance-pairs.json", 2, 31),
        ("repeat", "balance-repeat", RESULTS / "balance-repeat.json", 1, 33),
    ):
        index = HERE / f"{stem}-vectors-plan.json"
        plan = HERE / f"{stem}-plan.json"
        data, pin, source = read(path), read(plan), read(index)
        checks = proof[group]
        methods = set(pin["controls"]) | set(pin["arms"]) | set(pin["baselines"])
        require(
            digest(path) == checks["report"]
            and digest(plan) == data["plan"] == checks["plan"]
            and source["protocol"] == LOCK
            and pin["index"] == digest(index)
            and all(
                digest(HERE / k) == v
                for k, v in (source["helpers"] | pin["programs"]).items()
            )
            and pin["development"] == digest(RESULTS / "balance-dev.json")
            and data["promotion"] is False
            and data["passed"] == (not any(data["issues"].values()))
            and len(methods) == arms
            and source["blocks"] == blocks
            and blocks * len(source["sources"]) == 6
            and checks["permutations"] == 24 * len(pin["arms"])
            and checks["methods"] == dict.fromkeys(pin["arms"], 24)
            and data["primary"] == pin["primary"],
            "Consumer trial",
        )
        context = {
            "lock": LOCK,
            "engine": source["engine"],
            "plan": data["plan"],
            "receipt": data["receipt"],
        }
        for app, info in source["sources"].items():
            for view, overlap in pin["views"].items():
                key = f"{app}/{view}"
                cell = data["cells"][key]
                audit_cell(
                    cell, 80 * blocks, blocks * overlap, methods, data["primary"]
                )
                for name, stats in cell["methods"].items():
                    scope = Scope(
                        protocol=LOCK,
                        dataset=info["dataset"],
                        origin=app,
                        partition=seal([pin["partition"], key]),
                        split="diagnostic",
                        capability="align",
                        language="en-pt",
                        domain="ui-balance-" + view,
                        difficulty="2-3",
                        risk="standard",
                        hardware=None,
                        budget=None,
                        channel="reference"
                        if name in {"lexical", "defer"}
                        else "joint",
                        universe=info["universe"],
                        eligible=80 * blocks,
                    )
                    yield trial(
                        path,
                        context,
                        scope,
                        "balance." + name,
                        "loss_per_source_10",
                        stats["loss"] / scope.eligible,
                        direction="min",
                        decisions=Decisions(
                            accepted=stats["accepted"],
                            correct=stats["correct"],
                            failures=0,
                        ),
                    )
