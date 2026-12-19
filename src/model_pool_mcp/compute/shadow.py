"""Opt-in local-only projection of independent routing evidence."""

import os
import sqlite3
import stat
from datetime import timedelta
from importlib.metadata import version
from pathlib import Path
from subprocess import SubprocessError
from time import monotonic
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from .contracts import Contract, EmbeddingShape, Implementation, Slug, Target, utcnow
from .ledger import LOG
from .local_cuda import UNQUALIFIED_RUNTIME_STATES, cuda_runtime_status, probe_cuda
from .provider_profiles import profiles
from .routing import (
    Candidate,
    Observation,
    PlacementPolicy,
    Workload,
    decide,
    has_comparable_measurements,
)

CAPABILITIES = ("embed", "classify", "solve_linear")


class ParityEvidence(Contract):
    fixture: Slug
    observed_at: AwareDatetime
    local_implementation: Implementation
    embedding_dimension: Literal[384] | None = None
    masked_mean_l2_verified: bool = False
    matching_vectors: bool = False
    matching_languages: frozenset[Literal["pt", "en"]] = frozenset()
    exact_cases: frozenset[
        Literal["unique", "inconsistent", "underdetermined", "fractional"]
    ] = frozenset()

    def matches(self, local, alternate, now):
        if (
            local != self.local_implementation
            or not now - timedelta(days=30) <= self.observed_at <= now
        ):
            return False
        if local.capability == "embed":
            return (
                local.revision is not None
                and local.revision == alternate.revision
                and self.embedding_dimension == 384
                and self.masked_mean_l2_verified
                and self.matching_vectors
            )
        if local.capability == "classify":
            return self.matching_languages == {"pt", "en"}
        return self.exact_cases == {
            "unique",
            "inconsistent",
            "underdetermined",
            "fractional",
        }


class CudaQualification(Contract):
    driver_version: Slug
    observed_free_mib: Annotated[int, Field(gt=0)]


class ShadowEntry(Contract):
    candidate: Candidate
    parity: ParityEvidence | None = None
    cuda: CudaQualification | None = None


class ShadowSnapshot(Contract):
    schema_version: Literal["1.0.0"] = "1.0.0"
    workload: Workload
    language: Literal["pt", "en", "multilingual"]
    local_candidate: Candidate
    alternatives: Annotated[tuple[ShadowEntry, ...], Field(max_length=8)]
    embedding_shape: EmbeddingShape | None = None

    @model_validator(mode="after")
    def check_cuda_scope(self):
        cuda = [entry for entry in self.alternatives if entry.cuda is not None]
        if cuda and (
            len(cuda) != 1
            or self.embedding_shape is None
            or self.workload.capability != "embed"
            or len(self.embedding_shape.token_counts) != self.workload.size
            or cuda[0].candidate.target.external
            or cuda[0].candidate.target.device_kind != "gpu"
        ):
            raise ValueError(
                "CUDA shadow evidence requires one local GPU and its measured embedding shape"
            )
        return self


def _snapshots(ledger):
    # Read a local evidence snapshot even while offline. Reject symlinks, oversized
    # files and non-regular files (including FIFOs) before reading.
    path = ledger.directory / "shadow-v1.json"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return ()
    with os.fdopen(fd, "rb") as stream:
        props = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(props.st_mode)
            or props.st_uid != os.getuid()
            or props.st_mode & 0o077
            or props.st_size > 128 * 1024
        ):
            raise ValueError("Unsafe routing snapshot")
        import json

        rows = json.loads(stream.read(128 * 1024 + 1))
        if not isinstance(rows, list) or len(rows) > 24:
            raise ValueError("Invalid routing snapshot size")
        return tuple(ShadowSnapshot.model_validate(row) for row in rows)


def _declared_targets():
    for profile in profiles():
        for resource in profile["resources"]:
            if resource["kind"] == "gpu":
                yield Target(
                    provider_id=profile["provider_id"],
                    plan_id=profile["plan_id"],
                    resource_id=resource["resource_id"],
                    device_kind="gpu",
                )
    yield Target(
        provider_id="modal",
        plan_id="starter",
        resource_id="nvidia-t4",
        device_kind="gpu",
    )


def _local_contract(implementation):
    fields = {
        "embed": {
            "semantics": "e5-masked-mean-l2-v1",
            "precision": "fp32",
            "representation": "onnx-fp32-e5-mean-l2-v1",
        },
        "classify": {"semantics": "zero-shot-nli-ranked-labels", "precision": "fp32"},
        "solve_linear": {"semantics": "exact-rational-linear", "precision": "exact"},
    }[implementation.capability]
    return implementation.model_copy(update=fields)


