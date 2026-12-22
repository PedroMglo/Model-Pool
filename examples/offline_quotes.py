"""Compare complete single-currency quotes without taking a purchasing action.

The caller supplies an independent list of item IDs and opaque CSV grants. Each
quote must contain exactly one price per item in the requested currency.
"""

from decimal import Decimal, localcontext


async def compare_quotes(session, items, grants, currency):
    if (
        not 1 <= len(items) <= 1000
        or len(set(items)) != len(items)
        or not all(isinstance(k, str) and k.strip() for k in items)
        or not 2 <= len(grants) <= 16
        or len(set(grants)) != len(grants)
        or len(currency) != 3
        or not currency.isalpha()
        or not currency.isupper()
    ):
        raise ValueError("Invalid comparison")
    trace = []

    async def invoke(tool, args):
        response = await session.call_tool(tool, args)
        if response.isError or not response.structuredContent:
            raise RuntimeError("Transport")
        return response.structuredContent

    def stop(code):
        return {"status": "abstain", "reason": code, "trace": trace}

    caps = await invoke("capabilities", {})
    contract = caps["contracts"].get("stats", {}).get("table_summary", {})
    if not contract.get("critical_verification"):
        return stop("no_verifier")
    totals = []
    for pos, token in enumerate(grants):
        req = {
            "request": {
                "file_ref": token,
                "capabilities": ["stats"],
                "policy": {
                    "risk": "critical",
                    "max_steps": 2,
                    "max_seconds": 60,
                    "max_threads": 1,
                },
                "inputs": {
                    "table_summary": {
                        "group_by": ["item", "currency"],
                        "sum_column": "price",
                        "unique_by": "item",
                        "expected_matches": len(items),
                    }
                },
            }
        }
        plan = await invoke("preview", req)
        if plan["status"] != "preview" or plan["execution"]["steps"]:
            return stop("invalid_plan")
        out = await invoke("analyze", req)
        if out["status"] != "ok":
            trace.append(
                {"quote": pos, "phase": out.get("failure_trace", {}).get("phase")}
            )
            return stop(out.get("error", {}).get("code", "unavailable"))
        result = out["result"]
        execution = out["execution"]
        method = contract["critical_verification"]
        if (
            result.get("verification") != {"method": method, "verified": True}
            or execution["models_loaded"] != 0
            or execution["generative_calls"] != 0
            or execution["steps_used"] != 2
            or len(out["evidence"]) != 2
        ):
            return stop("unverified")
        source, proof = out["evidence"]
        if (
            source["capability"] != "stats"
            or proof["capability"] != method
            or proof["depends_on"] != [source["id"]]
            or proof["id"] not in out["result_evidence"]["stats"]
        ):
            return stop("missing_evidence")
        trace.append(
            {
                "quote": pos,
                "source": source["id"],
                "proof": proof["id"],
                "method": method,
            }
        )
        groups = result["groups"]
        if (
            result["scanned"] != result["matched"]
            or result["matched"] != len(items)
            or len(groups) != len(items)
            or any(row["count"] != 1 for row in groups)
            or {tuple(row["key"]) for row in groups} != {(k, currency) for k in items}
        ):
            return stop("incomparable_items")
        prices = [Decimal(row["sum"]) for row in groups]
        if any(not p.is_finite() or p < 0 for p in prices):
            return stop("invalid_price")
        with localcontext() as ctx:
            ctx.prec = 40
            totals.append(sum(prices))
    lowest = min(totals)
    if totals.count(lowest) != 1:
        return stop("tie")
    return {
        "status": "ok",
        "quote": totals.index(lowest),
        "price": format(lowest, "f"),
        "currency": currency,
        "trace": trace,
    }
