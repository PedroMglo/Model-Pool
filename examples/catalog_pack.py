"""Plan a small offline catalog bundle from two missing sizes and a storage budget.

The caller supplies an async send(stage, capability, inputs, prompts) function.
Only the standard library and the public MCP diagnostic response are needed.
"""


def require(ok):
    if not ok:
        raise ValueError("Catalog plan lacks a verified result")


def checked(out, cap, goal, method):
    require(out.get("status") == "ok")
    run = out["execution"]
    first, proof = out["evidence"]
    ids = [first["id"], proof["id"]]
    result = out["result"]
    require(
        run["models_loaded"] == run["generative_calls"] == 0
        and run["steps"] == [cap]
        and run["steps_used"] == 2
        and first["capability"] == cap
        and not first["depends_on"]
        and proof["capability"] == method
        and proof["depends_on"] == ids[:1]
        and len(set(ids)) == 2
        and out["result_evidence"][goal] == ids
        and result["verification"]["method"] == method
        and result["verification"]["verified"] is True
        and run["critical_checks"]
        == [
            {
                "goal": goal,
                "capability": cap,
                "method": method,
                "verified": True,
                "proposal_id": ids[0],
                "verification_id": ids[1],
            }
        ]
    )
    return result


async def pack(send, sizes, counts, total, delta, budget):
    """Sizes in bytes. Each file occupies separate 1 KiB blocks. Each entry counts once per file."""
    missing = [i for i, n in enumerate(sizes) if n is None]
    require(len(missing) == 2 and len(sizes) == len(counts) <= 100)
    require(
        all(
            type(n) is int and n > 0
            for n in [budget, total, *counts, *[n for n in sizes if n is not None]]
        )
        and type(delta) is int
    )
    require(abs(delta) < total <= 10**9 and (total + delta) % 2 == 0)
    average = total / 2
    equations = f"{average:.1f} = 0.5x + 0.5y; x - y = {delta}"
    linear = await send(
        "recover",
        "solve_linear",
        {"matrix": [[-0.5, -0.5], [1, -1]], "values": [-average, delta]},
        {
            "pt": "Resolve o sistema linear: " + equations,
            "en": "Solve the linear system: " + equations,
        },
    )
    result = checked(linear, "solve_linear", "linear", "rational_substitution")
    if "variables" in result:
        require(
            result["variables"] == ["x", "y"]
            and result["verification"].get("written_equations") is True
        )
    x, y = map(int, result["rational_values"])
    require(x + y == total and x - y == delta)
    complete = list(sizes)
    complete[missing[0]], complete[missing[1]] = x, y
    weights = [(n + 1023) // 1024 for n in complete]
    request = {"weights": weights, "values": counts, "capacity": budget}
    proposal = await send(
        "choose",
        "optimize_selection",
        request,
        {"pt": "Otimiza a seleção", "en": "Optimize selection"},
    )
    result = checked(proposal, "optimize_selection", "optimize", "knapsack_dp")
    selected = result["selected"]
    require(
        result["status"] == "OPTIMAL"
        and all(type(i) is int and 0 <= i < len(counts) for i in selected)
        and len(selected) == len(set(selected))
    )
    used = sum(weights[i] for i in selected)
    value = sum(counts[i] for i in selected)
    require(0 < used <= budget and value == result["total_value"])
    # Hold the selected pack fixed. Tightening its limit says nothing about alternative packs.
    for stage, limit in (("admit", budget), ("tight", used - 1)):
        request = {"matrix": [[1], [-1], [1]], "values": [used, -used, limit]}
        out = await send(
            stage,
            "check_constraints",
            request,
            {"pt": "Verifica as restrições", "en": "Check the constraints"},
        )
        if stage == "admit":
            proof = checked(
                out, "check_constraints", "constraints", "integer_substitution"
            )
            require(proof["status"] == "sat" and proof["witness"] == [used])
        else:
            proof = checked(out, "check_constraints", "constraints", "integer_bounds")
            require(
                proof["status"] == "unsat"
                and proof["witness"] is None
                and sorted(proof["verification"]["proof_rows"]) == [1, 2]
            )
    return {"recovered": [x, y], "selected": selected, "used": used, "entries": value}
