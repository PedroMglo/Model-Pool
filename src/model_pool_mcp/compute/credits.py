"""Modal Starter credit admission and confirmed billing evidence in USD cents."""

from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from .account_evidence import AccountEvidence
from .contracts import utcnow

USAGE_LIMIT_CENTS = 3000
USABLE_CENTS = 2700
CREATE_SECONDS = 160
SANDBOX_SECONDS = 180
RELEASE_SECONDS = 70
RECOVERY_LOOKUP_SECONDS = 10
CPU_CORES = 1
MEMORY_MIB = 4096
PRICING_SOURCE = "https://modal.com/pricing"


class CreditsExhausted(ValueError):
    """The available included credit cannot cover the required reservation."""


def estimated_t4_usd_per_second():
    # Conservative rates include non-preemptible CPU/RAM and historical higher T4 pricing.
    # Price the entire creation, lifetime and cleanup budgets at full caps.
    return (
        Decimal("0.000164")
        + CPU_CORES * Decimal("0.00003942")
        + (Decimal(MEMORY_MIB) / 1024) * Decimal("0.00000667")
    )


def pilot_reserve_cents():
    budget_seconds = (
        CREATE_SECONDS + SANDBOX_SECONDS + RELEASE_SECONDS + RECOVERY_LOOKUP_SECONDS
    )
    return int(
        (budget_seconds * estimated_t4_usd_per_second() * 100).to_integral_value(
            rounding=ROUND_CEILING
        )
    )


def starter_balance(db, account_ref, *, workspace=None, exclude_attempt=None):
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='account_evidence'"
    ).fetchone():
        raise ValueError("The approved workspace has no billing observation")
    row = db.execute(
        "SELECT body, observed FROM account_evidence WHERE provider='modal' AND account=?",
        (account_ref,),
    ).fetchone()
    if row is None:
        raise ValueError("The approved workspace has no billing observation")
    if workspace is not None:
        has_scope = db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='modal_billing_workspace'"
        ).fetchone()
        if not has_scope or not db.execute(
            """SELECT 1 FROM modal_billing_workspace
               WHERE account=? AND observed=? AND workspace=?""",
            (account_ref, row[1], workspace),
        ).fetchone():
            raise ValueError("Record a billing observation for the selected Modal workspace")
    now = utcnow()
    (observation,) = AccountEvidence.model_validate_json(row[0]).observations
    facts = observation.facts
    if (
        facts is None
        or not observation.observed_at
        <= now
        < observation.observed_at + timedelta(minutes=15)
        or facts.net_spend_limit_cents != 0
        or not 0 < facts.usage_limit_cents <= USAGE_LIMIT_CENTS
        or not facts.cycle_start <= now.date() <= facts.cycle_end_inclusive
    ):
        raise ValueError(
            "A fresh Modal Starter billing observation with a zero spend cap is required"
        )
    (pending,) = db.execute(
        """SELECT COALESCE(SUM(MAX(json_extract(body, '$.credit.reserved_cents'),
                               COALESCE(json_extract(body, '$.credit.confirmed_usage_cents'), 0))), 0)
           FROM receipt WHERE (
               json_extract(body, '$.credit.status') = 'pending'
               OR (
                   json_extract(body, '$.credit.status') = 'covered'
                   AND julianday(json_extract(body, '$.credit.confirmed_at')) >= julianday(?)
               )
           ) AND json_extract(body, '$.decision.alternatives[' ||
               json_extract(body, '$.decision.selected_index') || '].target.account_ref') = ?
           AND id != ?""",
        (observation.observed_at.isoformat(), account_ref, exclude_attempt or ""),
    ).fetchone()
    headroom = min(
        USABLE_CENTS - facts.usage_cents,
        facts.usage_limit_cents - facts.usage_cents,
        facts.displayed_credits_cents,
    )
    return observation.observed_at, facts, max(0, headroom - pending), pending


def check_budget(db, account_ref, amount, *, workspace=None, exclude_attempt=None):
    observed_at, _, remaining, _ = starter_balance(
        db, account_ref, workspace=workspace, exclude_attempt=exclude_attempt
    )
    if remaining < amount:
        raise CreditsExhausted("Insufficient unreserved Modal Starter credits")
    return observed_at


def confirm_billing(ledger, receipt, cents, observed_at):
    credit = receipt.credit
    if (
        credit is None
        or credit.status != "pending"
        or not receipt.released_at
        or not receipt.released_at <= observed_at <= utcnow()
    ):
        raise ValueError("Billing confirmation must cover an exact released attempt")
    updated = receipt.model_copy(
        update={
            "sequence": receipt.sequence + 1,
            "credit": credit.model_copy(
                update={
                    "status": "covered",
                    "confirmed_usage_cents": cents,
                    "confirmed_at": observed_at,
                    "confirmation_source": "operator-verified-modal-billing",
                }
            ),
        }
    )
    if not ledger.save(updated, previous=receipt.sequence):
        raise ValueError("The attempt changed. Read the updated receipt and retry.")
    return updated
