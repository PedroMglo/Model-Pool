"""Lifecycle duration projections shared by the read model and qualification."""


def phases(row):
    def elapsed(start, end):
        return (end - start).total_seconds() * 1000 if start and end else None

    measured = row.notebook_measurement
    queue = row.queue.wait_elapsed_seconds if row.queue else None
    timed_provider_call = row.source == "provider-pilot" and (
        measured is None or measured.confirmation_source != "colab-notebook-ui"
    )
    execution_call_ms = row.elapsed_ms if timed_provider_call else None
    execution_unattributed_ms = None
    if (
        execution_call_ms is not None
        and row.worker_pipeline_ms is not None
        and execution_call_ms >= row.worker_pipeline_ms
    ):
        execution_unattributed_ms = execution_call_ms - row.worker_pipeline_ms
    return {
        "queue_ms": queue * 1000 if queue is not None else None,
        "preflight_observation_ms": (
            elapsed(row.created_at, row.allocation_requested_at)
            if timed_provider_call
            else None
        ),
        "allocation_observation_ms": (
            measured.allocation_request_to_assignment_observation_ms
            if measured
            else elapsed(row.allocation_requested_at, row.assigned_at)
        ),
        "post_assignment_observation_ms": (
            elapsed(row.assigned_at, row.execution_started_at)
            if timed_provider_call
            else None
        ),
        "preparation_ms": measured.setup_ms if measured else None,
        "transfer_ms": measured.transfer_ms if measured else None,
        "computation_ms": measured.computation_wall_ms if measured else None,
        "execution_call_ms": execution_call_ms,
        "execution_unattributed_ms": execution_unattributed_ms,
        "release_observation_ms": row.teardown_ms,
        "request_to_release_ms": elapsed(row.created_at, row.released_at),
    }
