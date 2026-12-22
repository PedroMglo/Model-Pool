"""Plan an offline reading pack from opaque file grants and byte costs.

This consumer needs only an initialized MCP session. The caller owns the source
inventory and authorizations. It receives a plan and never copies a document.
"""


async def plan_pack(session, documents, capacity):
    if not documents or len(documents) > 100 or not 1 <= capacity <= 1000000:
        raise ValueError("Invalid reading pack")
    weights = [item["bytes"] for item in documents]
    if (
        any(type(size) is not int or size <= 0 for size in weights)
        or min(weights) > capacity
    ):
        raise ValueError("No feasible reading pack")
    if len({item["file_ref"] for item in documents}) != len(documents):
        raise ValueError("Duplicate document")
    calls = 0
    trace = []

    async def invoke(tool, args):
        nonlocal calls
        response = await session.call_tool(tool, args)
        calls += 1
        if response.isError or not response.structuredContent:
            raise RuntimeError("Tool failure")
        return response.structuredContent

    caps = await invoke("capabilities", {})
    if not {"count", "optimize_selection"}.issubset(caps["contracts"]):
        raise RuntimeError("Required operations unavailable")

    async def run(request):
        plan = await invoke("preview", {"request": request})
        if plan["status"] != "preview" or plan["execution"]["steps"]:
            raise RuntimeError(plan.get("error", {}).get("code", "Planning failed"))
        out = await invoke("analyze", {"request": request})
        if out["status"] != "ok":
            raise RuntimeError(out.get("error", {}).get("code", "Analysis failed"))
        if (
            out["execution"]["models_loaded"] != 0
            or out["execution"]["generative_calls"] != 0
        ):
            raise RuntimeError("Unexpected inference")
        evidence = out["evidence"]
        if not evidence or not out["result_evidence"]:
            raise RuntimeError("Missing evidence")
        trace.append(
            {"call": calls, "operations": [item["capability"] for item in evidence]}
        )
        return out["result"]

    values = []
    for item in documents:
        result = await run(
            {
                "capabilities": ["count"],
                "inputs": {},
                "file_ref": item["file_ref"],
                "policy": {"max_steps": 1},
            }
        )
        values.append(result["words"])
    decision = await run(
        {
            "capabilities": ["optimize_selection"],
            "inputs": {"weights": weights, "values": values, "capacity": capacity},
            "policy": {"risk": "critical", "max_steps": 2},
        }
    )
    if not decision.get("verification", {}).get("verified"):
        raise RuntimeError("Unverified selection")
    indices = decision["selected"]
    if (
        not indices
        or len(set(indices)) != len(indices)
        or any(type(i) is not int or not 0 <= i < len(values) for i in indices)
    ):
        raise RuntimeError("Invalid selection")
    used = sum(weights[i] for i in indices)
    value = sum(values[i] for i in indices)
    if used > capacity or value != decision["total_value"]:
        raise RuntimeError("Inconsistent totals")
    return {
        "selected": indices,
        "bytes": used,
        "words": value,
        "calls": calls,
        "trace": trace,
        "verification": decision["verification"],
    }
