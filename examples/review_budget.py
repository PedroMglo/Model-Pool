"""Plan a review queue through a consumer-supplied async MCP tool caller."""


async def verified_call(call, capability, inputs, limits, proof):
    request = {
        "capabilities": [capability],
        "inputs": inputs,
        "policy": {**limits, "risk": "critical"},
    }
    preview = await call("preview", {"request": request})
    if (
        preview["status"] != "preview"
        or preview["planning"]["graph"][-1]["capability"] != proof
    ):
        raise ValueError("Missing verification plan")
    out = await call("analyze", {"request": request})
    if out["status"] != "ok" or out["result"].get("verification") != {
        "method": proof,
        "verified": True,
    }:
        raise ValueError("Unverified decision")
    source, check = out["evidence"]
    if (
        source["capability"] != capability
        or check["capability"] != proof
        or check["depends_on"] != [source["id"]]
        or check["id"] not in next(iter(out["result_evidence"].values()))
    ):
        raise ValueError("Unlinked verification")
    return out["result"]


async def plan(call, weights, values, percent, slots, limits):
    """Integer transfer blocks and review value per item. No file access."""
    if type(percent) is not int or not 1 <= percent <= 100:
        raise ValueError("Expected a percentage from 1 to 100")
    if (
        len(weights) != len(values)
        or not 1 <= len(weights) <= 100
        or any(type(x) is not int or not 0 <= x <= 1000000 for x in [*weights, *values])
    ):
        raise ValueError("Invalid queue")
    if type(slots) is not int or not 1 <= slots <= 100:
        raise ValueError("Invalid item limit")
    stats = await verified_call(
        call, "stats", {"values": weights}, limits, "integer_moments"
    )
    if stats["count"] != len(weights) or stats["sum"] != sum(weights):
        raise ValueError("Transfer total disagrees")
    capacity = int(stats["sum"]) * percent // 100
    if capacity > 1000000:
        raise ValueError("Transfer budget exceeds solver range")
    inputs = {
        "weights": weights,
        "values": values,
        "capacity": capacity,
        "selection_max_items": slots,
    }
    result = await verified_call(
        call, "optimize_selection", inputs, limits, "knapsack_dp"
    )
    selected = result["selected"]
    if (
        result["status"] != "OPTIMAL"
        or result["selection_max_items"] != slots
        or not isinstance(selected, list)
        or len(selected) > slots
        or any(type(i) is not int or not 0 <= i < len(weights) for i in selected)
        or len(selected) != len(set(selected))
        or sum(weights[i] for i in selected) > capacity
        or sum(values[i] for i in selected) != result["total_value"]
    ):
        raise ValueError("Infeasible selection")
    return {
        "selected": selected,
        "capacity": capacity,
        "total_value": int(result["total_value"]),
    }