def _cuda_candidate(trace, entry, snapshot, workload, selected, now, *, local_only):
    candidate = entry.candidate
    parity_ok = entry.parity and entry.parity.matches(
        selected, candidate.implementation, now
    )
    if not parity_ok or not candidate.qualified:
        return candidate.model_copy(
            update={
                "local_admission": (*candidate.local_admission, "parity-unverified")
            }
        )
    baseline = snapshot.local_candidate
    if (
        baseline.estimate_workload != workload
        or candidate.estimate_workload != workload
        or not has_comparable_measurements(baseline.estimate, now)
        or not has_comparable_measurements(candidate.estimate, now)
        or (
            candidate.estimate.samples,
            candidate.estimate.observed_from,
            candidate.estimate.observed_until,
        )
        != (
            baseline.estimate.samples,
            baseline.estimate.observed_from,
            baseline.estimate.observed_until,
        )
    ):
        return candidate.model_copy(
            update={
                "local_admission": (
                    *candidate.local_admission,
                    "comparable-timing-missing",
                )
            }
        )
    started = monotonic()
    observation = None
    try:
        runtime_status = cuda_runtime_status()
        if local_only:
            trace.update(persist=False, local_cuda_runtime_status=runtime_status)
        if runtime_status in UNQUALIFIED_RUNTIME_STATES:
            return candidate.model_copy(
                update={
                    "local_admission": (
                        *candidate.local_admission,
                        f"device-runtime-{runtime_status}",
                    ),
                    "observation": None,
                }
            )
        device = probe_cuda()
        if (
            device.target != candidate.target
            or device.driver_version != entry.cuda.driver_version
        ):
            reason = "device-identity-changed"
        elif device.busy:
            reason = "device-in-use"
        elif device.free_mib < entry.cuda.observed_free_mib:
            reason = "device-headroom-below-qualification"
        else:
            reason = None
        if device.target == candidate.target:
            observation = Observation(
                target=device.target,
                source="local-device-probe",
                observed_at=utcnow(),
                eligibility="eligible" if reason is None else "unknown",
                availability="available" if reason is None else "unknown",
                device_memory_free_bytes=device.free_mib * 1024**2,
            )
    except (OSError, SubprocessError, ValueError):
        reason = "device-observation-unavailable"
    finally:
        if not local_only:
            trace.update(
                persist=False, shadow_device_check_ms=(monotonic() - started) * 1000
            )
    return candidate.model_copy(
        update={
            "local_admission": (*candidate.local_admission, reason)
            if reason
            else candidate.local_admission,
            "observation": observation,
        }
    )


def admit_local_cuda(trace, job):
    """Apply the same measured routing policy before a worker can open CUDA."""
    if (
        trace.ledger is None
        or os.getenv("MODEL_POOL_LOCAL_CUDA") != "1"
        or os.getenv("CUDA_VISIBLE_DEVICES") not in (None, "0")
    ):
        return None
    started = monotonic()
    try:
        snapshots = tuple(
            item
            for item in _snapshots(trace.ledger)
            if item.embedding_shape is not None
            and item.language == job["language"]
            and item.workload.size == trace.receipt.workload.size
            and any(entry.cuda for entry in item.alternatives)
        )
        if not snapshots:
            return None
        runtime_version = version("onnxruntime-gpu")
        role = job["inputs"]["embedding_role"]
        if not any(
            (
                item.embedding_shape.role,
                item.embedding_shape.runtime_version,
                item.embedding_shape.threads,
            )
            == (role, runtime_version, job["threads"])
            for item in snapshots
        ):
            return None
        runtime_status = cuda_runtime_status()
        trace.update(persist=False, local_cuda_runtime_status=runtime_status)
        if runtime_status in UNQUALIFIED_RUNTIME_STATES:
            return None
        from ..onnx_adapter import load_tokenizer
        from ..onnx_cuda import encode_passages

        try:
            tokenizer = load_tokenizer(
                Path(job["directory"]) / job["artifacts"]["tokenizer.json"]
            )
            tokens = encode_passages(tokenizer, job["inputs"]["texts"], role)
        except Exception as error:  # noqa: BLE001 - tokenizers can raise a generic Exception
            LOG.info("Local CUDA token profile unavailable (%s)", type(error).__name__)
            return None
        shape = EmbeddingShape(
            role=role,
            token_counts=tuple(sorted(len(row) for row in tokens["input_ids"])),
            runtime_version=runtime_version,
            threads=job["threads"],
        )
        selection = project(
            trace,
            job["language"],
            embedding_shape=shape,
            local_only=True,
            snapshots=snapshots,
        )
        if (
            selection
            and not selection.target.external
            and selection.target.device_kind == "gpu"
        ):
            return shape, tokens
    except (OSError, sqlite3.Error, ValueError, ImportError) as error:
        LOG.info("Local CUDA evidence unavailable (%s)", type(error).__name__)
    finally:
        trace.update(
            persist=False, local_cuda_preflight_ms=(monotonic() - started) * 1000
        )
    return None


