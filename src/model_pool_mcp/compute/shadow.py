"""Opt-in local-only projection of independent routing evidence."""

import os
import sqlite3
import stat
from datetime import timedelta
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field

from .contracts import Contract, Implementation, Slug, Target, utcnow
from .ledger import LOG
from .provider_profiles import profiles
from .routing import Candidate, PlacementPolicy, Workload, decide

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


class ShadowEntry(Contract):
    candidate: Candidate
    parity: ParityEvidence | None = None


class ShadowSnapshot(Contract):
    schema_version: Literal["1.0.0"] = "1.0.0"
    workload: Workload
    language: Literal["pt", "en", "multilingual"]
    local_candidate: Candidate
    alternatives: Annotated[tuple[ShadowEntry, ...], Field(max_length=8)]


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


def project(trace, language):
    if os.getenv("MODEL_POOL_SHADOW_ROUTING") != "1":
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
        if selected:
            workload = workload.model_copy(
                update={
                    name: getattr(selected, name)
                    for name in ("semantics", "precision", "representation")
                }
            )
        now = utcnow()
        snapshot = next(
            (
                entry
                for entry in _snapshots(trace.ledger)
                if selected is not None
                and entry.workload == workload
                and entry.language == language
                and entry.local_candidate.implementation == selected
                and entry.local_candidate.target == actual.selection.target
            ),
            None,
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
        represented = {
            (entry.target.provider_id, entry.target.resource_id) for entry in external
        }
        for target in _declared_targets():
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
                as_of=now,
                experimental_account=os.getenv("MODEL_POOL_SHADOW_ACCOUNT") or None,
            ),
        )
        trace.update(persist=False, shadow_decision=decision)
    except (OSError, sqlite3.Error, ValueError) as error:
        LOG.warning("Shadow evidence unavailable (%s)", type(error).__name__)
