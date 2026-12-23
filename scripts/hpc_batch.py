"""Persistent batch inputs and execution history for restartable GPU work."""

import fcntl
import json
import os
from contextlib import contextmanager
from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field, UUID4, model_validator

from model_pool_mcp.compute.contracts import Contract, OpaqueId, utcnow
from model_pool_mcp.compute.recovery import scope, unresolved
from scripts.t4_vector_workload import VectorBatch

Provider = Literal["google-colab", "modal"]
Chunks = Annotated[tuple[VectorBatch, ...], Field(min_length=1, max_length=16)]
Providers = Annotated[tuple[Provider, ...], Field(min_length=1, max_length=2)]
PageLimit = Annotated[int, Field(ge=1, le=50)]
PageOffset = Annotated[int, Field(ge=0)]
MAX_ATTEMPTS = 4
DISPATCH_TIMEOUT_SECONDS = 300
CAPACITY_REFUSALS = frozenset(
    (
        "resource-exhausted",
        "failed-precondition",
        "credits-exhausted",
        "local-hours-budget-exhausted",
    )
)
PartState = Literal[
    "queued",
    "running",
    "overdue",
    "completed",
    "retryable",
    "reconciliation-required",
    "exhausted",
]


class Plan(Contract):
    chunks: Chunks
    providers: Providers
    accounts: dict[Provider, OpaqueId] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_provider_scope(self):
        if not self.accounts.keys() <= set(self.providers):
            raise ValueError("Batch accounts must belong to authorized providers")
        return self


class Dispatch(Contract):
    job_id: UUID4
    part: int
    provider: Provider
    started_at: AwareDatetime
    error_code: str | None = None
    account: OpaqueId | None = None


class AttemptStatus(Contract):
    job_id: UUID4
    provider: Provider
    started_at: AwareDatetime
    deadline_at: AwareDatetime
    state: PartState
    reason: str | None = None
    release_status: str | None = None
    account: OpaqueId | None = None


class Part(Contract):
    index: int
    state: PartState
    attempts: tuple[AttemptStatus, ...] = ()


class BatchStatus(Contract):
    schema_version: Literal["1.0.0"] = "1.0.0"
    batch_id: UUID4
    state: PartState | Literal["completed-with-recovery-pending"]
    parts: tuple[Part, ...]
    completed_parts: int
    reconciliation_jobs: tuple[UUID4, ...]


class BatchPage(Contract):
    batch_ids: tuple[UUID4, ...]
    next_offset: int | None = None


def batches(ledger, limit, offset):
    if ledger.path.exists():
        with ledger._open() as db:
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='hpc_batch'"
            ).fetchone():
                rows = db.execute(
                    "SELECT id FROM hpc_batch ORDER BY rowid DESC LIMIT ? OFFSET ?",
                    (limit + 1, offset),
                ).fetchall()
                return BatchPage(
                    batch_ids=tuple(UUID(row[0]) for row in rows[:limit]),
                    next_offset=offset + limit if len(rows) > limit else None,
                )
    return BatchPage(batch_ids=())


@contextmanager
def worker_lock(ledger, name, *, create=False):
    flags = os.O_RDWR | os.O_NOFOLLOW
    if create:
        ledger.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        flags |= os.O_CREAT
    ledger._check_storage()
    with os.fdopen(
        os.open(ledger.directory / f"{name}.lock", flags, 0o600), "r+"
    ) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def worker_active(ledger, name):
    try:
        with worker_lock(ledger, name):
            return False
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True


