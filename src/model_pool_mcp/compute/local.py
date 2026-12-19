"""Bridge existing operation provenance and the CPU worker to compute receipts."""

from asyncio import CancelledError
import platform
import re
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from time import monotonic

from ..catalog import root
from ..contracts import PoolError
from ..planner import REQUIRED
from .contracts import Implementation, LOCAL_CPU, Workload, utcnow
from .ledger import Attempt, Ledger
from .routing import Candidate, PlacementPolicy, decide


def describe(capability, inputs):
    fields = REQUIRED[capability]
    if "file_b64" in fields and inputs.file_b64 is not None:
        return Workload(
            capability=capability,
            workload_class="file",
            size=len(inputs.file_b64),
            unit="encoded-bytes",
        )
    for field in ("matrix", "weights", "values", "texts", "passages", "labels"):
        if field in fields and (values := getattr(inputs, field)):
            return Workload(
                capability=capability,
                workload_class=field,
                size=len(values),
                unit="items",
            )
    chars = sum(
        len(value)
        for name in fields
        if name not in ("embedding_role", "code_language")
        and isinstance(value := getattr(inputs, name), str)
    )
    return Workload(
        capability=capability, workload_class="scalar", size=chars, unit="characters"
    )


def implementation(capability, engine, *, model=None, revision=None):
    slug = re.sub(r"[^a-z0-9._-]", "-", engine.lower())
    return Implementation(
        capability=capability,
        implementation_id=(model or slug) + "." + capability,
        engine=slug,
        revision=revision,
    )


@lru_cache(maxsize=1)
def target():
    hardware = platform.machine()
    try:
        with Path("/proc/cpuinfo").open() as details:
            for line in details:
                name, separator, value = line.partition(":")
                if separator and name.strip() == "model name":
                    hardware = value.strip()
                    break
    except OSError:
        pass
    slug = re.sub(r"[^a-z0-9._-]+", "-", hardware.lower()).strip("-")[:120]
    return LOCAL_CPU.model_copy(update={"hardware": slug or None})


def place(workload, alternatives):
    return decide(
        workload,
        tuple(
            Candidate(
                implementation=impl,
                target=target(),
                qualified=True,
                local_admission=reasons,
            )
            for impl, reasons in alternatives
        ),
        PlacementPolicy(as_of=utcnow()),
    )


@contextmanager
def local_attempt(request_id, index, capability, inputs, *, job_id=None):
    try:
        ledger = Ledger(root())
    except (PoolError, OSError):
        ledger = None
    trace = Attempt(ledger, request_id, index, describe(capability, inputs), job_id=job_id)
    start = monotonic()
    outcome, code = "completed", None
    try:
        yield trace
    except PoolError as exc:
        code = exc.code
        if exc.code == "timeout":
            outcome = "timeout"
        else:
            outcome = "failed" if trace.receipt.assigned_at else "rejected"
        raise
    except BaseException as exc:
        outcome = (
            "cancelled"
            if isinstance(exc, (KeyboardInterrupt, CancelledError))
            else "interrupted"
        )
        raise
    finally:
        trace.update(
            state="final",
            outcome=outcome,
            error_code=code,
            ended_at=trace.stamp(),
            elapsed_ms=(monotonic() - start) * 1000,
        )


def shadow(trace, language, *, embedding_shape=None):
    from .shadow import project

    project(trace, language, embedding_shape=embedding_shape)


def builtin_revision(capability):
    from importlib.metadata import PackageNotFoundError, version
    import sys

    distribution = {
        "inspect_code": "tree-sitter",
        "solve_linear": "sympy",
        "check_constraints": "z3-solver",
        "optimize_selection": "ortools",
        "forecast": "scikit-learn",
        "detect_anomalies": "scikit-learn",
    }.get(capability)
    if distribution is None:
        return ".".join(str(value) for value in sys.version_info[:3])
    try:
        return re.sub(r"[^a-z0-9._-]", "-", version(distribution).lower())
    except PackageNotFoundError:
        return None
