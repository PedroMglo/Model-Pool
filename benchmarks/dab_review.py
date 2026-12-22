"""DABstep development. Joint rule interpreter plus exact MCP aggregation."""

import asyncio
import csv
import json
import os
import tempfile
import time
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from compound_inventory import C02, INDEX
from m4_weekly import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke

CONTEXT = C02 / "raw/data/context"
SHOP = "Belles_cookbook_store"
PROMPTS = ["Calcula as estatísticas", "Calculate statistics"]
POLICY = {"max_seconds": 60, "max_threads": 1, "max_steps": 1, "max_mib": 1024}


def receipt():
    verify()
    info = json.loads(INDEX.read_text())["C02"]
    for key, sha in info["files"].items():
        if key.startswith("data/context/"):
            require(digest(C02 / "raw" / key) == sha, "Context")
    return {
        "protocol": LOCK,
        "engine": fingerprint(),
        "inventory": digest(INDEX),
        "adapter": digest(Path(__file__)),
        "dependencies": {
            f: digest(HERE / f)
            for f in (
                "m4_weekly.py",
                "check.py",
                "compound_inventory.py",
                "dab_score.py",
            )
        },
        "policy": POLICY,
        "prompts": PROMPTS,
        "suite_seconds": 1200,
        "scope": "10 public development questions only. Hand-translated joint workflow. All tables preview/analyze/ask PT and EN/CLI. Reference aggregates recomputed by independent dictionary scan.",
        "assumptions": "Volume-weighted fraud. No stipulated fine threshold. Empty lists and null are wildcards. Equal weight per rule for hypothetical fees. All matching rules additive. Full natural month for volume and disputes. Reassign disputed payments only to each ACI A-G, total cost of those payments only. No automated action.",
    }


def applies(rule, **fields):
    for k, v in fields.items():
        arg = rule[k]
        if arg is None or arg == []:
            continue
        if v not in arg if isinstance(arg, list) else v != arg:
            return False
    return True


def project(folder, fees):
    rules = folder / "rules.csv"
    with (CONTEXT / "merchant_category_codes.csv").open() as f:
        (mcc,) = [
            int(r["mcc"])
            for r in csv.DictReader(f)
            if r["description"] == "Eating Places and Restaurants"
        ]
    with rules.open("w") as f:
        w = csv.writer(f)
        w.writerow(["condition", "id", "fee"])
        for r in fees:
            for task, fields in [
                (1273, {"card_scheme": "GlobalCard", "is_credit": True}),
                (
                    1305,
                    {
                        "card_scheme": "GlobalCard",
                        "account_type": "H",
                        "merchant_category_code": mcc,
                    },
                ),
                (1464, {"account_type": "R", "aci": "B"}),
            ]:
                if applies(r, **fields):
                    w.writerow([task, r["ID"], r["fixed_amount"] + D(r["rate"]) / 1000])
    selected = folder / "selected.csv"
    with selected.open("w") as f, (CONTEXT / "payments.csv").open() as stream:
        w = csv.writer(f)
        w.writerow(
            ["month", "day", "fraud", "scheme", "credit", "aci", "domestic", "amount"]
        )
        for r in csv.DictReader(stream):
            if r["merchant"] != SHOP or r["year"] != "2023":
                continue
            d = date(2023, 1, 1) + timedelta(days=int(r["day_of_year"]) - 1)
            if d.month in (1, 3):
                w.writerow(
                    [
                        d.month,
                        d.day,
                        r["has_fraudulent_dispute"],
                        r["card_scheme"],
                        r["is_credit"],
                        r["aci"],
                        r["issuing_country"] == r["acquirer_country"],
                        r["eur_amount"],
                    ]
                )
    return rules, selected


def control(path, spec):
    counts = defaultdict(int)
    totals = defaultdict(D)
    with path.open() as f:
        for i, r in enumerate(csv.DictReader(f), 1):
            if not spec["equals"].items() <= r.items():
                continue
            key = tuple(r[k] for k in spec["group_by"])
            counts[key] += 1
            if spec["sum_column"]:
                totals[key] += D(r[spec["sum_column"]])
    return i, {k: (v, totals[k]) for k, v in counts.items()}


async def aggregate(session, audit, path, by, amount=None, **where):
    spec = {"group_by": by.split(), "sum_column": amount, "equals": where}
    start = time.monotonic()
    scanned, ref = control(path, spec)
    control_s = time.monotonic() - start
    token = grant(path, ttl=600)["file_ref"]
    try:
        args = {"file_ref": token, "policy": POLICY, "inputs": {"table_summary": spec}}
        req = dict(**args, capabilities=["stats"])
        plan = await call(session, "preview", {"request": req})
        require(
            plan["status"] == "preview" and not plan["execution"]["steps"], "Preview"
        )
        start = time.monotonic()
        out = await call(session, "analyze", {"request": req})
        elapsed = time.monotonic() - start
        others = [
            await call(session, "ask", dict(**args, instruction=p)) for p in PROMPTS
        ]
        others.append(await asyncio.to_thread(cli, req))
        for response in [out, *others]:
            ex = response["execution"]
            require(
                response["status"] == "ok"
                and ex["steps"] == ["stats"]
                and response["evidence"]
                and ex["generative_calls"] == ex["models_loaded"] == 0,
                "Invalid summary",
            )
        result = out["result"]
        groups = {
            tuple(g["key"]): (g["count"], D(g.get("sum", "0")))
            for g in result["groups"]
        }
        require(
            groups == ref
            and len(groups) == len(result["groups"])
            and scanned == result["scanned"]
            and sum(n for n, v in groups.values()) == result["matched"],
            "Reconciliation",
        )
        audit.append(
            {
                "source": path.name,
                "sha256": digest(path),
                "spec": spec,
                "scanned": scanned,
                "matched": result["matched"],
                "groups": len(groups),
                "seconds": elapsed,
                "control_seconds": control_s,
                "parity": [o["result"] == result for o in others],
            }
        )
        return groups
    finally:
        revoke(token)