class Journal:
    def __init__(self, ledger, batch_id: UUID):
        self.ledger = ledger
        self.batch_id = batch_id
        self.lock_name = f"batch-{batch_id.hex}"

    def submit(self, plan):
        with self.ledger._open(write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS hpc_batch (
                id TEXT PRIMARY KEY, plan TEXT NOT NULL, history TEXT NOT NULL
            )""")
            db.execute(
                "INSERT OR IGNORE INTO hpc_batch VALUES (?, ?, '[]')",
                (self.batch_id.hex, plan.model_dump_json()),
            )
            (registered,) = db.execute(
                "SELECT plan FROM hpc_batch WHERE id=?", (self.batch_id.hex,)
            ).fetchone()
            if Plan.model_validate_json(registered) != plan:
                raise ValueError(
                    "This batch ID belongs to different inputs or providers"
                )

    def read(self):
        if self.ledger.path.exists():
            with self.ledger._open() as db:
                if db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='hpc_batch'"
                ).fetchone():
                    row = db.execute(
                        "SELECT plan, history FROM hpc_batch WHERE id=?",
                        (self.batch_id.hex,),
                    ).fetchone()
                    if row is not None:
                        return Plan.model_validate_json(row[0]), [
                            Dispatch.model_validate(item) for item in json.loads(row[1])
                        ]
        raise ValueError("Unknown HPC batch")

    def save_history(self, history):
        with self.ledger._open(write=True) as db:
            db.execute(
                "UPDATE hpc_batch SET history=? WHERE id=?",
                (
                    json.dumps([item.model_dump(mode="json") for item in history]),
                    self.batch_id.hex,
                ),
            )

    def active(self):
        return worker_active(self.ledger, self.lock_name)

    def safe_to_transfer(self, job_id):
        receipt, _ = self.ledger.attempt(job_id.hex)
        if receipt is None or unresolved(receipt):
            return False
        if receipt.outcome == "refused":
            return (
                receipt.release_status == "unassigned"
                and receipt.error_code in CAPACITY_REFUSALS
            )
        return (
            receipt.outcome in ("timeout", "interrupted")
            and receipt.release_status == "confirmed"
        )

    def observe_attempt(self, attempt, active):
        receipt, _ = self.ledger.attempt(attempt.job_id.hex)
        target = scope(receipt) if receipt is not None else None
        reason = attempt.error_code
        release = receipt.release_status if receipt else None
        deadline = attempt.started_at + timedelta(seconds=DISPATCH_TIMEOUT_SECONDS)
        if receipt is not None and receipt.state == "final" and not unresolved(receipt):
            completed = receipt.outcome == "completed" and release == "confirmed"
            state = "completed" if completed else "retryable"
            reason = receipt.error_code or reason
        elif active:
            state = "overdue" if utcnow() >= deadline else "running"
        elif receipt is not None and unresolved(receipt):
            state = "reconciliation-required"
            reason = receipt.error_code or reason or "provider-state-unconfirmed"
        else:
            state = "retryable"
            reason = reason or "interrupted-before-allocation"
        return AttemptStatus(
            job_id=attempt.job_id,
            provider=attempt.provider,
            started_at=attempt.started_at,
            deadline_at=deadline,
            state=state,
            reason=reason,
            release_status=release,
            account=attempt.account or (target.account_ref if target else None),
        )

    def status(self, plan, history, *, active=False):
        parts = []
        recovery = []
        for index in range(len(plan.chunks)):
            attempts = tuple(
                self.observe_attempt(item, active and item == history[-1])
                for item in history
                if item.part == index
            )
            recovery.extend(
                a.job_id for a in attempts if a.state == "reconciliation-required"
            )
            state = attempts[-1].state if attempts else "queued"
            if state == "retryable" and len(attempts) >= MAX_ATTEMPTS:
                state = "exhausted"
            parts.append(Part(index=index, state=state, attempts=attempts))
        current = next(
            (part.state for part in parts if part.state != "completed"), "completed"
        )
        if current == "completed" and recovery:
            current = "completed-with-recovery-pending"
        return BatchStatus(
            batch_id=self.batch_id,
            state=current,
            parts=tuple(parts),
            completed_parts=sum(part.state == "completed" for part in parts),
            reconciliation_jobs=tuple(recovery),
        )

    async def step(self, provider, retry, run, *, auto_failover=False):
        with worker_lock(self.ledger, self.lock_name, create=True):
            plan, history = self.read()
            if provider not in plan.providers:
                raise ValueError("This provider is outside the batch authorization")
            status = self.status(plan, history)
            part = next(
                (part for part in status.parts if part.state != "completed"), None
            )
            if part is None or part.state == "exhausted":
                return status
            # A different provider can redo this safe, pure calculation while
            # the previous orphan remains visible for recovery.
            blocked = {
                a.provider
                for a in part.attempts
                if a.state == "reconciliation-required"
            }
            if len(part.attempts) >= MAX_ATTEMPTS:
                return status
            if part.attempts and not retry:
                if not auto_failover or not self.safe_to_transfer(
                    part.attempts[-1].job_id
                ):
                    return status
                attempted = {a.provider for a in part.attempts}
                candidates = [
                    candidate
                    for candidate in plan.providers
                    if candidate not in attempted
                ]
            elif provider in blocked:
                return status
            else:
                candidates = [provider]
                if auto_failover:
                    candidates.extend(
                        candidate
                        for candidate in plan.providers
                        if candidate != provider
                    )
            candidates = [
                candidate for candidate in candidates if candidate not in blocked
            ]
            for candidate in candidates[: MAX_ATTEMPTS - len(part.attempts)]:
                # Legacy batches retain the first recorded account for a provider.
                account = plan.accounts.get(candidate) or next(
                    (
                        a.account
                        for p in status.parts
                        for a in p.attempts
                        if a.provider == candidate and a.account
                    ),
                    None,
                )
                item = Dispatch(
                    job_id=uuid4(),
                    part=part.index,
                    provider=candidate,
                    started_at=utcnow(),
                    account=account,
                )
                history.append(item)
                self.save_history(history)
                result = await run(
                    item.job_id,
                    "t4-vector-similarity-v1",
                    candidate,
                    plan.chunks[part.index],
                    **({"account": account} if account else {}),
                )
                if result.error_code:
                    history[-1] = item.model_copy(
                        update={"error_code": result.error_code}
                    )
                    self.save_history(history)
                if not auto_failover or not self.safe_to_transfer(item.job_id):
                    break
            return self.status(plan, history)
