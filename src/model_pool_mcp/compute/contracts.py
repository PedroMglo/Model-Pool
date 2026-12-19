"""Private, versioned compute contracts. The public Request stays unchanged."""

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,119}$")]
OpaqueId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Count = Annotated[int, Field(ge=0)]
POLICY_VERSION = "1.0.0"


def utcnow():
    return datetime.now(timezone.utc)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Target(Contract):
    provider_id: Slug
    plan_id: Slug
    resource_id: Slug
    device_kind: Literal["cpu", "gpu", "tpu"]
    hardware: Slug | None = None
    account_ref: OpaqueId | None = None

    @property
    def external(self):
        return self.provider_id != "local"

    @model_validator(mode="after")
    def check_scope(self):
        if not self.external and self.account_ref is not None:
            raise ValueError("Local resources have no provider account")
        return self


LOCAL_CPU = Target(
    provider_id="local", plan_id="host", resource_id="cpu", device_kind="cpu"
)


class Implementation(Contract):
    implementation_id: Slug
    revision: Slug | None = None
    capability: Slug
    engine: Slug
    device_kind: Literal["cpu", "gpu", "tpu"] = "cpu"
    semantics: Slug | None = None
    precision: Slug | None = None
    representation: Slug | None = None


class Workload(Contract):
    capability: Slug
    workload_class: Slug
    size: Count
    unit: Literal["items", "characters", "encoded-bytes"]
    visibility: Literal["private", "public", "synthetic"] = "private"
    semantics: Slug | None = None
    precision: Slug | None = None
    representation: Slug | None = None


class TimingEstimate(Contract):
    source: Literal["measured-history", "synthetic"]
    p50_ms: NonNegative
    p95_ms: NonNegative
    samples: Annotated[int, Field(ge=1)]
    observed_from: AwareDatetime
    observed_until: AwareDatetime

    @model_validator(mode="after")
    def check_order(self):
        if self.p50_ms > self.p95_ms or self.observed_from > self.observed_until:
            raise ValueError("Inconsistent timing evidence")
        return self


class Alternative(Contract):
    implementation: Implementation
    target: Target
    reasons: tuple[Slug, ...] = ()
    estimate: TimingEstimate | None = None


class RoutingDecision(Contract):
    policy_version: Literal["1.0.0"] = POLICY_VERSION
    alternatives: Annotated[tuple[Alternative, ...], Field(max_length=32)] = ()
    selected_index: Count | None = None
    rationale: Slug

    @model_validator(mode="after")
    def check_selection(self):
        if self.selected_index is not None and (
            self.selected_index >= len(self.alternatives)
            or self.alternatives[self.selected_index].reasons
        ):
            raise ValueError("Selected tuple must be admitted")
        return self

    @property
    def selection(self):
        return (
            None
            if self.selected_index is None
            else self.alternatives[self.selected_index]
        )


class Receipt(Contract):
    schema_version: Literal["1.0.0"] = "1.0.0"
    source: Literal["local-worker", "synthetic"]
    request_id: OpaqueId
    job_id: OpaqueId
    attempt_id: OpaqueId
    operation_index: Count
    workload: Workload
    decision: RoutingDecision | None = None
    target: Target | None = None
    assignment_id: OpaqueId | None = None
    device_refs: Annotated[tuple[OpaqueId, ...], Field(max_length=16)] = ()
    owned: bool = False
    allocation_unknown: bool = False
    state: Literal[
        "planned", "allocating", "assigned", "running", "releasing", "final"
    ] = "planned"
    sequence: Count = 0
    outcome: (
        Literal[
            "completed",
            "failed",
            "timeout",
            "cancelled",
            "interrupted",
            "refused",
            "rejected",
        ]
        | None
    ) = None
    error_code: Slug | None = None
    created_at: AwareDatetime
    assigned_at: AwareDatetime | None = None
    ended_at: AwareDatetime | None = None
    release_requested_at: AwareDatetime | None = None
    released_at: AwareDatetime | None = None
    release_status: Literal[
        "unassigned", "pending", "confirmed", "failed", "unknown"
    ] = "unassigned"
    elapsed_ms: NonNegative | None = None
    worker_pipeline_ms: NonNegative | None = None
    teardown_ms: NonNegative | None = None
    cpu_core_seconds: NonNegative | None = None
    active_device_seconds: NonNegative | None = None
    peak_worker_rss_kib: Count | None = None

    @model_validator(mode="after")
    def check_invariants(self):
        stamps = [self.created_at, self.assigned_at, self.ended_at]
        known = [stamp for stamp in stamps if stamp is not None]
        if known != sorted(known):
            raise ValueError("Unordered execution timestamps")
        release_stamps = [self.assigned_at, self.release_requested_at, self.released_at]
        known_release = [stamp for stamp in release_stamps if stamp is not None]
        if known_release != sorted(known_release):
            raise ValueError("Unordered release timestamps")
        assignment_parts = (self.target, self.assigned_at, self.assignment_id)
        assigned = all(part is not None for part in assignment_parts)
        if not assigned and any(part is not None for part in assignment_parts):
            raise ValueError("Assignment requires a target, ID and timestamp")
        if assigned and self.allocation_unknown:
            raise ValueError("A known assignment cannot have unknown allocation")
        if assigned and self.target.external and self.target.account_ref is None:
            raise ValueError("External usage requires an account scope")
        if self.release_status != "unassigned" and not self.owned:
            raise ValueError("Release status applies only to owned assignments")
        if self.owned and (not assigned or self.release_status == "unassigned"):
            raise ValueError("Ownership requires an assignment and release status")
        if (self.release_status == "confirmed") != (self.released_at is not None):
            raise ValueError("Release confirmation requires an observed timestamp")
        if (self.state == "final") != (self.outcome is not None) or (
            self.outcome is None
        ) != (self.ended_at is None):
            raise ValueError("Terminal outcome requires a final receipt")
        if self.outcome == "completed" and not assigned:
            raise ValueError("Completion requires an actual assignment")
        if len(set(self.device_refs)) != len(self.device_refs) or (
            self.device_refs and (not assigned or self.target.device_kind == "cpu")
        ):
            raise ValueError(
                "Accelerator device references must be distinct and assigned"
            )
        if self.active_device_seconds is not None and (
            not self.device_refs
            or self.released_at is None
            or self.active_device_seconds
            > (
                (self.released_at - self.assigned_at).total_seconds()
                * len(self.device_refs)
            )
        ):
            raise ValueError(
                "Measured accelerator activity exceeds verified allocation"
            )
        return self