def conditions(month, monthly):
    total = sum(v for (m, f), (n, v) in monthly.items() if m == month)
    ratio = monthly[(month, "True")][1] / total
    fraud = (
        "<7.2%"
        if ratio < D(".072")
        else "7.2%-7.7%"
        if ratio < D(".077")
        else "7.7%-8.3%"
        if ratio <= D(".083")
        else ">8.3%"
    )
    volume = (
        "<100k"
        if total < 100000
        else "100k-1m"
        if total < 1000000
        else "1m-5m"
        if total <= 5000000
        else ">5m"
    )
    (shop,) = [
        x
        for x in json.loads((CONTEXT / "merchant_data.json").read_text())
        if x["merchant"] == SHOP
    ]
    require(shop["capture_delay"] == "1", "Unexpected delay")
    return {
        "account_type": shop["account_type"],
        "merchant_category_code": shop["merchant_category_code"],
        "capture_delay": "<3",
        "monthly_volume": volume,
        "monthly_fraud_level": fraud,
    }


def charges(groups, fees, terms, force=None):
    amounts = defaultdict(D)
    costs = defaultdict(D)
    unmatched = 0
    for (scheme, credit, aci, domestic), (n, v) in groups.items():
        hits = 0
        for r in fees:
            if applies(
                r,
                **terms,
                card_scheme=scheme,
                is_credit=credit == "True",
                aci=force or aci,
                intracountry=domestic == "True",
            ):
                amounts[r["ID"]] += v
                costs[r["ID"]] += n * r["fixed_amount"] + v * r["rate"] / 10000
                hits += 1
        if not hits:
            unmatched += n
    return amounts, sum(costs.values()), unmatched


def ids(keys):
    return ", ".join(map(str, sorted(keys)))


async def solve(s, folder):
    fees = json.loads((CONTEXT / "fees.json").read_text(), parse_float=D)
    rules, selected = project(folder, fees)
    checks = []

    async def query(*args, **kwargs):
        return await aggregate(s, checks, *args, **kwargs)

    raw = CONTEXT / "payments.csv"
    countries = await query(raw, "issuing_country")
    ip = await query(raw, "ip_country has_fraudulent_dispute", "eur_amount")
    await query(
        raw, "has_fraudulent_dispute", "eur_amount", merchant="Martinis_Fine_Steakhouse"
    )
    options = dict(zip(["NL", "BE", "ES", "FR"], "ABCD", strict=True))

    def ratio(country):
        loss = ip[country, "True"][1]
        return loss / (loss + ip[country, "False"][1])

    top = max(options, key=ratio)
    answers = {
        5: max(countries, key=countries.get)[0],
        49: f"{options[top]}. {top}",
        70: "Not Applicable",
    }
    avg = await query(rules, "condition", "fee")
    for task in (1273, 1305):
        n, v = avg[str(task),]
        answers[task] = f"{v / n:.6f}"
    answers[1464] = ids(int(k) for (k,) in await query(rules, "id", condition="1464"))
    monthly = await query(selected, "month fraud", "amount")
    jan = conditions("1", monthly)
    mar = conditions("3", monthly)
    cols = "scheme credit aci domestic"
    unmatched = {}
    for task, where, terms in [
        (1681, {"month": "1", "day": "10"}, jan),
        (1753, {"month": "3"}, mar),
        (1871, {"month": "1"}, jan),
    ]:
        grouped = await query(selected, cols, "amount", **where)
        amounts, _, unmatched[task] = charges(grouped, fees, terms)
        if task == 1871:
            (rate,) = [f["rate"] for f in fees if f["ID"] == 384]
            answers[task] = f"{amounts[384] * (1 - rate) / 10000:.14f}"
        else:
            answers[task] = ids(amounts)
    fraud = await query(selected, cols, "amount", month="1", fraud="True")
    costs = {}
    for choice in "ABCDEFG":
        _, cost, unmatched[choice] = charges(fraud, fees, jan, choice)
        costs[choice] = cost
    chosen = min(costs, key=costs.get)
    answers[2697] = f"{chosen}:{costs[chosen]:.2f}"
    return {"answers": answers, "audit": checks, "unmatched_rows": unmatched}


async def main():
    start = time.monotonic()
    pin = receipt()
    folder = Path(tempfile.mkdtemp(dir=C02, prefix="development-"))
    (folder / "receipt.json").write_text(json.dumps(pin))
    with (
        tempfile.TemporaryDirectory(dir=C02) as td,
        patch.dict(os.environ, MODEL_POOL_HOME=td),
    ):
        async with server() as (session, _):
            require(
                "stats" in (await call(session, "capabilities", {}))["contracts"],
                "Operation",
            )
            result = await solve(session, Path(td))
    seconds = time.monotonic() - start
    require(seconds + 50 < pin["suite_seconds"] and pin == receipt(), "Budget or drift")
    out = folder / "predictions.json"
    out.write_text(json.dumps(result, allow_nan=False))
    print(
        json.dumps(
            {
                "receipt": pin,
                "seconds": seconds,
                "initial_serialization_failure_seconds_upper": 50,
                "folder": folder.name,
                "sealed": digest(out),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
