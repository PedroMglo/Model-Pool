"""Independent arithmetic and presentation checks for critical binary rates."""

from math import comb

from check import require

METHOD = "integer_binomial_tails"
STEPS = ["estimate_rate", METHOD]


def boundaries(a, b, r, proof):
    require(
        proof["cdf_targets_over_40"] == [1, 39] and proof["interval_scale"] == 10**13,
        "Targets",
    )
    d = 10**13
    for target, (lo, hi), x in zip(
        [1, 39], proof["interval_brackets"], r["interval_95"], strict=True
    ):
        num, den = x.as_integer_ratio()
        require(
            type(lo) is type(hi) is int
            and type(x) is float
            and 0 < lo < hi < d
            and lo * den <= num * d <= hi * den
            and max(num * d - lo * den, hi * den - num * d) <= 10 * den,
            "Endpoint precision",
        )
        # Group by failures preceding the a-th success, independently of the engine's tail recurrence.
        for point, sign in ((lo, -1), (hi, 1)):
            mass = point**a * sum(
                comb(a + k - 1, k) * (d - point) ** k * d ** (b - 1 - k)
                for k in range(b)
            )
            require(
                sign * (40 * mass - target * d ** (a + b - 1)) >= 0, "Credible interval"
            )


def grade(preview, out, group, lang):
    for row in (preview, out):
        ex = row["execution"]
        require(
            ex["models_loaded"] == ex["generative_calls"] == 0
            and ex["steps"] in ([], ["estimate_rate"]),
            "Prohibited work",
        )
    require(
        preview["execution"]["steps_used"] == 0 and not preview["execution"]["steps"],
        "Preview",
    )
    if out["status"] != "ok":
        require(not {"result", "evidence", "operations"} & out.keys(), "Partial answer")
        return "refused" if out["status"] in ("abstain", "clarify") else "error"
    require(out["answer"] and preview["status"] == "preview", "Presentation or preview")
    for row in (preview, out):
        p = row["plan"]
        require(
            p["steps"] == ["posterior"]
            and p["risk"] == "critical"
            and [(n["capability"], n["condition"]) for n in p["graph"]]
            == [(s, "required") for s in STEPS],
            "Selection",
        )
    ex = out["execution"]
    require(
        ex["steps_used"] == 2
        and ex["steps"] == ["estimate_rate"]
        and ex["critical_checks"]
        == [
            {
                "goal": "posterior",
                "capability": "estimate_rate",
                "method": METHOD,
                "verified": True,
                "proposal_id": "e0",
                "verification_id": "e1",
            }
        ],
        "Independent check",
    )
    r = out["result"]
    proof = r["verification"]
    first, last = out["evidence"]
    require(
        first["id"] == "e0"
        and last["id"] == "e1"
        and first["depends_on"] == []
        and last["depends_on"] == ["e0"]
        and [first["capability"], last["capability"]] == STEPS
        and out["result_evidence"] == {"posterior": ["e0", "e1"]}
        and first["provenance"]["engine"] == "scipy-beta"
        and last["provenance"]["engine"] == "python"
        and first["value"]
        == {k: v for k, v in r.items() if k not in ("column", "verification")}
        and last["value"] == proof,
        "Evidence",
    )
    n = len(group)
    a = 1 + sum(x for _, x in group)
    b = n + 2 - a
    require(
        r["column"] is None
        and r["limitations"]
        and (r["mean"], r["alpha"], r["beta"]) == (a / (n + 2), a, b)
        and proof["observations"] == n
        and proof["successes"] == a - 1
        and proof["mean_ratio"] == [a, n + 2]
        and proof["method"] == METHOD
        and proof["verified"] is True,
        "Recount",
    )
    boundaries(a, b, r, proof)
    lo, hi = r["interval_95"]
    labels = {
        "pt": (
            "Média posterior",
            "Intervalo de credibilidade de 95%",
            "Distribuição posterior",
        ),
        "en": ("Posterior mean", "95% credible interval", "Posterior distribution"),
    }
    mean, ci, beta = labels[lang]
    if any(row["plan"]["language"] != lang for row in (preview, out)):
        return "language"
    expected = [
        f"{mean} {a / (n + 2):.8g}",
        f"{ci} [{lo:.8g}, {hi:.8g}]",
        f"{beta} Beta({a}, {b})",
    ]
    return "correct" if out["answer"].splitlines() == expected else "display"
