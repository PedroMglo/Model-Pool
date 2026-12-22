"""Audit one aggregate alert report using two independently checked MCP decisions."""

CAPS = ["solve_linear", "check_constraints"]
PROMPTS = {
    "pt": "Resolve o sistema linear e verifica as restrições",
    "en": "Check the constraints and solve the equations",
}


def _require(ok):
    if not ok:
        raise ValueError("Missing or inconsistent alarm balance")


def inputs(events, distinct_alerts, cost, miss_price):
    """The unknowns are detected events, spurious alerts and missed events."""
    for x in (events, distinct_alerts, cost, miss_price):
        _require(type(x) is int and 0 <= x <= 10**9)
    _require(miss_price > 0)
    rows = [[1, 0, 1], [1, 1, 0], [0, 1, miss_price]]
    totals = [events, distinct_alerts, cost]
    # The same rows serve as equalities and as paired integer upper bounds.
    return {
        "matrix": rows + [[-x for x in row] for row in rows],
        "values": totals + [-x for x in totals],
    }


def balance(data, response):
    """Consume only structured successes. Verify both proof chains and the totals."""
    _require(response.get("status") == "ok")
    trace = response["execution"]
    _require(
        trace["steps"] == CAPS
        and trace["steps_used"] == 4
        and trace["models_loaded"] == trace["generative_calls"] == 0
    )
    checks = trace["critical_checks"]
    evidence = response["evidence"]
    _require(len(checks) == 2 and len(evidence) == 4)
    for i, (goal, method) in enumerate(
        [("linear", "rational_substitution"), ("constraints", "integer_substitution")]
    ):
        check = checks[i]
        source, proof = evidence[2 * i : 2 * i + 2]
        ids = [source["id"], proof["id"]]
        _require(
            ids == response["result_evidence"][goal]
            and source["capability"] == CAPS[i]
            and proof["depends_on"] == ids[:1]
            and proof["capability"] == method
            and check["goal"] == goal
            and check["method"] == method
            and check["verified"] is True
            and check["capability"] == CAPS[i]
            and [check["proposal_id"], check["verification_id"]] == ids
        )
        certificate = response["result"][goal]["verification"]
        _require(certificate["verified"] is True and certificate["method"] == method)
    _require(len({item["id"] for item in evidence}) == 4)
    proposal = response["result"]["linear"]
    integer = response["result"]["constraints"]
    x = integer["witness"]
    _require(
        proposal["consistent"] is True
        and integer["status"] == "sat"
        and len(x) == 3
        and all(type(v) is int and v >= 0 for v in x)
        and list(map(str, x)) == proposal["rational_values"]
    )
    _require(
        all(
            sum(a * v for a, v in zip(row, x, strict=True)) == b
            for row, b in zip(data["matrix"], data["values"], strict=True)
        )
    )
    return tuple(x)


async def audit(session, events, distinct_alerts, cost, miss_price):
    data = inputs(events, distinct_alerts, cost, miss_price)
    request = {
        "capabilities": CAPS,
        "inputs": data,
        "policy": {
            "risk": "critical",
            "max_steps": 4,
            "max_seconds": 30,
            "max_threads": 1,
            "max_mib": 1024,
        },
    }
    reply = await session.call_tool("analyze", {"request": request})
    _require(not reply.isError and reply.structuredContent)
    return balance(data, reply.structuredContent)
