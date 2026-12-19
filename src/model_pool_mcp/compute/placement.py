"""Bounded CP-SAT research model for already-admitted synthetic placements."""

from dataclasses import dataclass
from time import perf_counter


@dataclass(frozen=True)
class Slot:
    resource: str
    shared_scope: str
    opens: int
    closes: int
    memory_bytes: int


@dataclass(frozen=True)
class Job:
    name: str
    priority: int
    deadline: int
    memory_bytes: int
    duration: dict[str, int]
    dependencies: tuple[str, ...] = ()


def compare(jobs, slots, scope_seconds, *, max_seconds=0.25):
    """Compare greedy to CP-SAT. All windows and durations use integer seconds.

    Each resource and each shared scope permit one concurrent lease. Total time
    in a scope is limited by the caller's known conservative allowance.
    """
    if (
        not 1 <= len(jobs) <= 24
        or not 1 <= len(slots) <= 16
        or not 0 < max_seconds <= 1
    ):
        raise ValueError("Placement model outside study bounds")
    job_ids = {job.name for job in jobs}
    slot_ids = {slot.resource for slot in slots}
    if len(job_ids) != len(jobs) or len(slot_ids) != len(slots):
        raise ValueError("Duplicate job/resource ID")

    def valid_units(value):
        return type(value) is int and 0 <= value <= 86400

    if any(not valid_units(value) for value in scope_seconds.values()):
        raise ValueError("Shared allowances must be known, bounded integer seconds")
    seen = set()
    for job in jobs:
        if (
            not 1 <= job.priority <= 100
            or type(job.priority) is not int
            or not valid_units(job.deadline)
            or job.memory_bytes < 0
            or not set(job.dependencies) <= seen
            or not job.duration.keys() <= slot_ids
            or any(
                not valid_units(duration) or duration == 0
                for duration in job.duration.values()
            )
        ):
            raise ValueError("Invalid job or dependencies outside topological order")
        seen.add(job.name)
    for slot in slots:
        if (
            not valid_units(slot.opens)
            or not valid_units(slot.closes)
            or slot.opens >= slot.closes
            or slot.memory_bytes < 0
            or slot.shared_scope not in scope_seconds
        ):
            raise ValueError("Invalid window, memory or unknown shared allowance")

    choices = {
        job.name: [
            (slot, job.duration[slot.resource])
            for slot in slots
            if slot.resource in job.duration
            and job.memory_bytes <= slot.memory_bytes
            and slot.opens + job.duration[slot.resource]
            <= min(slot.closes, job.deadline)
        ]
        for job in jobs
    }
    started = perf_counter()
    greedy, used, occupied = {}, {}, {}
    for job in jobs:
        if not all(name in greedy for name in job.dependencies):
            continue
        ready = max((greedy[name]["end"] for name in job.dependencies), default=0)
        options = []
        for slot, duration in choices[job.name]:
            scope = slot.shared_scope
            start = max(slot.opens, ready, occupied.get(scope, 0))
            if (
                start + duration <= min(slot.closes, job.deadline)
                and used.get(scope, 0) + duration <= scope_seconds[scope]
            ):
                options.append((start + duration, slot.resource, start, scope))
        if options:
            end, resource, start, scope = min(options)
            greedy[job.name] = {"resource": resource, "start": start, "end": end}
            occupied[scope] = end
            used[scope] = used.get(scope, 0) + end - start
    greedy_ms = (perf_counter() - started) * 1000

    started = perf_counter()
    try:
        from ortools.sat.python import cp_model
    except ImportError:
        return {
            "source": "synthetic",
            "solver_status": "UNAVAILABLE",
            "greedy": greedy,
            "selected": greedy,
            "greedy_ms": greedy_ms,
        }
    model = cp_model.CpModel()
    placements, scope_intervals, scope_usage = {}, {}, {}
    ends, selected = {}, {}
    horizon = max(slot.closes for slot in slots)
    for job in jobs:
        starts = model.NewIntVar(0, horizon, "start_" + job.name)
        ends[job.name] = model.NewIntVar(0, horizon, "end_" + job.name)
        selected[job.name] = model.NewBoolVar("selected_" + job.name)
        placements[job.name] = []
        for slot, duration in choices[job.name]:
            scope = slot.shared_scope
            active = model.NewBoolVar(job.name + "_" + slot.resource)
            interval = model.NewOptionalIntervalVar(
                starts, duration, ends[job.name], active, str(active)
            )
            model.Add(starts >= slot.opens).OnlyEnforceIf(active)
            model.Add(ends[job.name] <= min(slot.closes, job.deadline)).OnlyEnforceIf(
                active
            )
            placements[job.name].append((slot.resource, active, starts))
            scope_intervals.setdefault(scope, []).append(interval)
            scope_usage.setdefault(scope, []).append(active * duration)
        model.Add(
            sum(active for _, active, _ in placements[job.name]) == selected[job.name]
        )
        model.Add(ends[job.name] == 0).OnlyEnforceIf(selected[job.name].Not())
        for dependency in job.dependencies:
            model.AddImplication(selected[job.name], selected[dependency])
            model.Add(starts >= ends[dependency]).OnlyEnforceIf(selected[job.name])
    for scope, intervals in scope_intervals.items():
        model.AddNoOverlap(intervals)
        model.Add(sum(scope_usage[scope]) <= scope_seconds[scope])
    weight = horizon * len(jobs) + 1
    model.Maximize(
        sum(weight * job.priority * selected[job.name] - ends[job.name] for job in jobs)
    )
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_time_in_seconds = max_seconds
    status = solver.Solve(model)
    usable = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    chosen = greedy
    if usable:
        chosen = {
            name: {
                "resource": resource,
                "start": solver.Value(start),
                "end": solver.Value(ends[name]),
            }
            for name, options in placements.items()
            for resource, active, start in options
            if solver.Value(active)
        }

    def objective(plan):
        return sum(
            weight * job.priority - plan[job.name]["end"]
            for job in jobs
            if job.name in plan
        )

    return {
        "source": "synthetic",
        "selected": chosen if objective(chosen) >= objective(greedy) else greedy,
        "solver_status": solver.StatusName(status),
        "solver_objective": solver.ObjectiveValue() if usable else None,
        "best_bound": solver.BestObjectiveBound() if usable else None,
        "greedy_objective": objective(greedy),
        "greedy": greedy,
        "greedy_ms": greedy_ms,
        "solver_wall_ms": (perf_counter() - started) * 1000,
    }
