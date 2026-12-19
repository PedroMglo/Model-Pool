"""Ephemeral lifecycle study. This module has no provider transport or CLI entry point."""

from asyncio import CancelledError
from contextlib import contextmanager
import fcntl
import os
from sqlite3 import Error as SQLiteError
from time import monotonic
from typing import Protocol
from uuid import uuid4

from .contracts import Contract, OpaqueId, Target, utcnow
from .ledger import Attempt, LOG


class Refused(Exception):
    """The simulated provider refused the allocation before an assignment."""


class Lease(Contract):
    attempt_id: OpaqueId
    assignment_id: OpaqueId
    target: Target
    device_refs: tuple[OpaqueId, ...] = ()
    created_for_attempt: bool


class Simulator(Protocol):
    def allocate(self, target, attempt_id, deadline) -> Lease: ...
    def execute(self, lease, workload, deadline): ...
    def release(self, lease, deadline) -> None: ...
    def released(self, lease, deadline) -> bool: ...


@contextmanager
def _simulation_slot(ledger):
    ledger.directory.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(
        ledger.directory / "simulation.lock",
        os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,
        0o600,
    )
    with os.fdopen(fd, "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _release(backend, lease):
    deadline = monotonic() + 2
    for _ in range(2):
        try:
            # A prior release might have succeeded despite a lost acknowledgement.
            if backend.released(lease, deadline):
                return "confirmed"
            backend.release(lease, deadline)
            if backend.released(lease, deadline):
                return "confirmed"
        except Exception:
            pass
        if monotonic() >= deadline:
            break
    return "unknown"


class _DurableAttempt(Attempt):
    def update(self, **changes):
        self.receipt = self.receipt.model_copy(
            update={"sequence": self.receipt.sequence + 1, **changes}
        )
        if not self.ledger.save(self.receipt):
            raise RuntimeError("Simulated attempt receipt was superseded")


def exercise(
    ledger, decision, workload, backend: Simulator, persist_result, *, timeout=10
):
    """Exercise an approved synthetic decision and require durable ownership before processing."""
    option = decision.selection
    if (
        option is None
        or decision.rationale != "synthetic-external-placement"
        or not option.target.external
        or workload.visibility != "synthetic"
        or option.estimate is None
        or option.estimate.source != "synthetic"
        or option.implementation.capability != workload.capability
        or not 0 < timeout <= 1800
    ):
        raise ValueError("An admitted synthetic external workload is required")

    with _simulation_slot(ledger):
        if ledger.pending_synthetic(option.target):
            raise RuntimeError("Outstanding release requires reconciliation")
        attempt = _DurableAttempt(ledger, uuid4().hex, 0, workload, source="synthetic")
        start = monotonic()
        deadline = start + timeout
        lease, outcome = None, "failed"
        unknown_assignment = True
        attempt.update(decision=decision, state="allocating")
        try:
            candidate = backend.allocate(
                option.target, attempt.receipt.attempt_id, deadline
            )
            unknown_assignment = False
            if (
                not candidate.created_for_attempt
                or candidate.attempt_id != attempt.receipt.attempt_id
                or candidate.target != option.target
            ):
                raise ValueError("Allocation ownership could not be established")
            lease = candidate
            attempt.update(
                state="assigned",
                target=lease.target,
                assignment_id=lease.assignment_id,
                device_refs=lease.device_refs,
                owned=True,
                assigned_at=attempt.stamp(),
                release_status="pending",
            )
            if monotonic() >= deadline:
                raise TimeoutError
            attempt.update(state="running")
            result = backend.execute(lease, workload, deadline)
            if monotonic() >= deadline:
                raise TimeoutError
            persist_result(result)
            if monotonic() >= deadline:
                raise TimeoutError
            outcome = "completed"
        except Refused:
            unknown_assignment = False
            outcome = "refused" if lease is None else "failed"
        except TimeoutError:
            outcome = "timeout"
        except (KeyboardInterrupt, CancelledError):
            outcome = "cancelled"
        except Exception:
            outcome = "failed"
        except BaseException:
            outcome = "interrupted"
            raise
        finally:
            ended = attempt.stamp()
            elapsed = (monotonic() - start) * 1000
            updates = {}
            if lease is not None:
                teardown = monotonic()
                try:
                    attempt.update(state="releasing", release_requested_at=ended)
                except (OSError, SQLiteError, ValueError, RuntimeError) as exc:
                    LOG.warning(
                        "Synthetic release marker unavailable (%s)", type(exc).__name__
                    )
                status = _release(backend, lease)
                updates = {
                    "release_status": status,
                    "release_requested_at": ended,
                    "released_at": attempt.stamp() if status == "confirmed" else None,
                    "teardown_ms": (monotonic() - teardown) * 1000,
                }
            attempt.update(
                state="final",
                outcome=outcome,
                ended_at=ended,
                elapsed_ms=elapsed,
                allocation_unknown=unknown_assignment,
                **updates,
            )
        return attempt.receipt


def reconcile(ledger, target, backend: Simulator):
    """Retry cleanup from stored synthetic ownership. Never enumerate provider sessions."""
    with _simulation_slot(ledger):
        resolved = []
        for receipt in ledger.pending_synthetic(target):
            if not receipt.owned:
                # The transport must prove ownership first. A request ID alone is insufficient.
                continue
            lease = Lease(
                attempt_id=receipt.attempt_id,
                assignment_id=receipt.assignment_id,
                target=receipt.target,
                device_refs=receipt.device_refs,
                created_for_attempt=True,
            )
            now = max(
                utcnow(),
                receipt.assigned_at,
                receipt.release_requested_at or receipt.assigned_at,
            )
            status = _release(backend, lease)
            updated = ledger.reconcile_release(
                receipt,
                status=status,
                requested=now,
                released=max(now, utcnow()) if status == "confirmed" else None,
            )
            if updated is not None:
                resolved.append(updated)
        return resolved
