"""Private, versioned compute contracts. The public Request stays unchanged."""

from datetime import datetime, timezone
from math import exp, sqrt
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,119}$")]
OpaqueId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Count = Annotated[int, Field(ge=0)]
DeviceRuntimeStatus = Literal[
    "active", "suspended", "suspending", "resuming", "error", "unsupported", "unknown"
]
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
    input_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None


EmbeddingTokenCount = Annotated[int, Field(ge=1, le=512, strict=True)]


class EmbeddingShape(Contract):
    role: Literal["query", "passage"]
    token_counts: Annotated[
        tuple[EmbeddingTokenCount, ...], Field(min_length=1, max_length=16)
    ]
    runtime_version: Slug
    threads: Annotated[int, Field(ge=1, le=16)]

    @model_validator(mode="after")
    def check_order(self):
        if self.token_counts != tuple(sorted(self.token_counts)):
            raise ValueError("Token counts must be sorted")
        return self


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


Availability = Literal[
    "requestable",
    "available",
    "allocated",
    "queued",
    "unavailable",
    "refused",
    "cancel_pending",
    "cancelled",
    "unknown",
]
QueueState = Literal[
    "queued",
    "allocated",
    "cancel_requested",
    "cancelled",
    "expired",
    "refused",
    "unknown",
]


class QueueEvidence(Contract):
    """Sanitized projection of the PR #19 queue record."""

    state: QueueState
    request_ref: OpaqueId | None = None
    entered_at: AwareDatetime | None = None
    wait_elapsed_seconds: NonNegative | None = None
    estimated_remaining_wait_seconds: NonNegative | None = None
    estimated_wait_source: Literal["provider_reported", "empirical", "unknown"] = (
        "unknown"
    )
    estimate_sample_count: Annotated[int, Field(gt=0)] | None = None
    max_wait_seconds: Annotated[int, Field(gt=0)] | None = None
    deadline_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_estimate(self):
        if (
            self.estimated_wait_source == "unknown"
            and self.estimated_remaining_wait_seconds is not None
        ):
            raise ValueError("An estimate needs evidence")
        if (
            self.estimated_wait_source == "empirical"
            and self.estimate_sample_count is None
        ):
            raise ValueError("An empirical estimate needs a sample count")
        if self.entered_at and self.deadline_at and self.deadline_at < self.entered_at:
            raise ValueError("Queue deadline precedes entry")
        return self


class QueueTransition(Contract):
    state: QueueState
    observed_at: AwareDatetime


class Alternative(Contract):
    implementation: Implementation
    target: Target
    reasons: tuple[Slug, ...] = ()
    estimate: TimingEstimate | None = None
    evidence_observed_at: AwareDatetime | None = None
    availability: Availability | None = None
    queue: QueueEvidence | None = None
    quota_scope_id: Slug | None = None
    fixture_quota_remaining_seconds: Count | None = None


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


class NotebookMeasurement(Contract):
    fixture_id: Slug
    engine_version: Slug
    precision: Literal["fp32"]
    confirmation_source: Literal[
        "colab-notebook-ui", "colab-remote-mcp", "modal-sandbox"
    ]
    held_out_accuracy: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
    benchmark_size: Literal["small", "medium", "large"] | None = None
    prediction_digest: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None
    data_digest: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None
    transfer_ms: NonNegative | None = None
    training_samples: Annotated[int, Field(gt=0)]
    held_out_samples: Annotated[int, Field(gt=0)]
    setup_ms: NonNegative
    computation_wall_ms: NonNegative
    device_stream_elapsed_ms: NonNegative | None = None
    peak_tensor_bytes: Count | None = None
    free_device_bytes_before: Count | None = None
    total_device_bytes: Count | None = None
    # Reports must not sum observation bounds as exact allocated or active time.
    allocation_request_to_assignment_observation_ms: NonNegative
    observed_assignment_to_release_ms: NonNegative | None = None
    allocation_request_to_release_observation_ms: NonNegative | None = None

    @model_validator(mode="after")
    def check_measurements(self):
        if any(
            (value is None) != (self.benchmark_size is None)
            for value in (self.prediction_digest, self.data_digest, self.transfer_ms)
        ):
            raise ValueError(
                "Benchmark evidence requires size, fingerprints and transfer timing"
            )
        if (
            self.device_stream_elapsed_ms is not None
            and self.device_stream_elapsed_ms > self.computation_wall_ms + 1
        ):
            raise ValueError(
                "Measured stream time exceeds the synchronised computation wall time"
            )
        if self.total_device_bytes is not None and any(
            size is not None and size > self.total_device_bytes
            for size in (self.peak_tensor_bytes, self.free_device_bytes_before)
        ):
            raise ValueError("Observed device memory exceeds total")
        assigned_to_release = self.observed_assignment_to_release_ms
        request_to_release = self.allocation_request_to_release_observation_ms
        if (assigned_to_release is None) != (request_to_release is None) or (
            assigned_to_release is not None and assigned_to_release > request_to_release
        ):
            raise ValueError("Inconsistent observed allocation intervals")
        return self


