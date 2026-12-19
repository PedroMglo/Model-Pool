"""Lifecycle duration projections shared by the read model and qualification."""


def phases(row):
    def elapsed(start, end):
        return (end - start).total_seconds() * 1000 if start and end else None

    measured = row.notebook_measurement
    queue = row.queue.wait_elapsed_seconds if row.queue else None
    return {
        "queue_ms": queue * 1000 if queue is not None else None,
        "allocation_observation_ms": (
            measured.allocation_request_to_assignment_observation_ms
            if measured
            else elapsed(row.allocation_requested_at, row.assigned_at)
        ),
        "preparation_ms": measured.setup_ms if measured else None,
        "transfer_ms": measured.transfer_ms if measured else None,
        "computation_ms": measured.computation_wall_ms if measured else None,
        "release_observation_ms": row.teardown_ms,
        "request_to_release_ms": elapsed(row.created_at, row.released_at),
    }
