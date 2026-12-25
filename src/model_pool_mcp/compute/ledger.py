"""One private, versioned store for execution decisions and lifecycle receipts."""

import json
import logging
import os
import sqlite3
from time import monotonic
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .account_evidence import AccountEvidence
from .capacity import CapacityEvidence
from .contracts import QueueTransition, Receipt, utcnow

LOG = logging.getLogger(__name__)
MAX_WINDOW_ROWS = 2500
_E5_OBSERVATION = "e5_observation"
_E5_OBSERVATION_FIELDS = {"bootstrap_ms", "memory"}
_FILTERS = {
    "source": "source",
    "provider": "target.provider_id",
    "account": "target.account_ref",
    "resource": "target.resource_id",
    "hardware": "target.hardware",
    "capability": "workload.capability",
    "workload": "workload.workload_class",
    "outcome": "outcome",
    "request": "request_id",
    "job": "job_id",
    "attempt": "attempt_id",
}


def _stamp(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _closed(receipt):
    reused_end = receipt.lease_tasks[-1].ended_at if receipt.lease_tasks else None
    return max(
        filter(None, (receipt.ended_at, receipt.released_at, reused_end)), default=None
    )


class Ledger:
    def __init__(self, base: Path):
        self.directory = base.absolute() / ".compute"
        self.path = self.directory / "receipts-v1.sqlite3"

    def _check_storage(self):
        for path in (self.directory, self.path):
            if path.is_symlink() or (
                path.exists()
                and (path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077)
            ):
                raise OSError("Unsafe compute receipt storage")

    @contextmanager
    def _open(self, *, write=False):
        if write:
            self.directory.mkdir(mode=0o700, exist_ok=True)
        self._check_storage()
        if write:
            fd = os.open(self.path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            os.close(fd)
        connection = sqlite3.connect(
            self.path.as_uri() + ("?mode=rw" if write else "?mode=ro"),
            uri=True,
            timeout=0.05,
        )
        with closing(connection), connection:
            if not write:
                deadline = monotonic() + 0.2
                connection.set_progress_handler(
                    lambda: int(monotonic() > deadline), 500
                )
            if (
                write
                and not connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='receipt'"
                ).fetchone()
            ):
                connection.execute("""CREATE TABLE IF NOT EXISTS receipt (
                    id TEXT PRIMARY KEY, incurred TEXT NOT NULL, closed TEXT,
                    sequence INTEGER NOT NULL, body TEXT NOT NULL
                )""")
            if write:
                connection.execute(
                    "CREATE INDEX IF NOT EXISTS receipt_window ON receipt(incurred, id)"
                )
            yield connection

    def save(
        self, receipt: Receipt, *, recovery=None, guard=None, previous=None
    ) -> bool:
        # Private handles and the corresponding public sequence commit together.
        receipt = Receipt.model_validate_json(receipt.model_dump_json())
        measurement = receipt.embedding_measurement
        observation = (
            measurement.model_dump(
                mode="json", include=_E5_OBSERVATION_FIELDS, exclude_defaults=True
            )
            if measurement is not None
            else {}
        )
        # A concurrent older HPC process must still parse production receipts.
        portable_body = receipt.model_dump_json(
            exclude={"embedding_measurement": _E5_OBSERVATION_FIELDS}
        )
        closed = _closed(receipt)
        with self._open(write=True) as db:
            if guard is not None:
                db.execute("BEGIN IMMEDIATE")
                guard(db)
            args = (
                receipt.attempt_id,
                _stamp(receipt.created_at),
                _stamp(closed) if closed else None,
                receipt.sequence,
                portable_body,
            )
            if previous is None:
                cursor = db.execute(
                    """INSERT INTO receipt(id, incurred, closed, sequence, body) VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET closed=excluded.closed, sequence=excluded.sequence,
                       body=excluded.body WHERE excluded.sequence > receipt.sequence
                       AND json_extract(receipt.body, '$.state') != 'final'""",
                    args,
                )
            else:
                cursor = db.execute(
                    """UPDATE receipt SET closed=?, sequence=?, body=?
                       WHERE id=? AND sequence=?""",
                    (*args[2:], receipt.attempt_id, previous),
                )
            if cursor.rowcount == 1 and (recovery is not None or observation):
                db.execute("""CREATE TABLE IF NOT EXISTS provider_recovery (
                    id TEXT PRIMARY KEY, body TEXT NOT NULL
                )""")
                if observation:
                    if recovery is None:
                        existing = db.execute(
                            "SELECT body FROM provider_recovery WHERE id=?",
                            (receipt.attempt_id,),
                        ).fetchone()
                        recovery = json.loads(existing[0]) if existing else {}
                    recovery = {**recovery, _E5_OBSERVATION: observation}
                db.execute(
                    "INSERT OR REPLACE INTO provider_recovery VALUES (?, ?)",
                    (receipt.attempt_id, json.dumps(recovery)),
                )
            return cursor.rowcount == 1

    def attempt(self, attempt_id):
        if not self.path.exists():
            return None, None
        with self._open() as db:
            row = db.execute(
                "SELECT body FROM receipt WHERE id=?", (attempt_id,)
            ).fetchone()
            if row is None:
                return None, None
            recovery = None
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='provider_recovery'"
            ).fetchone():
                recovery = db.execute(
                    "SELECT body FROM provider_recovery WHERE id=?", (attempt_id,)
                ).fetchone()
        handle = json.loads(recovery[0]) if recovery else {}
        observation = handle.pop(_E5_OBSERVATION, None)
        if observation:
            data = json.loads(row[0])
            if data.get("embedding_measurement") is not None:
                data["embedding_measurement"].update(observation)
            return Receipt.model_validate(data), handle or None
        return Receipt.model_validate_json(row[0]), handle or None

    def save_portfolio(self, study_id, result):
        body = json.dumps(result, separators=(",", ":"), allow_nan=False)
        if len(body.encode()) > 4 * 2**20:
            raise ValueError("Portfolio output exceeds the ledger record limit")
        with self._open(write=True) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS scientific_portfolio "
                "(id TEXT PRIMARY KEY, created TEXT NOT NULL, body TEXT NOT NULL)"
            )
            db.execute(
                "INSERT INTO scientific_portfolio VALUES (?, ?, ?)",
                (study_id, _stamp(utcnow()), body),
            )

    def portfolios(self):
        if not self.path.exists():
            return []
        with self._open() as db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='scientific_portfolio'"
            ).fetchone():
                return []
            return db.execute(
                "SELECT id, created FROM scientific_portfolio ORDER BY created DESC LIMIT 20"
            ).fetchall()

    def portfolio(self, study_id):
        if not self.path.exists():
            return None
        with self._open() as db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='scientific_portfolio'"
            ).fetchone():
                return None
            row = db.execute(
                "SELECT body FROM scientific_portfolio WHERE id=?", (study_id,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def save_capacity(self, evidence: CapacityEvidence) -> bool:
        evidence = CapacityEvidence.model_validate_json(evidence.model_dump_json())
        with self._open(write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS capacity (
                id TEXT PRIMARY KEY, recorded TEXT NOT NULL, body TEXT NOT NULL
            )""")
            cursor = db.execute(
                "INSERT OR IGNORE INTO capacity VALUES (?, ?, ?)",
                (
                    evidence.evidence_id,
                    _stamp(evidence.recorded_at),
                    evidence.model_dump_json(),
                ),
            )
            return cursor.rowcount == 1

    def capacity(self):
        if not self.path.exists():
            return []
        with self._open() as db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='capacity'"
            ).fetchone():
                return []
            rows = db.execute(
                "SELECT body FROM capacity ORDER BY recorded DESC, id LIMIT 100"
            ).fetchall()
        return [CapacityEvidence.model_validate_json(row[0]) for row in rows]

    def record_account_evidence(
        self, evidence: AccountEvidence, *, modal_workspace: str | None = None
    ) -> bool:
        snapshot = AccountEvidence.model_validate_json(evidence.model_dump_json())
        if modal_workspace is not None and (
            snapshot.provider_id != "modal"
            or not modal_workspace.strip()
            or len(modal_workspace) > 128
        ):
            raise ValueError("Invalid Modal billing workspace")
        observed = _stamp(snapshot.observed_at)
        with self._open(write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS account_evidence (
                provider TEXT NOT NULL, account TEXT NOT NULL, observed TEXT NOT NULL, body TEXT NOT NULL,
                PRIMARY KEY (provider, account)
            )""")
            cursor = db.execute(
                """INSERT INTO account_evidence VALUES (?, ?, ?, ?)
                   ON CONFLICT(provider, account) DO UPDATE SET observed=excluded.observed, body=excluded.body
                   WHERE excluded.observed > account_evidence.observed""",
                (
                    snapshot.provider_id,
                    snapshot.account_ref,
                    observed,
                    snapshot.model_dump_json(),
                ),
            )
            if cursor.rowcount == 1 and modal_workspace is not None:
                # The receipt body and table stay readable by the previous release.
                db.execute("""CREATE TABLE IF NOT EXISTS modal_billing_workspace (
                    account TEXT PRIMARY KEY, observed TEXT NOT NULL, workspace TEXT NOT NULL
                )""")
                db.execute(
                    """INSERT INTO modal_billing_workspace VALUES (?, ?, ?)
                       ON CONFLICT(account) DO UPDATE SET
                           observed=excluded.observed, workspace=excluded.workspace""",
                    (snapshot.account_ref, observed, modal_workspace),
                )
            return cursor.rowcount == 1

    def account_evidence(self):
        if not self.path.exists():
            return []
        with self._open() as db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='account_evidence'"
            ).fetchone():
                return []
            rows = db.execute(
                "SELECT body FROM account_evidence ORDER BY observed DESC LIMIT 100"
            ).fetchall()
        return [AccountEvidence.model_validate_json(row[0]) for row in rows]

    def read(
        self, start: datetime, end: datetime, filters=None
    ) -> tuple[list[Receipt], bool]:
        if not self.path.exists():
            return [], False
        clauses = ["incurred < ?", "(closed IS NULL OR closed >= ?)"]
        args = [_stamp(end), _stamp(start)]
        filter_clauses, filter_args = self._filters(filters or {})
        clauses.extend(filter_clauses)
        args.extend(filter_args)
        with self._open() as db:
            rows = db.execute(
                "SELECT body FROM receipt WHERE "
                + " AND ".join(clauses)
                + " ORDER BY incurred DESC, id LIMIT ?",
                (*args, MAX_WINDOW_ROWS + 1),
            ).fetchall()
        return [
            Receipt.model_validate_json(row[0]) for row in rows[:MAX_WINDOW_ROWS]
        ], len(rows) > MAX_WINDOW_ROWS

    @staticmethod
    def _filters(filters):
        clauses, args = [], []
        for field, value in filters.items():
            selected = "'$.decision.alternatives[' || json_extract(body, '$.decision.selected_index') || ']'"
            if field == "implementation":
                clauses.append(
                    f"json_extract(body, {selected} || '.implementation.implementation_id') = ?"
                )
            elif _FILTERS[field].startswith("target."):
                clauses.append(
                    f"COALESCE(json_extract(body, ?), json_extract(body, {selected} || ?)) = ?"
                )
                args.extend(("$." + _FILTERS[field], "." + _FILTERS[field]))
            elif field in ("job", "request", "attempt"):
                path = "$." + _FILTERS[field]
                clauses.append(
                    "(json_extract(body, ?) = ? OR EXISTS (SELECT 1 FROM "
                    "json_each(body, '$.lease_tasks') AS task WHERE json_extract(task.value, ?) = ?))"
                )
                args.extend((path, value, path, value))
                continue
            else:
                clauses.append("json_extract(body, ?) = ?")
                args.append("$." + _FILTERS[field])
            args.append(value)
        return clauses, args

    def operational(self, filters):
        """Read pending provider attempts and credit reservations regardless of age."""
        if not self.path.exists():
            return [], False
        clauses, args = self._filters(filters)
        clauses.append("""json_extract(body, '$.source') = 'provider-pilot' AND (
                json_extract(body, '$.credit.status') = 'pending'
                OR json_extract(body, '$.state') = 'allocating'
                OR json_extract(body, '$.allocation_unknown') = 1
                OR json_extract(body, '$.release_status') IN ('pending', 'failed', 'unknown')
            )""")
        with self._open() as db:
            rows = db.execute(
                "SELECT body FROM receipt WHERE "
                + " AND ".join(clauses)
                + " ORDER BY incurred DESC, id LIMIT ?",
                (*args, MAX_WINDOW_ROWS + 1),
            ).fetchall()
        return [
            Receipt.model_validate_json(row[0]) for row in rows[:MAX_WINDOW_ROWS]
        ], len(rows) > MAX_WINDOW_ROWS

    def pending_synthetic(self, target):
        if not self.path.exists():
            return []
        with self._open() as db:
            rows = db.execute(
                """WITH pending AS (
                    SELECT body, COALESCE(json_extract(body, '$.target'), json_extract(body,
                        '$.decision.alternatives[' || json_extract(body, '$.decision.selected_index')
                        || '].target')) AS scope
                    FROM receipt WHERE json_extract(body, '$.source') = 'synthetic'
                    AND ((json_extract(body, '$.owned') = 1
                          AND json_extract(body, '$.release_status') IN ('pending', 'failed', 'unknown'))
                         OR json_extract(body, '$.allocation_unknown') = 1
                         OR json_extract(body, '$.state') = 'allocating')
                   )
                   SELECT body FROM pending
                   WHERE json_extract(scope, '$.provider_id') = ?
                   AND json_extract(scope, '$.plan_id') = ?
                   AND json_extract(scope, '$.account_ref') = ?
                   LIMIT 100""",
                (target.provider_id, target.plan_id, target.account_ref),
            ).fetchall()
        return [Receipt.model_validate_json(row[0]) for row in rows]

    def has_unresolved_provider_pilot(self, target=None):
        if not self.path.exists():
            return False
        with self._open() as db:
            return self.unresolved_provider_pilot(db, target)

    @staticmethod
    def unresolved_provider_pilot(db, target):
        scope = """COALESCE(json_extract(body, '$.target'), json_extract(body,
                  '$.decision.alternatives[' || json_extract(body, '$.decision.selected_index')
                  || '].target'))"""
        return (
            db.execute(
                f"""WITH pending AS (
                SELECT {scope} AS scope FROM receipt
                WHERE json_extract(body, '$.source') = 'provider-pilot'
                AND (json_extract(body, '$.release_status') IN ('pending', 'failed', 'unknown')
                     OR json_extract(body, '$.allocation_unknown') = 1
                     OR json_extract(body, '$.state') = 'allocating')
            )
            SELECT 1 FROM pending
            WHERE ? IS NULL OR scope IS NULL OR (
                json_extract(scope, '$.provider_id') = ?
                AND json_extract(scope, '$.account_ref') = ?
            ) LIMIT 1""",
                (target.provider_id, target.provider_id, target.account_ref)
                if target
                else (None, None, None),
            ).fetchone()
            is not None
        )

    def _replace_unresolved(self, receipt, changes):
        updated = Receipt.model_validate_json(
            receipt.model_copy(
                update={
                    "sequence": receipt.sequence + 1,
                    **changes,
                }
            ).model_dump_json()
        )
        closed = _closed(updated)
        with self._open(write=True) as db:
            cursor = db.execute(
                """UPDATE receipt SET sequence=?, closed=?, body=?
                   WHERE id=? AND sequence=? AND json_extract(body, '$.source')='synthetic'
                   AND ((json_extract(body, '$.owned')=1
                         AND json_extract(body, '$.release_status') IN ('pending','failed','unknown'))
                        OR json_extract(body, '$.allocation_unknown')=1
                        OR json_extract(body, '$.state')='allocating')""",
                (
                    updated.sequence,
                    _stamp(closed),
                    updated.model_dump_json(),
                    receipt.attempt_id,
                    receipt.sequence,
                ),
            )
            return updated if cursor.rowcount == 1 else None

    def reconcile_release(self, receipt, *, status, requested, released):
        if not receipt.owned:
            raise ValueError("Release requires an owned assignment")
        tasks = tuple(
            task
            if task.outcome is not None
            else task.model_copy(
                update={
                    "outcome": "interrupted",
                    "ended_at": max(task.started_at, requested),
                }
            )
            for task in receipt.lease_tasks
        )
        return self._replace_unresolved(
            receipt,
            {
                "state": "final",
                "outcome": receipt.outcome
                or (
                    "completed" if receipt.lease_primary_completed_at else "interrupted"
                ),
                "ended_at": receipt.ended_at
                or receipt.lease_primary_completed_at
                or requested,
                "lease_tasks": tasks,
                "release_status": status,
                "release_requested_at": requested,
                "released_at": released,
            },
        )

    def reconcile_queue(self, receipt, *, status, observed):
        queue = receipt.queue
        if (
            receipt.owned
            or queue is None
            or status.request_ref != queue.request_ref
            or (status.lease is None and not status.no_runtime_confirmed)
        ):
            raise ValueError(
                "Queue reconciliation requires exact terminal or assignment evidence"
            )
        stamps = [
            queue.entered_at,
            receipt.ended_at,
            *[event.observed_at for event in receipt.queue_transitions],
        ]
        observed = max([observed, *filter(None, stamps)])
        changes = {
            "state": "final",
            "outcome": receipt.outcome or "interrupted",
            "ended_at": receipt.ended_at or observed,
            "allocation_unknown": False,
            "queue": queue.model_copy(update={"state": status.state}),
            "queue_transitions": (
                *receipt.queue_transitions,
                QueueTransition(state=status.state, observed_at=observed),
            ),
        }
        if status.lease is not None:
            selection = receipt.decision.selection if receipt.decision else None
            lease = status.lease
            if (
                selection is None
                or lease.target != selection.target
                or lease.attempt_id != receipt.attempt_id
                or not lease.created_for_attempt
            ):
                raise ValueError("Late assignment ownership unverified")
            changes.update(
                target=lease.target,
                assignment_id=lease.assignment_id,
                device_refs=lease.device_refs,
                owned=True,
                assigned_at=observed,
                ended_at=observed,
                release_status="pending",
            )
        return self._replace_unresolved(receipt, changes)


def record(ledger, receipt):
    """Report storage failures separately from the capability response."""
    try:
        if ledger is not None:
            ledger.save(receipt)
    except (OSError, sqlite3.Error, ValueError) as exc:
        LOG.warning("Compute receipt unavailable (%s)", type(exc).__name__)


class DuplicateDispatch(RuntimeError):
    """A provider dispatch already owns this attempt ID."""


class Attempt:
    def __init__(
        self,
        ledger,
        request_id,
        operation_index,
        workload,
        *,
        source="local-worker",
        created_at=None,
        job_id=None,
        attempt_id=None,
        decision=None,
    ):
        self.ledger = ledger
        self.receipt = Receipt(
            source=source,
            request_id=request_id,
            job_id=job_id or uuid4().hex,
            attempt_id=attempt_id or uuid4().hex,
            operation_index=operation_index,
            workload=workload,
            created_at=created_at or utcnow(),
            decision=decision,
        )
        if attempt_id is None:
            record(self.ledger, self.receipt)
        elif not self.ledger.save(self.receipt):
            raise DuplicateDispatch("The dispatch was already recorded")

    def update(self, *, persist=True, **changes):
        self.receipt = self.receipt.model_copy(
            update={"sequence": self.receipt.sequence + 1, **changes}
        )
        if persist:
            record(self.ledger, self.receipt)

    def stamp(self):
        # A backwards wall-clock adjustment cannot invert the recorded phase order.
        receipt = self.receipt
        return max(
            filter(
                None,
                (
                    utcnow(),
                    receipt.created_at,
                    receipt.assigned_at,
                    receipt.ended_at,
                    receipt.release_requested_at,
                    receipt.released_at,
                ),
            )
        )