class TensorProbeMeasurement(Contract):
    fixture_id: Slug
    jax_version: Slug
    jaxlib_version: Slug | None = None
    numpy_version: Slug
    precision: Literal["fp32-highest"]
    input_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    size: Annotated[int, Field(gt=0)]
    initialization_ms: NonNegative
    generation_ms: NonNegative
    input_staging_ms: NonNegative
    compilation_ms: NonNegative
    computation_ms: Annotated[
        tuple[NonNegative, ...], Field(min_length=1, max_length=256)
    ]
    result_staging_ms: NonNegative
    cases_wall_ms: NonNegative
    validated_cells: Annotated[int, Field(gt=0)]
    max_absolute_error: NonNegative

    @model_validator(mode="after")
    def check_phase_bounds(self):
        serial_ms = (
            self.generation_ms
            + self.input_staging_ms
            + self.compilation_ms
            + sum(self.computation_ms)
            + self.result_staging_ms
        )
        if serial_ms > self.cases_wall_ms + 1:
            raise ValueError("Serial tensor probe phases exceed its wall time")
        return self


class TensorCapacityMeasurement(Contract):
    fixture: Literal["torch-fp32-bmm-capacity-v1"]
    backend: Literal["cuda"]
    hardware: Literal["Tesla T4", "NVIDIA T4"]
    pytorch: Annotated[str, Field(pattern=r"^[a-z0-9.+-]{1,60}$")]
    numpy: Slug
    cuda: Slug
    batch: Literal[54]
    size: Literal[4096]
    repetitions: Literal[8]
    seed: Literal[18]
    precision: Literal["fp32"]
    input_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    sample_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    validated_cells: Literal[918]
    max_absolute_error: Literal[0.0]
    working_bytes: Count
    free_before_bytes: Count
    total_device_bytes: Count
    peak_tensor_bytes: Count
    peak_reserved_bytes: Count
    init_ms: NonNegative
    staging_ms: NonNegative
    generation_ms: NonNegative
    transfer_ms: NonNegative
    compute_ms: Annotated[tuple[NonNegative, ...], Field(min_length=8, max_length=8)]
    device_ms: Annotated[tuple[NonNegative, ...], Field(min_length=8, max_length=8)]
    verification_ms: NonNegative
    pipeline_ms: NonNegative

    @model_validator(mode="after")
    def check_capacity_and_phases(self):
        serial_ms = (
            self.init_ms + self.staging_ms + sum(self.compute_ms) + self.verification_ms
        )
        if not (
            self.working_bytes == 3 * self.batch * self.size**2 * 4
            and self.working_bytes + 2 * 2**30
            <= self.free_before_bytes
            <= self.total_device_bytes
            and self.working_bytes
            <= self.peak_tensor_bytes
            <= self.peak_reserved_bytes
            <= self.free_before_bytes
            and self.generation_ms + self.transfer_ms <= self.staging_ms + 1
            and serial_ms <= self.pipeline_ms + 1
            and all(
                0 < device <= wall + 5
                for device, wall in zip(self.device_ms, self.compute_ms, strict=True)
            )
        ):
            raise ValueError("Invalid tensor capacity memory or timings")
        return self


class EmbeddingMemoryObservation(Contract):
    process_peak_rss_kib: Annotated[int, Field(gt=0)]
    device_total_mib: Annotated[int, Field(gt=0)]
    device_used_mib: tuple[Count, Count, Count]

    @model_validator(mode="after")
    def check_capacity(self):
        if max(self.device_used_mib) > self.device_total_mib:
            raise ValueError("Sampled device memory exceeds capacity")
        return self


