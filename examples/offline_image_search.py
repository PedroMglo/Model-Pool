"""Rank local photographs using only opaque grants and an initialized MCP session.

The first image is the query. The caller owns the grants and candidate order.
Return positions in the original grants list (query at 0) and evidence IDs.
Descriptors and grants remain local and are omitted from the result.
"""

import math


def order(descriptors):
    """Sort by positive label overlap, then cosine, then original input position."""
    if len(descriptors) < 2:
        raise ValueError("Missing query or candidates")
    space, query, labels = descriptors[0]
    if not space or not query:
        raise ValueError("Missing representation")
    scores = {}
    for i, (name, vector, objects) in enumerate(descriptors):
        if (
            name != space
            or len(query) != len(vector)
            or any(not math.isfinite(x) for x in vector)
            or abs(math.fsum(x * x for x in vector) - 1) > 1e-5
        ):
            raise ValueError("Incompatible image representation")
        if i:
            similarity = math.fsum(a * b for a, b in zip(query, vector, strict=True))
            overlap = len(labels & objects) / max(1, len(labels | objects))
            scores[i] = (-overlap, -similarity, i)
    return sorted(scores, key=scores.get)


async def search(session, grants):
    if not 2 <= len(grants) <= 17 or len(set(grants)) != len(grants):
        raise ValueError("Supply a query and one to sixteen distinct candidates")
    policy = {"max_seconds": 55, "max_mib": 2048, "max_steps": 1, "max_threads": 1}
    trace = []
    descriptors = []

    def refuse(code):
        return {"status": "abstain", "reason": code, "trace": trace}

    async def call(tool, args):
        response = await session.call_tool(tool, args)
        if response.isError or not response.structuredContent:
            raise RuntimeError("Tool failure")
        return response.structuredContent

    contracts = (await call("capabilities", {}))["contracts"]
    if not {"embed_image", "detect_objects"}.issubset(contracts):
        return refuse("unsupported")
    for pos, grant in enumerate(grants):
        parts = {}
        for capability in ("embed_image", "detect_objects"):
            req = {
                "request": {
                    "file_ref": grant,
                    "capabilities": [capability],
                    "inputs": {},
                    "policy": policy,
                }
            }
            plan = await call("preview", req)
            if (
                plan["status"] != "preview"
                or plan["execution"]["steps"]
                or plan["planning"]["steps"] != [capability]
            ):
                return refuse("planning")
            out = await call("analyze", req)
            if out["status"] != "ok":
                if (
                    capability == "detect_objects"
                    and out.get("error", {}).get("code") == "empty_result"
                    and not out.get("result")
                ):
                    parts[capability] = {"objects": []}
                    trace.append(
                        {
                            "image": pos,
                            "operation": capability,
                            "reason": "empty_result",
                        }
                    )
                    continue
                return refuse("unavailable")
            run = out["execution"]
            if (
                run["steps"] != [capability]
                or run["generative_calls"]
                or run["models_loaded"] != 1
            ):
                return refuse("unexpected_execution")
            ids = [e["id"] for e in out["evidence"] if e["capability"] == capability]
            if not ids or not out.get("result_evidence"):
                return refuse("missing_evidence")
            trace.append({"image": pos, "operation": capability, "evidence": ids})
            parts[capability] = out["result"]
        vector = parts["embed_image"]
        objects = {obj["label"] for obj in parts["detect_objects"]["objects"]}
        descriptors.append((vector["representation_id"], vector["vector"], objects))
    try:
        ranked = order(descriptors)
    except ValueError:
        return refuse("incompatible_representation")
    return {"status": "ok", "ranking": ranked, "trace": trace}
