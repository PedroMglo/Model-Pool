"""Private, read-only provider evidence scoped to an operator account alias."""

from datetime import date, timedelta
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from .contracts import Contract, OpaqueId, Slug

QuotaSeconds = Annotated[int, Field(ge=0, strict=True)]
UsdCents = Annotated[int, Field(ge=0, strict=True)]
ACCOUNT_EVIDENCE_TTL = timedelta(minutes=15)


def observation_is_fresh(observed_at, as_of):
    return (
        observed_at.tzinfo is not None
        and observed_at <= as_of < observed_at + ACCOUNT_EVIDENCE_TTL
    )


class QuotaScope(Contract):
    limit_seconds: QuotaSeconds | None = None
    used_seconds: QuotaSeconds | None = None
    remaining_seconds: QuotaSeconds | None = None

    @model_validator(mode="after")
    def check_limit(self):
        if self.limit_seconds is not None and any(
            value is not None and value > self.limit_seconds
            for value in (self.used_seconds, self.remaining_seconds)
        ):
            raise ValueError("Quota observation outside provider limit")
        return self


class ColabT4Spec(Contract):
    variant: Literal["VARIANT_GPU"]
    accelerator: Literal["T4"]
    shape: Literal["SHAPE_STANDARD", "SHAPE_HIGHMEM"]


class ColabTPUV5e1Spec(Contract):
    variant: Literal["VARIANT_TPU"]
    accelerator: Literal["V5E1"]
    shape: Literal["SHAPE_STANDARD"]


class RuntimeEligibility(Contract):
    catalogued: QuotaSeconds
    eligible: QuotaSeconds
    ineligible: QuotaSeconds
    eligible_t4: tuple[ColabT4Spec, ...] = ()
    eligible_tpu_v5e1: ColabTPUV5e1Spec | None = None

    @model_validator(mode="after")
    def check_counts(self):
        if (
            self.eligible + self.ineligible > self.catalogued
            or len(self.eligible_t4) + (self.eligible_tpu_v5e1 is not None)
            > self.eligible
        ):
            raise ValueError("Inconsistent runtime-spec counts")
        return self


class ModalStarterBilling(Contract):
    plan: Literal["starter"]
    currency: Literal["USD"]
    cycle_start: date
    cycle_end_inclusive: date
    displayed_credits_cents: UsdCents
    usage_cents: UsdCents
    usage_limit_cents: UsdCents
    net_spend_limit_cents: UsdCents

    @model_validator(mode="after")
    def check_cycle(self):
        if self.cycle_start > self.cycle_end_inclusive:
            raise ValueError("Invalid billing cycle")
        return self


class AccountObservation(Contract):
    tool: Literal[
        "get_accelerator_quota", "get_subscription", "list_runtime_specs", "usage-and-billing"
    ]
    observed_at: AwareDatetime
    status: Literal["observed", "unresolved", "failed", "tool-missing"]
    stage: Slug | None = None
    reason: Annotated[str, Field(pattern=r"^[a-zA-Z][a-zA-Z0-9._-]{0,119}$")] | None = (
        None
    )
    status_code: Annotated[int, Field(ge=100, le=599)] | None = None
    code: int | None = None
    facts: (
        dict[Literal["gpu-weekly", "tpu-weekly"], QuotaScope]
        | RuntimeEligibility
        | ModalStarterBilling
        | Literal["free", "pro", "pro-plus"]
        | None
    ) = None

    @model_validator(mode="after")
    def check_facts(self):
        fact_types = {
            "get_accelerator_quota": dict,
            "get_subscription": str,
            "list_runtime_specs": RuntimeEligibility,
            "usage-and-billing": ModalStarterBilling,
        }
        if self.status == "observed":
            if not isinstance(self.facts, fact_types[self.tool]) or self.facts == {}:
                raise ValueError("Missing or incompatible provider facts")
        elif self.facts is not None:
            raise ValueError("Only successful provider observations contain facts")
        return self


class AccountEvidence(Contract):
    schema_version: Literal["1.0.0"] = "1.0.0"
    provider_id: Literal["kaggle", "google-colab", "modal"]
    source: Literal["official_mcp", "official-workspace-ui"] = "official_mcp"
    access: Literal["operator-oauth", "operator-existing-token", "operator-supervised-ui"]
    account_ref: OpaqueId
    observations: Annotated[
        tuple[AccountObservation, ...], Field(min_length=1, max_length=2)
    ]

    @model_validator(mode="after")
    def check_scope(self):
        expected = {
            "kaggle": {"get_accelerator_quota"},
            "google-colab": {"get_subscription", "list_runtime_specs"},
            "modal": {"usage-and-billing"},
        }[self.provider_id]
        tools = tuple(observation.tool for observation in self.observations)
        if set(tools) != expected or len(tools) != len(expected):
            raise ValueError("Observation does not match the provider account scope")
        if self.access == "operator-oauth" and self.provider_id != "kaggle":
            raise ValueError("The interactive OAuth check is specific to Kaggle")
        modal = self.provider_id == "modal"
        if modal != (self.source == "official-workspace-ui") or modal != (
            self.access == "operator-supervised-ui"
        ):
            raise ValueError("Modal workspace billing evidence requires supervised UI provenance")
        return self

    @property
    def observed_at(self):
        return max(observation.observed_at for observation in self.observations)

    def report(self, as_of):
        observations = []
        quota = []
        for observation in self.observations:
            fresh = observation_is_fresh(observation.observed_at, as_of)
            details = observation.model_dump(mode="json")
            details["fresh"] = fresh
            if not fresh:
                details["facts"] = None
            observations.append(details)
            if observation.tool != "get_accelerator_quota" or not observation.facts:
                continue
            for scope, facts in observation.facts.items():
                quota.append(
                    {
                        "scope": scope,
                        "fresh": fresh,
                        "provider": self.provider_id,
                        "account": self.account_ref,
                        "source": self.source,
                        "plan": None,
                        "refusals": None,
                        "user_budget_hours": None,
                        "official_remaining_hours": facts.remaining_seconds / 3600
                        if fresh and facts.remaining_seconds is not None
                        else None,
                        "official_used_hours": facts.used_seconds / 3600
                        if fresh and facts.used_seconds is not None
                        else None,
                        "official_limit_hours": facts.limit_seconds / 3600
                        if fresh and facts.limit_seconds is not None
                        else None,
                    }
                )
        return observations, quota