class EmbeddingProbeMeasurement(Contract):
    fixture_id: Slug
    revision: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    representation: Annotated[str, Field(min_length=1, max_length=200)]
    input_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    cpu_reference_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    runtime_version: Slug
    tokenizers_version: Slug
    numpy_version: Slug
    dimension: Literal[384]
    token_counts: Annotated[
        tuple[EmbeddingTokenCount, ...], Field(min_length=16, max_length=16)
    ]
    parity_bin_width: Literal[0.00006103515625]
    dependency_ms: NonNegative
    artifact_ms: NonNegative
    setup_ms: NonNegative
    embedding_ms: NonNegative
    pipeline_ms: NonNegative
    bootstrap_ms: NonNegative = 0
    memory: EmbeddingMemoryObservation | None = None

    @model_validator(mode="after")
    def check_phase_bounds(self):
        serial_ms = (
            self.bootstrap_ms
            + self.dependency_ms
            + self.artifact_ms
            + self.setup_ms
            + self.embedding_ms
        )
        if serial_ms > self.pipeline_ms + 1:
            raise ValueError("Serial embedding phases exceed fixture wall time")
        return self


class CreditReservation(Contract):
    currency: Literal["USD"] = "USD"
    reserved_cents: Count
    reserved_at: AwareDatetime
    status: Literal["pending", "covered", "not-submitted"] = "pending"
    confirmed_usage_cents: Count | None = None
    confirmed_at: AwareDatetime | None = None
    confirmation_source: Literal["operator-verified-modal-billing"] | None = None

    @model_validator(mode="after")
    def check_confirmation(self):
        confirmation = (
            self.confirmed_usage_cents,
            self.confirmed_at,
            self.confirmation_source,
        )
        if self.status == "covered":
            if (
                any(value is None for value in confirmation)
                or self.confirmed_at < self.reserved_at
            ):
                raise ValueError(
                    "Covered credits require dated provider billing evidence"
                )
        elif any(value is not None for value in confirmation):
            raise ValueError("Only covered credits may include billed usage")
        return self


ColabMcpPhase = Literal[
    "preflight", "allocation", "session", "execution", "release", "recovery"
]
ColabMcpOperation = Literal[
    "initialize",
    "list_tools",
    "get_subscription",
    "list_runtime_specs",
    "get_runtime",
    "create_runtime",
    "create_session",
    "execute_code",
    "delete_runtime",
]
COLAB_MCP_CALL_LIMIT = 64


class ColabMcpCall(Contract):
    phase: ColabMcpPhase
    operation: ColabMcpOperation
    elapsed_ms: NonNegative
    outcome: Literal["completed", "error-reply", "failed", "interrupted"]


class LeaseDecision(Contract):
    policy_version: Literal["1.0.0"] = "1.0.0"
    mode: Literal["ephemeral", "batch", "adaptive-warm"] = "ephemeral"
    reason: Slug
    successor_job_id: OpaqueId | None = None
    estimated_saved_ms: Count | None = None
    estimated_reserve_microusd: Count | None = None
    idle_until: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_mode(self):
        estimates = (
            self.successor_job_id,
            self.estimated_saved_ms,
            self.estimated_reserve_microusd,
        )
        if any(
            (value is None) != (self.mode == "ephemeral") for value in estimates
        ) or (self.idle_until is not None) != (self.mode == "adaptive-warm"):
            raise ValueError("Lease decision evidence is inconsistent with its mode")
        return self


class LeaseTask(Contract):
    request_id: OpaqueId
    operation_index: Count
    job_id: OpaqueId
    attempt_id: OpaqueId
    workload: Workload
    ready_at: AwareDatetime
    deadline: AwareDatetime
    started_at: AwareDatetime
    ended_at: AwareDatetime | None = None
    outcome: (
        Literal["completed", "failed", "timeout", "cancelled", "interrupted"] | None
    ) = None

    @model_validator(mode="after")
    def check_outcome(self):
        if not self.ready_at <= self.started_at < self.deadline or (
            (self.ended_at is None) != (self.outcome is None)
            or (self.ended_at is not None and self.ended_at < self.started_at)
        ):
            raise ValueError("Invalid lease task completion")
        return self


