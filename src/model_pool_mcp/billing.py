"""Reconcile explicit monetary fields without inferring tax rates or payments."""

import re
from decimal import Decimal

from .contracts import PoolError
from .decisions import normalize

_LABELS = {
    "subtotal": r"sub[ -]?total",
    "discount": r"desconto|discount",
    "shipping": r"portes|shipping|delivery fee",
    "tax": r"(?:iva|tax|vat)(?:\s*\(?\d{1,2}(?:[.,]\d{1,2})?\s*%\)?)?",
    "total": r"grand total|invoice total|total(?: com iva| c/ iva| final| da fatura)?",
    "paid": r"amount paid|payment received|adiantamento|valor pago|montante pago",
    "due": r"total a pagar|valor a pagar|montante a pagar|amount due|balance due|total due",
}
_CURRENCY = r"eur|usd|gbp|€|\$|£"
# Require consistent thousands separators and exactly two decimal places.
_NUMBER = r"(?P<number>\d{1,12}[.,]\d{2}|\d{1,3}(?:,\d{3})+\.\d{2}|\d{1,3}(?:\.\d{3})+,\d{2}|\d{1,3}(?: \d{3})+[.,]\d{2})"
_MONEY = re.compile(
    rf"(?P<before>{_CURRENCY})?\s*{_NUMBER}\s*(?P<after>{_CURRENCY})?",
    re.IGNORECASE,
)
_CODED_MONEY = re.compile(
    rf"(?:(?P<before>[A-Z]{{3}})\s+)?{_NUMBER}(?:\s+(?P<after>[A-Z]{{3}}))?",
    re.ASCII,
)
_FIELD = re.compile(
    r"^(?:"
    + "|".join(f"(?P<{k}>{v})" for k, v in reversed(_LABELS.items()))
    + r")(?=\s|[:=]|$)\s*[:=]?\s*",
    re.IGNORECASE,
)
_ID = re.compile(
    r"^(?:fatura|factura|invoice)(?:\s+(?:number|no\.?|n[ºo]?\.?))?\s*[:#]\s*(\S+)$",
    re.IGNORECASE,
)


def invoice(pages, question="", *, expected_currency=None):
    """The caller may require a literal printed code. Never infer or convert money."""
    money = _MONEY if expected_currency is None else _CODED_MONEY
    evidence = {}
    values = {}
    identities = set()
    currencies = set()
    for page, text in pages:
        for i, raw in enumerate(text.splitlines(), 1):
            line = " ".join(raw.split())
            identity = _ID.fullmatch(line)
            if identity:
                identities.add(identity[1])
                if len(identities) > 1:
                    raise PoolError("multiple_invoices", "Select a single invoice")
            field = _FIELD.match(line)
            if not field:
                continue
            key = field.lastgroup
            tail = line[field.end() :]
            match = money.fullmatch(tail)
            if not match:
                if re.search(r"\d", tail):
                    raise PoolError("invalid_amount", "Unrecognized monetary field")
                continue
            printed = [s for s in (match["before"], match["after"]) if s]
            if expected_currency is not None and printed != [expected_currency]:
                raise PoolError(
                    "currency_mismatch", "Require one matching currency code per amount"
                )
            for symbol in printed:
                currencies.add({"€": "EUR", "£": "GBP"}.get(symbol, symbol.upper()))
            if len(currencies) > 1:
                raise PoolError("currency_mismatch", "Amounts use different currencies")
            value = Decimal(re.sub(r"\D", "", match["number"])) / 100
            if key in values:
                if value != values[key]:
                    raise PoolError("conflicting_totals", "Inconsistent amounts")
                if key in ("discount", "shipping", "tax", "paid"):
                    raise PoolError(
                        "duplicate_adjustment", "Repeated adjustment requires review"
                    )
                continue
            values[key] = value
            evidence[key] = {
                "page": page,
                "line": i,
                "label": field[key],
                "amount": f"{value:.2f}",
            }
    if not values.keys() & {"total", "due"}:
        raise PoolError("unverified_total", "No labelled amount")
    # Distinguish the invoice total before payments from the balance owed.
    total = values.get("total")
    due = values.get("due")
    paid = values.get("paid")
    if total is None and paid is not None:
        raise PoolError(
            "unverified_total", "Missing gross total for payment reconciliation"
        )
    checks = []
    if {"subtotal", "tax"} <= values.keys():
        computed = (
            values["subtotal"]
            - values.get("discount", 0)
            + values.get("shipping", 0)
            + values["tax"]
        )
        if computed != (total if total is not None else due):
            raise PoolError(
                "arithmetic_mismatch",
                "Subtotal, adjustments and tax disagree with total",
            )
        checks.append("subtotal_to_total")
    if total is not None and due is not None:
        if total - values.get("paid", 0) != due:
            raise PoolError(
                "balance_mismatch", "Payments and amount due do not reconcile"
            )
        checks.append("total_to_balance")
    balance_requested = bool(
        re.search(
            r"\b(?:a pagar|amount due|balance due|por pagar)\b", normalize(question)
        )
    )
    limitations = []
    if "subtotal_to_total" not in checks:
        limitations.append("Missing subtotal or tax for an independent total check.")
    if due is None and (paid is not None or balance_requested):
        limitations.append(
            "No explicit balance due. Do not treat the invoice total as the balance."
        )
    if total is None:
        limitations.append("Only the balance is printed. The invoice total is unknown.")
    return {
        "total": evidence.get("total", {}).get("amount"),
        "amount_due": evidence.get("due", {}).get("amount"),
        "currency": next(iter(currencies), None),
        **({"matched_currency": expected_currency} if expected_currency else {}),
        "arithmetic_checked": not limitations,
        "checks": checks,
        "evidence": evidence,
        "limitations": limitations,
    }