def project(trace, language, *, embedding_shape=None, local_only=False, snapshots=None):
    if not local_only and os.getenv("MODEL_POOL_SHADOW_ROUTING") != "1":
        return
    receipt = trace.receipt
    actual = receipt.decision
    if (
        receipt.workload.capability not in CAPABILITIES
        or trace.ledger is None
        or actual is None
    ):
        return
    try:
        selected = (
            _local_contract(actual.selection.implementation)
            if actual.selection
            else None
        )
        workload = receipt.workload
        shape = None
        if selected and selected.capability == "embed" and embedding_shape is not None:
            shape = EmbeddingShape.model_validate(embedding_shape)
            if len(shape.token_counts) != workload.size:
                raise ValueError("Worker token counts do not match request size")
            trace.update(persist=False, embedding_shape=shape)
        if selected:
            workload = workload.model_copy(
                update={
                    name: getattr(selected, name)
                    for name in ("semantics", "precision", "representation")
                }
            )
        now = utcnow()
        matches = (
            entry
            for entry in (_snapshots(trace.ledger) if snapshots is None else snapshots)
            if selected is not None
            and entry.workload == workload
            and entry.language == language
            and entry.local_candidate.implementation == selected
            and entry.local_candidate.target == actual.selection.target
            and entry.embedding_shape in (None, shape)
        )
        snapshot = max(
            matches, key=lambda entry: entry.embedding_shape is not None, default=None
        )
        candidates = []
        for option in actual.alternatives:
            impl = _local_contract(option.implementation)
            timing = snapshot.local_candidate if impl == selected and snapshot else None
            candidates.append(
                Candidate(
                    implementation=impl,
                    target=option.target,
                    qualified=True,
                    local_admission=option.reasons,
                    estimate=timing.estimate if timing else None,
                    estimate_workload=timing.estimate_workload if timing else None,
                )
            )
        external = []
        for entry in snapshot.alternatives if snapshot else ():
            candidate = entry.candidate
            if candidate.target.external:
                if local_only:
                    continue
                parity_ok = (
                    selected
                    and entry.parity
                    and entry.parity.matches(selected, candidate.implementation, now)
                )
                external.append(
                    candidate.model_copy(
                        update={
                            "qualified": candidate.qualified and bool(parity_ok),
                            "unresolved_release": candidate.unresolved_release
                            or trace.ledger.has_unresolved_provider_pilot(
                                candidate.target
                            ),
                            "local_admission": (
                                *candidate.local_admission,
                                "parity-unverified",
                            )
                            if not parity_ok
                            else candidate.local_admission,
                        }
                    )
                )
            elif entry.cuda:
                candidates.append(
                    _cuda_candidate(
                        trace,
                        entry,
                        snapshot,
                        workload,
                        selected,
                        now,
                        local_only=local_only,
                    )
                )
        represented = {
            (entry.target.provider_id, entry.target.resource_id) for entry in external
        }
        for target in () if local_only else _declared_targets():
            if (target.provider_id, target.resource_id) in represented:
                continue
            external.append(
                Candidate(
                    implementation=Implementation(
                        implementation_id=receipt.workload.capability + ".unverified",
                        capability=receipt.workload.capability,
                        engine="unverified",
                        device_kind=target.device_kind,
                    ),
                    target=target,
                    local_admission=("parity-unverified",),
                )
            )
        candidates.extend(external)
        decision = decide(
            workload,
            tuple(candidates),
            PlacementPolicy(
                as_of=utcnow(),
                experimental_account=None
                if local_only
                else os.getenv("MODEL_POOL_SHADOW_ACCOUNT") or None,
                compare_local_accelerators=True,
            ),
        )
        if not local_only:
            trace.update(persist=False, shadow_decision=decision)
        elif (
            decision.selection
            and not decision.selection.target.external
            and decision.selection.target.device_kind == "gpu"
        ):
            trace.update(persist=False, decision=decision)
        return decision.selection
    except (OSError, sqlite3.Error, ValueError) as error:
        LOG.warning("Shadow evidence unavailable (%s)", type(error).__name__)
