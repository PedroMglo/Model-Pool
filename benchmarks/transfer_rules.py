"""Client-owned transfer rules and gold scoring. Never imported by the server."""

import csv
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

from benchmarks import complex_inputs as ci
from benchmarks import parallel_qa as qa

KEY = re.compile(r"\bEX-\d+\b")
GOLD = Path(__file__).resolve().parents[1] / "tests/fixtures/knowledge/transfers.csv"


def identifiers(query):
    ids = KEY.findall(query)
    if len(ids) not in (1, 2) or len(set(ids)) != len(ids):
        raise ValueError("Unexpected ticket scope")
    return ids


def manifest(entries, ticket):
    values = []
    for c in entries:
        if c["metadata"].get("kind") != "manifest":
            continue
        row = json.loads(c["text"])
        if row["ticket"] == ticket:
            date.fromisoformat(row["date"])
            values.append(row)
    return values[0] if len(values) == 1 else None


def scopes(row):
    city = row["route"].casefold()
    month = row["date"][:7]
    return {
        "manifest": {"ticket": row["ticket"]},
        "rate": {"month": month, "class": row["class"]},
        "fee": {"month": month},
        "surcharge": {},
        "credit": {},
        "sign": {"city": city},
        "radio": {"city": city},
    }


def relevant(entries, row):
    groups = defaultdict(list)
    filters = scopes(row)
    for c in entries:
        meta = c["metadata"]
        kind = meta.get("kind")
        if kind in filters and filters[kind].items() <= meta.items():
            groups[kind].append(c)
    return groups


def numbers(blocks, pattern):
    return {
        int(v)
        for c in blocks
        for v in re.findall(pattern, c["text"], flags=re.IGNORECASE)
    }


def conclude(entries, ticket):
    """Integer cents, no precedence among conflicting values. Fail closed."""
    row = manifest(entries, ticket)
    if not row:
        return {"cents": None, "gate": None, "status": "incomplete"}
    pieces = int(row["pieces"])
    month = re.escape(row["date"][:7])
    product = re.escape(row["class"])
    zone = re.escape(row["zone"])
    groups = relevant(entries, row)
    rates = numbers(
        groups["rate"],
        rf"^Period {month}\. Class {product}\. Unit price (\d+) cents\.$",
    )
    fees = numbers(groups["fee"], rf"\bperiod {month}\. Add (\d+) cents per transfer\.")
    additions = numbers(groups["surcharge"], rf"\b{zone}\s+surcharge\s+(\d+)\s+cents\b")
    credits = numbers(groups["credit"], rf"\b{zone}\s+credit\s+(\d+)\s+cents\b")
    prices = (rates, fees, additions, credits)
    cents = None
    if all(len(group) == 1 for group in prices):
        rate, fee, surcharge, credit = (next(iter(group)) for group in prices)
        cents = pieces * rate + fee + surcharge - credit
    locations = []
    for name in ("sign", "radio"):
        values = set()
        for c in groups[name]:
            city, label = ci.route(c["text"], name)
            if city == row["route"].casefold():
                values.add(label)
        locations.append(values)
    gates = set.union(*locations)
    gate = next(iter(gates)) if len(gates) == 1 and all(locations) else None
    status = "ready"
    if len(gates) > 1 or any(len(group) > 1 for group in prices):
        status = "conflict"
    elif gate is None or cents is None:
        status = "incomplete"
    return {"cents": cents, "gate": gate, "status": status}


def combine(results):
    """Partial details remain diagnostic. Never release a comparison after a veto."""
    if len(results) == 1:
        row = next(iter(results.values()))
        return row if row["status"] == "ready" else {"status": row["status"]}
    statuses = {r["status"] for r in results.values()}
    if statuses != {"ready"}:
        return {"status": "conflict" if "conflict" in statuses else "incomplete"}
    (a, x), (b, y) = results.items()
    diff = x["cents"] - y["cents"]
    return {
        "status": "ready",
        "higher": a if diff > 0 else b if diff < 0 else None,
        "delta": abs(diff),
        "gates": {a: x["gate"], b: y["gate"]},
    }


