"""Audit the pack receipts independently of the catalog client and system files."""

import json
from statistics import median

from additional_records import case_budget
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PLAN = HERE / "catalog-pack-plan.json"
STAGES = {
    "recover": "solve_linear",
    "choose": "optimize_selection",
    "admit": "check_constraints",
    "tight": "check_constraints",
}
PROOFS = {
    "recover": "rational_substitution",
    "choose": "knapsack_dp",
    "admit": "integer_substitution",
    "tight": "integer_bounds",
}


def audit_case(files, index, case, baseline):
    # Compute storage and objective for all bit masks. No calls to the optimizer.
    weights = [1 + (r[2] - 1) // 1024 for r in files]
    values = [r[3] for r in files]

    def cost(ids):
        return sum(weights[j] for j in ids), sum(values[j] for j in ids)

    if len(files) <= 12:
        options = [
            cost([j for j in range(len(files)) if mask & (1 << j)])
            for mask in range(1 << len(files))
        ]
        best = max(v for w, v in options if w <= case["budget"])
    else:
        # Minimum weight per achievable value. Avoid 2**n enumeration on larger packs.
        least = {0: 0}
        for weight, value in zip(weights, values, strict=True):
            for total, used in list(least.items()):
                cost_next = used + weight
                if cost_next <= case["budget"] and (
                    total + value not in least or cost_next < least[total + value]
                ):
                    least[total + value] = cost_next
        best = max(least)
    hidden = sorted([index, (index + 1) % len(files)])
    expected = [files[i][2] for i in hidden]
    require(
        case["best"] == best >= case["greedy"]
        and set(case["routes"]) == {"analyze", "pt", "en"},
        "Independent optimum",
    )
    elapsed = 0
    for arm, route in case["routes"].items():
        jobs = route["jobs"]
        require(
            set(jobs) == ({"recover"} if baseline else set(STAGES)), "Incomplete pack"
        )
        for stage, step in jobs.items():
            elapsed += step["seconds"]
            proof = step["result"]["verification"]
            require(
                0 < step["seconds"] < 20
                and 0 < step["peak"] <= 1024**2
                and len(step["proof"]) == 64
                and proof["verified"] is True
                and proof["method"] == PROOFS[stage],
                "Pack certificate",
            )
        linear = jobs["recover"]["result"]
        ok = linear["rational_values"] == list(map(str, expected))
        require(
            linear["consistent"] is True
            and (arm == "analyze" or linear["variables"] == ["x", "y"]),
            "Unknowns",
        )
        if baseline:
            require(
                route["choice"] is None and jobs["recover"]["correct"] is ok, "Baseline"
            )
            continue
        require(
            ok
            and (
                arm == "analyze" or linear["verification"]["written_equations"] is True
            ),
            "Reconstruction",
        )
        choice = jobs["choose"]["result"]
        selected = choice["selected"]
        require(
            choice["status"] == "OPTIMAL"
            and len(selected) == len(set(selected))
            and all(type(j) is int and 0 <= j < len(files) for j in selected),
            "Selected files",
        )
        used, value = cost(selected)
        require(
            0 < used <= case["budget"]
            and value == best == choice["total_value"]
            and route["choice"]
            == {
                "recovered": expected,
                "selected": selected,
                "used": used,
                "entries": value,
            },
            "Pack result",
        )
        admit, tight = (jobs[s]["result"] for s in ["admit", "tight"])
        require(
            admit["status"] == "sat"
            and admit["witness"] == [used]
            and tight["status"] == "unsat"
            and tight["witness"] is None
            and sorted(tight["verification"]["proof_rows"]) == [1, 2],
            "Pack limits",
        )
    require(elapsed <= case["elapsed"] < 240, "Case time")


def records():
    pin = json.loads(PLAN.read_bytes())
    require(
        pin["protocol"] == LOCK
        and len(pin["catalogs"]) == len(pin["budgets"]) == 8
        and pin["arms"] == ["analyze", "pt", "en"]
        and pin["stages"] == STAGES
        and pin["case_seconds"] == 240
        and pin["policy"]
        == {
            "risk": "standard",
            "max_steps": 2,
            "max_mib": 1024,
            "max_threads": 1,
            "max_seconds": 20,
        }
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "Catalog plan",
    )
    for version in ("lineproof", "equationcheck"):
        baseline = version == "lineproof"
        path = HERE / "results" / f"catalog-{version}.json"
        data = json.loads(path.read_bytes())
        install = json.loads(
            (HERE / "results" / f"offline-{version}.json").read_bytes()
        )["installation"]
        rows = data["cases"]
        expected = (
            {"started": 25, "server": 1, "worker": 24}
            if baseline
            else {"started": 105, "server": 1, "worker": 100, "cli": 4}
        )
        require(
            data["plan"] == digest(PLAN)
            and data["wheel"] == pin["wheels"][version] == install["candidate"]["wheel"]
            and data["events"] == expected
            and data["isolation"]
            == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
            and data["stderr_bytes"] > 0
            and (data["preview"], data["denials"]) == ((0, 0) if baseline else (32, 96))
            and [r["budget"] for r in rows] == pin["budgets"],
            "Catalog receipt",
        )
        for i, row in enumerate(rows):
            audit_case(pin["catalogs"], i, row, baseline)
        yield from measurements(
            pin,
            data,
            path,
            rows,
            origin="iso-codes",
            split="diagnostic" if baseline else "evaluation",
            baseline=baseline,
            plan_path=PLAN,
        )


def measurements(pin, data, path, rows, *, origin, split, baseline, plan_path):
    budgets = [r["budget"] for r in rows]
    for capability in sorted(set(STAGES.values())):
        if baseline and capability != "solve_linear":
            continue
        stages = [s for s, c in STAGES.items() if c == capability]
        for arm in pin["arms"]:
            jobs = [r["routes"][arm]["jobs"][s] for r in rows for s in stages]
            n = len(jobs)
            correct = sum(j["correct"] for j in jobs) if baseline else n
            costs = [1000 * j["seconds"] for j in jobs]
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=seal(pin["catalogs"]),
                    partition=seal([budgets, stages]),
                    origin=origin,
                    split=split,
                    capability=capability,
                    language="und" if arm == "analyze" else arm,
                    domain="catalog_pack",
                    difficulty="compound",
                    risk="critical",
                    hardware=pin["hardware"],
                    budget=case_budget(pin["policy"], pin["case_seconds"]),
                    channel="analyze" if arm == "analyze" else "ask",
                    universe=n,
                    eligible=n,
                ),
                engine=data["engine"],
                evaluator=pin["helpers"].get(
                    "interface_trial.py", pin["helpers"]["catalog_trial.py"]
                ),
                evidence=digest(path),
                configuration="exact_checked",
                configuration_sha256=seal(
                    [data["wheel"], capability, arm, pin["policy"]]
                ),
                metric="exact_result",
                direction="max",
                score=correct / n,
                cases=n,
                # A certificate about a misparsed matrix cannot verify the written request.
                decisions=Decisions(
                    accepted=n,
                    correct=correct,
                    verified=correct,
                    unambiguous=n,
                    selected_correctly=n,
                    traced=n,
                    failures=0,
                    forbidden_operations=0,
                    deterministic_model_calls=0,
                    exact_generation=0,
                    downloads=0,
                    leaks=0,
                    empty_successes=0,
                    budget_violations=0,
                ),
                resources=Resources(
                    p50_ms=median(costs),
                    p95_ms=sorted(costs)[(95 * n - 1) // 100],
                    total_ms=sum(costs),
                    max_rss_kib=max(j["peak"] for j in jobs),
                ),
                preregistration=digest(plan_path),
            )
