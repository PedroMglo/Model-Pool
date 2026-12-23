"""Lifecycle duration projections shared by the read model and qualification."""


def phases(row):
    def elapsed(start, end):
        return (end - start).total_seconds() * 1000 if start and end else None

    measured = row.notebook_measurement
    tensor = row.tensor_measurement
    capacity = row.tensor_capacity_measurement
    embedding = row.embedding_measurement
    queue = row.queue.wait_elapsed_seconds if row.queue else None
    timed_provider_call = row.source == "provider-pilot" and (
        measured is None or measured.confirmation_source != "colab-notebook-ui"
    )
    timed_fixture_call = timed_provider_call or tensor is not None
    execution_call_ms = row.elapsed_ms if timed_fixture_call else None
    execution_unattributed_ms = None
    if (
        execution_call_ms is not None
        and row.worker_pipeline_ms is not None
        and execution_call_ms >= row.worker_pipeline_ms
    ):
        execution_unattributed_ms = execution_call_ms - row.worker_pipeline_ms
    observed_mcp_ms = {}
    for call in row.colab_mcp_calls:
        observed_mcp_ms[call.phase] = (
            observed_mcp_ms.get(call.phase, 0) + call.elapsed_ms
        )
    mcp_execution_ms = observed_mcp_ms.get("execution")
    mcp_execution_unattributed_ms = None
    if (
        row.colab_mcp_calls_omitted == 0
        and mcp_execution_ms is not None
        and row.worker_pipeline_ms is not None
        and mcp_execution_ms >= row.worker_pipeline_ms
    ):
        mcp_execution_unattributed_ms = mcp_execution_ms - row.worker_pipeline_ms
    timings = {
        "queue_ms": queue * 1000 if queue is not None else None,
        "preflight_observation_ms": (
            elapsed(row.created_at, row.allocation_requested_at)
            if timed_fixture_call
            else None
        ),
        "allocation_observation_ms": (
            measured.allocation_request_to_assignment_observation_ms
            if measured
            else elapsed(row.allocation_requested_at, row.assigned_at)
        ),
        "post_assignment_observation_ms": (
            elapsed(row.assigned_at, row.execution_started_at)
            if timed_fixture_call
            else None
        ),
        "preparation_ms": measured.setup_ms if measured else None,
        "initialization_ms": None,
        "compilation_ms": None,
        "transfer_ms": measured.transfer_ms if measured else None,
        "result_staging_ms": None,
        "computation_ms": measured.computation_wall_ms if measured else None,
        "execution_call_ms": execution_call_ms,
        "execution_unattributed_ms": execution_unattributed_ms,
        "colab_mcp_observed_ms_by_phase": observed_mcp_ms or None,
        "colab_mcp_execution_unattributed_ms": mcp_execution_unattributed_ms,
        "release_observation_ms": row.teardown_ms,
        "request_to_release_ms": elapsed(row.created_at, row.released_at),
    }
    if tensor:
        timings.update(
            preparation_ms=tensor.generation_ms,
            initialization_ms=tensor.initialization_ms,
            compilation_ms=tensor.compilation_ms,
            transfer_ms=tensor.input_staging_ms,
            result_staging_ms=tensor.result_staging_ms,
            computation_ms=sum(tensor.computation_ms),
        )
    if capacity:
        timings.update(
            initialization_ms=capacity.init_ms,
            preparation_ms=capacity.generation_ms,
            transfer_ms=capacity.transfer_ms,
            computation_ms=sum(capacity.compute_ms),
            device_stream_elapsed_ms=sum(capacity.device_ms),
            validation_ms=capacity.verification_ms,
        )
    if embedding:
        timings.update(
            initialization_ms=embedding.dependency_ms,
            preparation_ms=embedding.setup_ms,
            public_artifact_acquisition_ms=embedding.artifact_ms,
            embedding_pass_ms=embedding.embedding_ms,
        )
    if row.vector_measurement:
        timings["computation_ms"] = row.vector_measurement.computation_ms
    return timings


def observed_t4_usage(rows, start, end):
    """Local observations for single-GPU provider pilots, independent of billing."""
    confirmed = [
        row
        for row in rows
        if row.source == "provider-pilot"
        and row.target
        and row.target.resource_id == "nvidia-t4"
        and row.owned
        and row.release_status == "confirmed"
        and row.assigned_at
        and row.released_at
    ]
    lease_time = sum(
        max(
            0, (min(end, row.released_at) - max(start, row.assigned_at)).total_seconds()
        )
        for row in confirmed
    )
    compute = [
        value
        for row in confirmed
        if start <= row.assigned_at < row.released_at <= end
        and (value := phases(row)["computation_ms"]) is not None
    ]
    return {
        "observed_provider_t4_hours": lease_time / 3600 if confirmed else None,
        "measured_provider_computation_hours": sum(compute) / 3_600_000
        if compute
        else None,
        "measured_provider_computation_jobs": len(compute),
    }
