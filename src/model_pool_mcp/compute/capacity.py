"""Interval arithmetic and explicitly conditional empirical capacity estimates."""

from collections import defaultdict
from datetime import timedelta
from math import ceil
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from .contracts import Contract, NonNegative, OpaqueId, Target


def percentile(values, p):
    return sorted(values)[max(0, ceil(len(values) * p) - 1)]


def union(intervals):
    merged = []
    for left, right in sorted(intervals):
        if left >= right:
            continue
        if merged and left <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(right, merged[-1][1]))
        else:
            merged.append((left, right))
    return merged


def seconds(intervals):
    return sum((right - left).total_seconds() for left, right in union(intervals))


def known_capacity(start, end, approved, blocked):
    """Use only approved windows on identified devices and known shared blocks.

    Either map may be explicitly unknown. An empty map means confirmed empty.
    Blocking entries for a device must include reservations, other occupancy,
    maintenance and shared bottlenecks.
    """
    if approved is None:
        return {"ceiling_device_hours": None, "schedulable_device_hours": None}

    def clip(windows):
        return union((max(start, left), min(end, right)) for left, right in windows)

    totals = defaultdict(float)
    for device, windows in approved.items():
        windows = clip(windows)
        totals["ceiling"] += seconds(windows)
        if blocked is not None and device in blocked:
            conflicts = clip(blocked[device])
            totals["blocked"] += seconds(
                (max(left, a), min(right, b))
                for left, right in windows
                for a, b in conflicts
            )
    known = blocked is not None and approved.keys() <= blocked.keys()
    return {
        "ceiling_device_hours": totals["ceiling"] / 3600,
        "schedulable_device_hours": (totals["ceiling"] - totals["blocked"]) / 3600
        if known
        else None,
    }


def projected_hours(samples, start, end, *, as_of, representative=False):
    """Scale non-overlapping, complete one-device windows of a single scope.

    Each entry is (start, end, observed available hours). Operators must
    independently justify representative sampling. Allocation success history
    by itself can't supply complete availability observations.
    """
    samples = sorted(samples)
    if not representative or len(samples) < 8 or not as_of <= start < end:
        return None
    if not as_of - timedelta(days=30) <= samples[-1][1] <= as_of:
        return None
    previous_end = samples[0][0]
    ratios = []
    for left, right, hours in samples:
        length = (right - left).total_seconds() / 3600
        if not previous_end <= left < right <= as_of or not 0 <= hours <= length:
            return None
        ratios.append(hours / length)
        previous_end = right
    horizon = (end - start).total_seconds() / 3600
    return {
        "source": "empirical-estimate",
        "hours": percentile(ratios, 0.5) * horizon,
        "p10_hours": percentile(ratios, 0.1) * horizon,
        "p90_hours": percentile(ratios, 0.9) * horizon,
        "sample_count": len(ratios),
        "observed_from": samples[0][0],
        "observed_until": samples[-1][1],
        "assumption": "One device, comparable observation windows and conditions. Empirical quantiles, no guarantee.",
    }


# This is an observation extension for complete windows, independent of the
# PR #19 point-in-time quota and benchmark measurements.
class Interval(Contract):
    start: AwareDatetime
    end: AwareDatetime

    @model_validator(mode="after")
    def check_interval(self):
        if self.start >= self.end:
            raise ValueError("Availability intervals require increasing dates")
        return self

    def bounds(self):
        return self.start, self.end


class DeviceSchedule(Contract):
    device_ref: OpaqueId
    approved: Annotated[tuple[Interval, ...], Field(max_length=32)]
    blocked: Annotated[tuple[Interval, ...], Field(max_length=32)] | None = None


class AvailabilitySample(Contract):
    window: Interval
    available_hours: NonNegative

    @model_validator(mode="after")
    def check_duration(self):
        if (
            self.available_hours
            > (self.window.end - self.window.start).total_seconds() / 3600
        ):
            raise ValueError("Available hours exceed the complete one-device window")
        return self


class CapacityEvidence(Contract):
    schema_version: Literal["1.0.0"] = "1.0.0"
    evidence_id: OpaqueId
    source: Literal["synthetic", "operator-schedule"]
    target: Target
    recorded_at: AwareDatetime
    valid_until: AwareDatetime
    horizon: Interval
    schedules: Annotated[tuple[DeviceSchedule, ...], Field(max_length=16)] = ()
    history: Annotated[tuple[AvailabilitySample, ...], Field(max_length=64)] = ()
    representative: bool = False
    user_budget_hours: NonNegative | None = None

    @model_validator(mode="after")
    def check_scope(self):
        if self.recorded_at >= self.valid_until:
            raise ValueError("Expired capacity record")
        if self.source == "operator-schedule" and (
            self.target.external or self.history
        ):
            raise ValueError("Operator schedule applies to local prospective windows")
        if self.target.external and self.target.account_ref is None:
            raise ValueError("Account scope required for external capacity evidence")
        if len({item.device_ref for item in self.schedules}) != len(self.schedules):
            raise ValueError("Duplicate schedule device references")
        return self

    def summarize(self, as_of):
        if not self.recorded_at <= as_of < self.valid_until:
            return {
                "status": "stale",
                "ceiling_device_hours": None,
                "schedulable_device_hours": None,
                "projected_hours": None,
                "user_budget_hours": self.user_budget_hours,
            }
        approved = {
            schedule.device_ref: [window.bounds() for window in schedule.approved]
            for schedule in self.schedules
        }
        blocked = {
            schedule.device_ref: [window.bounds() for window in schedule.blocked]
            for schedule in self.schedules
            if schedule.blocked is not None
        }
        start, end = max(self.horizon.start, as_of), self.horizon.end
        summary = known_capacity(start, end, approved or None, blocked)
        forecast = projected_hours(
            [
                (*sample.window.bounds(), sample.available_hours)
                for sample in self.history
            ],
            start,
            end,
            as_of=as_of,
            representative=self.representative,
        )
        return {
            "status": "fresh" if start < end else "window-ended",
            **summary,
            "projected_hours": forecast,
            "user_budget_hours": self.user_budget_hours,
        }
