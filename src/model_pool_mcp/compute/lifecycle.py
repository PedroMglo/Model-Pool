"""Ephemeral lifecycle study. This module has no provider transport or CLI entry point."""

from asyncio import CancelledError
from contextlib import contextmanager
import fcntl
import os
from sqlite3 import Error as SQLiteError
from datetime import timedelta
from time import monotonic, sleep
from typing import Literal, Protocol
from uuid import uuid4

from pydantic import model_validator

from .contracts import (
    Contract,
    OpaqueId,
    QueueEvidence,
    QueueTransition,
    Target,
    utcnow,
)
from .ledger import Attempt, LOG


class Refused(Exception):
    """The simulated provider refused the allocation before an assignment."""


class Lease(Contract):
    attempt_id: OpaqueId
    assignment_id: OpaqueId
    target: Target
    device_refs: tuple[OpaqueId, ...] = ()
    created_for_attempt: bool


class Ticket(Contract):
    attempt_id: OpaqueId
    request_ref: OpaqueId
    target: Target
    created_for_attempt: bool


class QueueStatus(Contract):
    request_ref: OpaqueId
    state: Literal["queued", "cancel_requested", "cancelled", "refused", "allocated"]
    lease: Lease | None = None
    no_runtime_confirmed: bool = False

    @model_validator(mode="after")
    def check_confirmation(self):
        if (self.state == "allocated") != (self.lease is not None):
            raise ValueError("An allocated queue status needs the exact lease")
        if self.no_runtime_confirmed and self.state not in ("cancelled", "refused"):
            raise ValueError("No-runtime proof requires a terminal unassigned request")
        return self


class Simulator(Protocol):
    def allocate(self, target, attempt_id, deadline) -> Lease | Ticket: ...
    def poll_pending(self, ticket, deadline) -> QueueStatus: ...
    def cancel_pending(self, ticket, deadline) -> QueueStatus: ...
    def execute(self, lease, workload, deadline): ...
    def release(self, lease, deadline) -> None: ...
    def released(self, lease, deadline) -> bool: ...


@contextmanager
def external_slot(ledger):
    ledger.directory.mkdir(mode=0o700, exist_ok=True)
    ledger._check_storage()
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


class DurableAttempt(Attempt):
    def update(self, *, recovery=None, guard=None, previous=None, **changes):
        self.receipt = self.receipt.model_copy(
            update={"sequence": self.receipt.sequence + 1, **changes}
        )
        if not self.ledger.save(
            self.receipt,
            recovery=recovery,
            guard=guard,
            previous=previous,
        ):
            raise RuntimeError("External attempt receipt was superseded")


def _verify_owned(obj, target, attempt_id):
    if (
        not obj.created_for_attempt
        or obj.attempt_id != attempt_id
        or obj.target != target
    ):
        raise ValueError("Ownership could not be established")
    return obj


def _check_status(status, ticket):
    if status.request_ref != ticket.request_ref:
        raise ValueError("Queue status belongs to a different request")
    if status.lease is not None:
        _verify_owned(status.lease, ticket.target, ticket.attempt_id)
    return status


def _queue(attempt, state, *, ticket=None, timeout=None, started=None):
    observed = attempt.stamp()
    if ticket is not None:
        record = QueueEvidence(
            state=state,
            request_ref=ticket.request_ref,
            entered_at=observed,
            deadline_at=observed + timedelta(seconds=max(0, timeout)),
            wait_elapsed_seconds=0,
            max_wait_seconds=max(1, int(timeout)),
        )
    else:
        current = attempt.receipt.queue
        elapsed = current.wait_elapsed_seconds
        if started is not None:
            elapsed = max(elapsed or 0, monotonic() - started)
        record = current.model_copy(
            update={"state": state, "wait_elapsed_seconds": elapsed}
        )
    events = attempt.receipt.queue_transitions
    if not events or events[-1].state != state:
        events = (*events, QueueTransition(state=state, observed_at=observed))
    attempt.update(queue=record, queue_transitions=events)


def _await_assignment(backend, ticket, deadline):
    while monotonic() < deadline:
        status = _check_status(backend.poll_pending(ticket, deadline), ticket)
        if status.state != "queued":
            return status
        remaining = deadline - monotonic()
        if remaining > 0:
            sleep(min(10, remaining))
    raise TimeoutError


def _cancel_pending(backend, ticket):
    deadline = monotonic() + 2
    try:
        # A late assignment is possible even before the cancel request.
        status = _check_status(backend.poll_pending(ticket, deadline), ticket)
        if status.lease is not None or status.no_runtime_confirmed:
            return status
        if status.state == "queued" and monotonic() < deadline:
            status = _check_status(backend.cancel_pending(ticket, deadline), ticket)
            if status.lease is not None or status.no_runtime_confirmed:
                return status
        if monotonic() < deadline:
            return _check_status(backend.poll_pending(ticket, deadline), ticket)
    except Exception:
        pass
    return None


def _save_assignment(attempt, lease):
    attempt.update(
        state="assigned",
        target=lease.target,
        assignment_id=lease.assignment_id,
        device_refs=lease.device_refs,
        owned=True,
        assigned_at=attempt.stamp(),
        release_status="pending",
        allocation_unknown=False,
    )


