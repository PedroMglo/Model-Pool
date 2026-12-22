"""Find the first k images with a hard limit on MCP analysis calls."""

from examples.offline_image_search import order


def groups(labels, k):
    """Keep whole tie groups through the cutoff, including zero overlap."""
    if type(k) is not int or not 1 <= k < len(labels):
        raise ValueError("Invalid rank cutoff")
    query = labels[0]
    buckets = {}
    for pos, items in enumerate(labels[1:], 1):
        score = len(query & items) / max(1, len(query | items))
        buckets.setdefault(score, []).append(pos)
    selected = []
    for score in sorted(buckets, reverse=True):
        selected.append(buckets[score])
        k -= len(buckets[score])
        if k <= 0:
            break
    return selected


def needed(buckets):
    tied = [pos for bucket in buckets if len(bucket) > 1 for pos in bucket]
    return [0, *tied] if tied else []


def resolve(buckets, vectors, k):
    # One validation across all ties also enforces a single vector space.
    positions = needed(buckets)
    ranks = {}
    if positions:
        indices = order([(*vectors[pos], set()) for pos in positions])
        ranks = {positions[i]: rank for rank, i in enumerate(indices)}
    return [i for bucket in buckets for i in sorted(bucket, key=ranks.get)][:k]


async def search(session, grants, *, k=1, max_analyses=34):
    """Resolve the same prefix as exhaustive search for valid, stable inputs."""
    grants = tuple(grants)
    n = len(grants)
    if not 2 <= n <= 17 or len(set(grants)) != n:
        raise ValueError("Supply a query and one to sixteen distinct candidates")
    if type(k) is not int or not 1 <= k < n:
        raise ValueError("Invalid rank cutoff")
    if type(max_analyses) is not int or max_analyses < 0:
        raise ValueError("Invalid analysis budget")
    trace = []
    policy = {"max_seconds": 55, "max_mib": 2048, "max_steps": 1, "max_threads": 1}

    def refuse(reason):
        return {"status": "abstain", "reason": reason, "trace": trace}

    async def call(tool, args):
        reply = await session.call_tool(tool, args)
        if reply.isError or not reply.structuredContent:
            raise ValueError("Tool failure")
        return reply.structuredContent

    async def analyze(pos, capability):
        args = {
            "request": {
                "file_ref": grants[pos],
                "capabilities": [capability],
                "inputs": {},
                "policy": policy,
            }
        }
        plan = await call("preview", args)
        if (
            plan["status"] != "preview"
            or plan["execution"]["steps"]
            or plan["planning"]["steps"] != [capability]
        ):
            raise ValueError("Unexpected preview")
        out = await call("analyze", args)
        run = out["execution"]
        row = {"image": pos, "operation": capability}
        trace.append(row)
        if run["generative_calls"]:
            raise ValueError("Unexpected generation")
        if out["status"] != "ok":
            if (
                capability == "detect_objects"
                and out.get("error", {}).get("code") == "empty_result"
                and not out.get("result")
            ):
                row["reason"] = "empty_result"
                return None
            raise ValueError("Unavailable analysis")
        ids = [e["id"] for e in out["evidence"] if e["capability"] == capability]
        # Evidence is keyed by goal ("objects" / "visual"), not tool name.
        (linked,) = out["result_evidence"].values()
        if (
            run["steps"] != [capability]
            or run["models_loaded"] != 1
            or not out.get("result")
            or not isinstance(linked, list)
            or not linked
            or not all(isinstance(item, str) and item for item in linked)
            or not set(linked).issubset(ids)
        ):
            raise ValueError("Unverified analysis")
        row["evidence"] = linked
        return out["result"]

    if max_analyses < n:
        return refuse("budget")
    try:
        contracts = (await call("capabilities", {}))["contracts"]
        if "detect_objects" not in contracts:
            return refuse("unsupported")
        labels = []
        for pos in range(n):
            detection = await analyze(pos, "detect_objects")
            if detection is None:
                labels.append(set())
                continue
            items = {obj["label"] for obj in detection["objects"]}
            if not items or not all(isinstance(s, str) and s for s in items):
                return refuse("invalid_detection")
            labels.append(items)
        buckets = groups(labels, k)
        positions = needed(buckets)
        if n + len(positions) > max_analyses:
            return refuse("budget")
        if positions and "embed_image" not in contracts:
            return refuse("unsupported")
        vectors = {}
        for pos in positions:
            data = await analyze(pos, "embed_image")
            vectors[pos] = (data["representation_id"], data["vector"])
        ranking = resolve(buckets, vectors, k)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return refuse("unverified")
    return {"status": "ok", "ranking": ranking, "trace": trace}