SLAB_FIXTURE = "absorbing-slab-tau1-v1"
SLAB_CHECKPOINTS = (100, 1_000, 10_000, 100_000, 1_000_000)
SLAB_REFERENCE = exp(-1)
SLAB_VALIDATION_STANDARD_ERRORS = 6


class PhotonCounts(Contract):
    samples: Annotated[int, Field(gt=0, le=SLAB_CHECKPOINTS[-1], strict=True)]
    transmitted: Annotated[int, Field(ge=0, le=SLAB_CHECKPOINTS[-1], strict=True)]


class SlabMeasurement(Contract):
    fixture: Literal["absorbing-slab-tau1-v1"] = SLAB_FIXTURE
    seed: Annotated[int, Field(ge=0, le=2**32 - 1, strict=True)]
    numpy_version: Annotated[str, Field(pattern=r"^[a-zA-Z0-9.+_-]{1,60}$")]
    checkpoints: Annotated[tuple[PhotonCounts, ...], Field(min_length=5, max_length=5)]
    sample_compute_ms: NonNegative

    @model_validator(mode="after")
    def check_counts(self):
        if tuple(point.samples for point in self.checkpoints) != SLAB_CHECKPOINTS:
            raise ValueError("The slab must use the declared sample checkpoints")
        previous_samples = previous_transmitted = 0
        for point in self.checkpoints:
            if (
                not 0
                <= point.transmitted - previous_transmitted
                <= point.samples - previous_samples
            ):
                raise ValueError("Invalid cumulative transmitted count")
            previous_samples, previous_transmitted = point.samples, point.transmitted
        return self

    @property
    def tolerance(self):
        return SLAB_VALIDATION_STANDARD_ERRORS * sqrt(
            SLAB_REFERENCE * (1 - SLAB_REFERENCE) / self.checkpoints[-1].samples
        )

    @property
    def passed(self):
        final = self.checkpoints[-1]
        return abs(final.transmitted / final.samples - SLAB_REFERENCE) <= self.tolerance


Similarity = Annotated[float, Field(ge=-1.00001, le=1.00001)]
SimilarityRow = Annotated[tuple[Similarity, ...], Field(min_length=2, max_length=32)]


class VectorMeasurement(Contract):
    hardware: Literal["Tesla T4", "NVIDIA T4"]
    computation_ms: NonNegative
    pipeline_ms: NonNegative
    similarities: Annotated[tuple[SimilarityRow, ...], Field(min_length=2, max_length=32)]