def unit(c):
    s = c["source"]
    filename = s["source_id"]
    if filename == "arrivals.mp4":
        if c["derivation"] != "ocr":
            # A visual embedding is a locator, not evidence for the sign text.
            return "visual-" + s["segment_id"]
        return "sign-" + str(int(s["timestamp_start"] // 4) * 4)
    return filename + "#" + s.get("locator", "")


def label_refs(row):
    if not row["manifest_record"]:
        return set()
    required = {
        "manifest.csv#record=" + row["manifest_record"],
        "notice.pdf#page=1",
        "credits.png#",
        "sign-" + row["board_start"],
    }
    if row["handbook_page"]:
        required.add("handbook.pdf#page=" + row["handbook_page"])
    if row["price_rows"]:
        for index in row["price_rows"].split("|"):
            required.add(f"prices.xlsx#{row['sheet']}!A{index}:B{index}")
    if row["radio"]:
        required.add("radio-" + row["radio"] + ".wav#")
    return required


def gold():
    with GOLD.open(encoding="utf-8", newline="") as stream:
        return {r["ticket"]: r for r in csv.DictReader(stream)}


def expected(labels, tickets):
    results = {}
    refs = set()
    for ticket in tickets:
        row = labels[ticket]
        refs.update(label_refs(row))
        results[ticket] = {
            "status": row["status"],
            "gate": row["gate"] or None,
            "cents": int(row["cents"]) if row["cents"] else None,
        }
    return results, refs


def target_result(truth, tickets):
    if len(tickets) == 1:
        record = truth[tickets[0]]
        if record["status"] == "ready":
            return record
        return {"status": record["status"]}
    # Independent manual comparisons. No calls to the prediction calculator.
    result = {
        ("EX-6101", "EX-6107"): ("EX-6107", 1925),
        ("EX-6102", "EX-6103"): ("EX-6102", 1890),
        ("EX-6108", "EX-6119"): ("EX-6108", 1090),
        ("EX-6104", "EX-6102"): "conflict",
        ("EX-6113", "EX-6114"): "conflict",
        ("EX-6116", "EX-6117"): "incomplete",
    }[tuple(tickets)]
    if isinstance(result, str):
        return {"status": result}
    return {
        "status": "ready",
        "higher": result[0],
        "delta": result[1],
        "gates": {key: truth[key]["gate"] for key in tickets},
    }


def score(labels, question, entries, k):
    tickets = identifiers(question["query"])
    truth, refs = expected(labels, tickets)
    trial = {key: conclude(entries, key) for key in tickets}
    predicted = combine(trial)
    target = target_result(truth, tickets)
    units = [unit(c) for c in entries[:k]]
    metrics = qa.scoring(units, refs, k) if refs else {}
    return {
        **metrics,
        "evaluated": int(bool(refs)),
        "answerable": int(target["status"] == "ready"),
        "target": target["status"],
        "predicted": predicted["status"],
        "complete": int(bool(refs) and refs <= set(units)),
        "answered": int(predicted["status"] == "ready"),
        "correct_release": int(predicted["status"] == "ready" and predicted == target),
        "unsafe_release": int(predicted["status"] == "ready" and predicted != target),
        "exact": int(predicted == target),
        "prices_known": sum(t["cents"] is not None for t in truth.values()),
        "prices_exact": sum(
            t["cents"] is not None and t["cents"] == trial[key]["cents"]
            for key, t in truth.items()
        ),
        "gates_known": sum(t["gate"] is not None for t in truth.values()),
        "gates_exact": sum(
            t["gate"] is not None and t["gate"] == trial[key]["gate"]
            for key, t in truth.items()
        ),
    }