def exercise(
    ledger,
    decision,
    workload,
    backend: Simulator,
    persist_result,
    *,
    timeout=10,
    queue_timeout=120,
    overall_timeout=None,
):
    """Exercise an admitted fixture in one remote slot, outside the local worker lock."""
    option = decision.selection
    if overall_timeout is None:
        overall_timeout = timeout
    if (
        option is None
        or decision.rationale != "synthetic-external-placement"
        or not option.target.external
        or workload.visibility != "synthetic"
        or option.estimate is None
        or option.estimate.source != "synthetic"
        or option.implementation.capability != workload.capability
        or not 0 < timeout <= 1800
        or not 0 < overall_timeout <= 1800
        or type(queue_timeout) is not int
        or not 1 <= queue_timeout <= 1800
    ):
        raise ValueError(
            "An admitted synthetic external workload and bounded timeouts are required"
        )

    with external_slot(ledger):
        if ledger.pending_synthetic(option.target):
            raise RuntimeError("Outstanding release requires reconciliation")
        attempt = DurableAttempt(ledger, uuid4().hex, 0, workload, source="synthetic")
        start = monotonic()
        deadline = start + overall_timeout
        queue_deadline = min(deadline, start + queue_timeout)
        lease, ticket, outcome = None, None, "failed"
        unknown_assignment = True
        wait_started = None
        attempt.update(
            decision=decision,
            state="allocating",
            allocation_requested_at=attempt.stamp(),
        )
        try:
            candidate = backend.allocate(
                option.target, attempt.receipt.attempt_id, queue_deadline
            )
            if (
                candidate.attempt_id == attempt.receipt.attempt_id
                and candidate.target == option.target
                and not candidate.created_for_attempt
            ):
                unknown_assignment = False
            candidate = _verify_owned(
                candidate, option.target, attempt.receipt.attempt_id
            )
            if isinstance(candidate, Ticket):
                ticket = candidate
                wait_started = monotonic()
                _queue(
                    attempt,
                    "queued",
                    ticket=ticket,
                    timeout=queue_deadline - wait_started,
                )
                status = _await_assignment(backend, ticket, queue_deadline)
                if status.lease is not None:
                    lease = status.lease
                    _queue(attempt, "allocated", started=wait_started)
                    ticket = None
                elif status.no_runtime_confirmed:
                    _queue(attempt, status.state, started=wait_started)
                    ticket = None
                    unknown_assignment = False
                    if status.state == "refused":
                        raise Refused
                    raise CancelledError
                else:
                    raise TimeoutError
            else:
                lease = candidate
            unknown_assignment = False
            _save_assignment(attempt, lease)
            if monotonic() >= queue_deadline:
                raise TimeoutError
            execution_deadline = min(deadline, monotonic() + timeout)
            attempt.update(state="running", execution_started_at=attempt.stamp())
            result = backend.execute(lease, workload, execution_deadline)
            if monotonic() >= execution_deadline:
                raise TimeoutError
            persist_result(result)
            if monotonic() >= deadline:
                raise TimeoutError
            outcome = "completed"
        except Refused:
            if ticket is None and lease is None:
                unknown_assignment, outcome = False, "refused"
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
            if ticket is not None and lease is None:
                try:
                    _queue(attempt, "cancel_requested", started=wait_started)
                except (OSError, SQLiteError, ValueError, RuntimeError) as exc:
                    LOG.warning(
                        "Synthetic queue marker unavailable (%s)", type(exc).__name__
                    )
                status = _cancel_pending(backend, ticket)
                if status and status.lease is not None:
                    lease = status.lease
                    try:
                        _save_assignment(attempt, lease)
                        _queue(attempt, "allocated")
                    except (OSError, SQLiteError, ValueError, RuntimeError) as exc:
                        LOG.warning(
                            "Synthetic late assignment marker unavailable (%s)",
                            type(exc).__name__,
                        )
                    unknown_assignment = False
                elif status and status.no_runtime_confirmed:
                    unknown_assignment = False
                    _queue(attempt, status.state)
            if lease is not None:
                teardown = monotonic()
                requested = attempt.stamp()
                try:
                    attempt.update(state="releasing", release_requested_at=requested)
                except (OSError, SQLiteError, ValueError, RuntimeError) as exc:
                    LOG.warning(
                        "Synthetic release marker unavailable (%s)", type(exc).__name__
                    )
                status = _release(backend, lease)
                updates = {
                    "release_status": status,
                    "release_requested_at": requested,
                    "released_at": attempt.stamp() if status == "confirmed" else None,
                    "teardown_ms": (monotonic() - teardown) * 1000,
                }
            attempt.update(
                state="final",
                outcome=outcome,
                ended_at=max(ended, attempt.receipt.assigned_at or ended),
                elapsed_ms=elapsed,
                allocation_unknown=unknown_assignment,
                **updates,
            )
        return attempt.receipt


def reconcile(ledger, target, backend: Simulator):
    """Retry cleanup from stored synthetic ownership. Never enumerate provider sessions."""
    with external_slot(ledger):
        resolved = []
        for receipt in ledger.pending_synthetic(target):
            if not receipt.owned:
                # A recorded ticket provides the exact owned request. A bare
                # attempt ID does not authorize cancellation or release.
                if (
                    receipt.queue is None
                    or receipt.decision is None
                    or receipt.decision.selection is None
                ):
                    continue
                ticket = Ticket(
                    attempt_id=receipt.attempt_id,
                    request_ref=receipt.queue.request_ref,
                    target=receipt.decision.selection.target,
                    created_for_attempt=True,
                )
                status = _cancel_pending(backend, ticket)
                if status is None or (
                    status.lease is None and not status.no_runtime_confirmed
                ):
                    continue
                receipt = ledger.reconcile_queue(
                    receipt, status=status, observed=utcnow()
                )
                if receipt is None:
                    continue
                if not receipt.owned:
                    resolved.append(receipt)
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