class Receipt(Contract):
    schema_version: Literal["1.0.0"] = "1.0.0"
    source: Literal["local-worker", "synthetic", "provider-pilot"]
    request_id: OpaqueId
    job_id: OpaqueId
    attempt_id: OpaqueId
    operation_index: Count
    workload: Workload
    decision: RoutingDecision | None = None
    shadow_decision: RoutingDecision | None = None
    embedding_shape: EmbeddingShape | None = None
    shadow_device_check_ms: NonNegative | None = None
    local_cuda_runtime_status: DeviceRuntimeStatus | None = None
    local_cuda_preflight_ms: NonNegative | None = None
    local_cuda_setup_ms: NonNegative | None = None
    local_cuda_embedding_ms: NonNegative | None = None
    target: Target | None = None
    assignment_id: OpaqueId | None = None
    device_refs: Annotated[tuple[OpaqueId, ...], Field(max_length=16)] = ()
    owned: bool = False
    allocation_unknown: bool = False
    allocation_requested_at: AwareDatetime | None = None
    queue: QueueEvidence | None = None
    queue_transitions: Annotated[tuple[QueueTransition, ...], Field(max_length=16)] = ()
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
    execution_started_at: AwareDatetime | None = None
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

    notebook_measurement: NotebookMeasurement | None = None
    tensor_measurement: TensorProbeMeasurement | None = None
    tensor_capacity_measurement: TensorCapacityMeasurement | None = None
    vector_measurement: VectorMeasurement | None = None
    embedding_measurement: EmbeddingProbeMeasurement | None = None
    slab_measurement: SlabMeasurement | None = None
    credit: CreditReservation | None = None
    colab_mcp_calls: Annotated[
        tuple[ColabMcpCall, ...], Field(max_length=COLAB_MCP_CALL_LIMIT)
    ] = ()
    colab_mcp_calls_omitted: Count = 0
    lease_primary_completed_at: AwareDatetime | None = None
    lease_decisions: Annotated[tuple[LeaseDecision, ...], Field(max_length=17)] = ()
    lease_tasks: Annotated[tuple[LeaseTask, ...], Field(max_length=16)] = ()

    @model_validator(mode="after")
    def check_invariants(self):
        if self.vector_measurement is not None and (
            self.source != "provider-pilot"
            or self.target is None
            or not self.owned
            or self.outcome != "completed"
            or self.workload.capability != "vector-similarity"
            or self.workload.input_sha256 is None
            or len(self.vector_measurement.similarities) != self.workload.size
            or any(len(row) != self.workload.size for row in self.vector_measurement.similarities)
        ):
            raise ValueError("Vector similarities require a matching completed GPU attempt")
        if self.slab_measurement is not None and (
            self.source != "local-worker"
            or self.target is None
            or self.target.external
            or self.target.device_kind != "cpu"
            or not self.owned
            or self.workload.visibility != "synthetic"
            or self.workload.capability != "monte-carlo"
            or self.workload.workload_class != SLAB_FIXTURE
            or self.workload.size != self.slab_measurement.checkpoints[-1].samples
            or (self.outcome == "completed") != self.slab_measurement.passed
            or self.outcome not in ("completed", "failed")
        ):
            raise ValueError("Slab results require a matching terminal local CPU study")
        if self.lease_primary_completed_at or self.lease_decisions or self.lease_tasks:
            primary = self.lease_primary_completed_at
            if (
                self.source != "synthetic"
                or not self.owned
                or self.execution_started_at is None
                or primary is None
                or primary < self.execution_started_at
                or (self.ended_at is not None and primary != self.ended_at)
            ):
                raise ValueError(
                    "Lease study entries require an owned synthetic assignment"
                )
            jobs = {self.job_id, *(task.job_id for task in self.lease_tasks)}
            attempts = {
                self.attempt_id,
                *(task.attempt_id for task in self.lease_tasks),
            }
            if len(jobs) != len(self.lease_tasks) + 1 or len(jobs) != len(attempts):
                raise ValueError("Repeated lease task identity")
            if any(
                task.started_at < primary
                or (
                    self.released_at is not None
                    and (task.ended_at or task.started_at) > self.released_at
                )
                or (self.state == "final" and task.ended_at is None)
                for task in self.lease_tasks
            ):
                raise ValueError("Task lies outside its lease")
            successors = [
                decision.successor_job_id
                for decision in self.lease_decisions
                if decision.mode == "batch"
            ]
            if successors != [task.job_id for task in self.lease_tasks]:
                raise ValueError("Batch decisions must match their task records")
        if self.colab_mcp_calls or self.colab_mcp_calls_omitted:
            selection = self.decision.selection if self.decision else None
            provider = self.target or (selection.target if selection else None)
            if (
                self.source != "provider-pilot"
                or not provider
                or provider.provider_id != "google-colab"
            ):
                raise ValueError("Colab MCP timings require a Colab pilot")
        if self.embedding_shape is not None and (
            self.source != "local-worker"
            or self.workload.capability != "embed"
            or len(self.embedding_shape.token_counts) != self.workload.size
        ):
            raise ValueError(
                "Embedding token profile must match a local embed workload"
            )
        if (
            self.local_cuda_setup_ms is not None
            or self.local_cuda_embedding_ms is not None
        ) and (
            self.source != "local-worker"
            or self.target is None
            or self.target.external
            or self.target.device_kind != "gpu"
        ):
            raise ValueError("CUDA worker timings require an assigned local GPU")
        stamps = [
            self.created_at,
            self.allocation_requested_at,
            self.assigned_at,
            self.execution_started_at,
            self.ended_at,
        ]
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
        if self.queue is not None and (
            self.allocation_requested_at is None
            or self.queue.request_ref is None
            or self.queue.entered_at is None
            or self.queue.entered_at < self.allocation_requested_at
        ):
            raise ValueError(
                "A managed queue record needs an allocation request and entry time"
            )
        if self.queue_transitions and self.queue is None:
            raise ValueError("Queue transitions need a managed queue record")
        if self.queue_transitions and (
            [item.observed_at for item in self.queue_transitions]
            != sorted(item.observed_at for item in self.queue_transitions)
            or self.queue_transitions[-1].state != self.queue.state
        ):
            raise ValueError(
                "Queue transitions must be ordered and match the last state"
            )
        if self.credit is not None:
            selection = self.decision.selection if self.decision else None
            if (
                self.source != "provider-pilot"
                or selection is None
                or (selection.target.provider_id, selection.target.plan_id)
                != ("modal", "starter")
                or selection.target.account_ref is None
            ):
                raise ValueError(
                    "Credit reservations require an exact Modal Starter account"
                )
            if self.credit.status == "covered" and (
                self.released_at is None or self.credit.confirmed_at < self.released_at
            ):
                raise ValueError("Billing evidence must cover the released attempt")
            if (
                self.credit.status == "not-submitted"
                and self.allocation_requested_at is not None
            ):
                raise ValueError("Only an unsent allocation can cancel a reservation")
        measurement_count = sum(
            row is not None
            for row in (
                self.notebook_measurement,
                self.tensor_measurement,
                self.tensor_capacity_measurement,
                self.vector_measurement,
                self.embedding_measurement,
            )
        )
        if self.notebook_measurement is not None and self.source != "provider-pilot":
            raise ValueError("Notebook measurement requires a provider pilot receipt")
        if measurement_count > 1:
            raise ValueError("A provider pilot can record only one fixture measurement")
        if (
            self.source == "provider-pilot"
            and self.outcome == "completed"
            and not measurement_count
        ):
            raise ValueError("A successful provider pilot requires its measurement")
        if self.notebook_measurement is not None and (
            self.target is None
            or (self.target.provider_id, self.target.plan_id)
            != (
                ("modal", "starter")
                if self.notebook_measurement.confirmation_source == "modal-sandbox"
                else ("google-colab", "free")
            )
            or self.target.resource_id != "nvidia-t4"
            or not self.owned
            or self.outcome != "completed"
            or self.active_device_seconds is not None
            or (self.release_status == "confirmed")
            != (self.notebook_measurement.observed_assignment_to_release_ms is not None)
        ):
            raise ValueError(
                "The measurement requires a completed T4 pilot with consistent provider and release evidence"
            )
        if self.tensor_measurement is not None:
            target = self.target
            local = (
                target
                and self.source == "local-worker"
                and not target.external
                and target.device_kind in ("cpu", "gpu")
            )
            colab = (
                target
                and self.source == "provider-pilot"
                and (
                    target.provider_id,
                    target.plan_id,
                    target.resource_id,
                    target.device_kind,
                )
                in (
                    ("google-colab", "free", "tpu-v5e-1", "tpu"),
                    ("google-colab", "free", "nvidia-t4", "gpu"),
                )
            )
            if (
                not (local or colab)
                or not self.owned
                or self.outcome != "completed"
                or self.active_device_seconds is not None
                or self.workload.visibility != "synthetic"
                or self.workload.capability != "matrix-multiply"
            ):
                raise ValueError(
                    "Tensor measurement requires a completed synthetic matrix run on a qualified target"
                )
        if self.tensor_capacity_measurement is not None and (
            self.source != "provider-pilot"
            or self.target is None
            or (
                self.target.provider_id,
                self.target.plan_id,
                self.target.resource_id,
                self.target.device_kind,
            )
            not in (
                ("modal", "starter", "nvidia-t4", "gpu"),
                ("google-colab", "free", "nvidia-t4", "gpu"),
            )
            or self.workload.capability != "matrix-multiply"
            or self.workload.visibility != "synthetic"
            or self.workload.size != self.tensor_capacity_measurement.batch
            or not self.owned
            or self.outcome != "completed"
            or self.active_device_seconds is not None
        ):
            raise ValueError("Capacity measurement requires an owned synthetic T4 pilot")
        if self.embedding_measurement is not None and (
            self.source != "provider-pilot"
            or self.target is None
            or (
                self.target.provider_id,
                self.target.plan_id,
                self.target.resource_id,
                self.target.device_kind,
            )
            != ("google-colab", "free", "nvidia-t4", "gpu")
            or self.workload.capability != "embed"
            or self.workload.visibility != "synthetic"
            or self.workload.size != len(self.embedding_measurement.token_counts)
            or not self.owned
            or self.outcome != "completed"
            or self.active_device_seconds is not None
        ):
            raise ValueError(
                "Embedding measurement requires a completed synthetic Colab T4 pilot"
            )
        return self
