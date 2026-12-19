"""Canonical presentation and exports for stored scientific results."""

import csv
import hashlib
import io
import json
from math import log10, sqrt
from statistics import NormalDist

from .contracts import SLAB_CHECKPOINTS, SLAB_FIXTURE, SLAB_REFERENCE

CONFIDENCE = 0.95
Z_95 = NormalDist().inv_cdf((1 + CONFIDENCE) / 2)


def _digest(data):
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _convergence(point):
    estimate = point.transmitted / point.samples
    correction = Z_95**2 / point.samples
    center = (estimate + correction / 2) / (1 + correction)
    radius = (
        Z_95
        * sqrt((estimate * (1 - estimate) + correction / 4) / point.samples)
        / (1 + correction)
    )
    return {
        "samples": point.samples,
        "transmitted": point.transmitted,
        "estimate": estimate,
        "lower": max(0.0, center - radius),
        "upper": min(1.0, center + radius),
        "absolute_error": abs(estimate - SLAB_REFERENCE),
    }


def slab_result(receipt):
    measurement = receipt.slab_measurement
    if measurement is None:
        raise ValueError("This attempt has no stored slab measurement")
    fixture = {
        "id": SLAB_FIXTURE,
        "input_source": "synthetic",
        "optical_depth": 1,
        "path_distribution": "unit-rate-exponential",
        "quantity": "transmitted fraction",
        "units": "dimensionless",
        "seed": measurement.seed,
        "generator": "numpy-pcg64",
        "precision": "float64",
        "sample_checkpoints": list(SLAB_CHECKPOINTS),
    }
    convergence = [_convergence(point) for point in measurement.checkpoints]
    return {
        "evidence_source": "measured-local",
        "attempt_id": receipt.attempt_id,
        "request_id": receipt.request_id,
        "job_id": receipt.job_id,
        "fixture": fixture,
        "fixture_sha256": _digest(fixture),
        "counts_sha256": _digest(
            [point.model_dump(mode="json") for point in measurement.checkpoints]
        ),
        "numpy_version": measurement.numpy_version,
        "reference": {"evidence_source": "analytical", "value": SLAB_REFERENCE},
        "interval": {"method": "Wilson score", "confidence": CONFIDENCE},
        "validation": {
            "passed": measurement.passed,
            "absolute_error_limit": measurement.tolerance,
        },
        "sample_compute_ms": measurement.sample_compute_ms,
        "photons_per_second": SLAB_CHECKPOINTS[-1]
        * 1000
        / measurement.sample_compute_ms
        if measurement.sample_compute_ms
        else None,
        "peak_worker_rss_kib": receipt.peak_worker_rss_kib,
        "elapsed_ms": receipt.elapsed_ms,
        "release_status": receipt.release_status,
        "convergence": convergence,
    }


def slab_plot(result):
    """Render the same convergence records used in JSON and CSV."""
    data = result["convergence"]
    reference = result["reference"]["value"]
    low = min(reference, *(point["lower"] for point in data))
    high = max(reference, *(point["upper"] for point in data))
    pad = (high - low) * 0.1
    bottom, top = max(0, low - pad), min(1, high + pad)
    start, end = log10(data[0]["samples"]), log10(data[-1]["samples"])

    def x(samples):
        return 84 + 568 * (log10(samples) - start) / (end - start)

    def y(value):
        return 235 - 174 * (value - bottom) / (top - bottom)

    def line(left, upper, right, lower, style):
        return (
            f'<line x1="{left:.2f}" y1="{upper:.2f}" x2="{right:.2f}" '
            f'y2="{lower:.2f}" {style}/>'
        )

    grid_style = 'stroke="#cbd5e1"'
    estimate_style = 'stroke="#0e7490" stroke-width="2"'
    parts = [
        (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 338" '
            'width="720" height="338" role="img">'
        ),
        "<title>Photon transmission convergence</title>",
        f"<desc>Estimates and pointwise 95% Wilson intervals. Analytical reference {reference:.9f}.</desc>",
        '<rect width="720" height="338" rx="8" fill="#f8fafc"/>',
        '<g fill="#0f172a" font-family="system-ui,sans-serif" font-size="12">',
        '<text x="34" y="33" font-size="19" font-weight="600">Photon transmission convergence</text>',
    ]
    for step in range(5):
        tick = bottom + step * (top - bottom) / 4
        parts.append(line(76, y(tick), 660, y(tick), grid_style))
        parts.append(
            f'<text x="68" y="{y(tick) + 4:.2f}" text-anchor="end">{tick:.3f}</text>'
        )
    parts.append(
        line(
            76,
            y(reference),
            660,
            y(reference),
            'stroke="#9a3412" stroke-dasharray="6 4"',
        )
    )
    coords = " ".join(f"{x(p['samples']):.2f},{y(p['estimate']):.2f}" for p in data)
    parts.append(f'<polyline points="{coords}" {estimate_style} fill="none"/>')
    for point in data:
        column = x(point["samples"])
        upper, lower = y(point["upper"]), y(point["lower"])
        parts.extend(
            (
                line(column, upper, column, lower, estimate_style),
                line(column - 5, upper, column + 5, upper, estimate_style),
                line(column - 5, lower, column + 5, lower, estimate_style),
                (
                    f'<circle cx="{column:.2f}" cy="{y(point["estimate"]):.2f}" r="4" fill="#0e7490">'
                    f"<title>{point['transmitted']}/{point['samples']} · "
                    f"{point['estimate']:.9f} [{point['lower']:.9f}, {point['upper']:.9f}]</title></circle>"
                ),
                f'<text x="{column:.2f}" y="256" text-anchor="middle">{point["samples"]:,}</text>',
            )
        )
    parts.extend(
        (
            '<text x="370" y="280" text-anchor="middle">Cumulative photons (log scale)</text>',
            '<text x="22" y="159" text-anchor="middle" transform="rotate(-90 22 159)">Transmitted fraction</text>',
            '<text x="85" y="310" fill="#0e7490">Estimate and pointwise 95% Wilson interval</text>',
            f'<text x="417" y="310" fill="#9a3412">Analytical reference {reference:.6f}</text>',
            "</g></svg>",
        )
    )
    return "".join(parts)


def export_slab(receipt, format_name):
    result = slab_result(receipt)
    if format_name == "json":
        return json.dumps(result, indent=2) + "\n", "application/json"
    if format_name == "svg":
        return slab_plot(result), "image/svg+xml"
    if format_name != "csv":
        raise ValueError("Unknown export format")
    output = io.StringIO(newline="")
    metadata = {
        "attempt_id": result["attempt_id"],
        "evidence_source": result["evidence_source"],
        "fixture": result["fixture"]["id"],
        "fixture_sha256": result["fixture_sha256"],
        "counts_sha256": result["counts_sha256"],
        "seed": result["fixture"]["seed"],
        "reference": result["reference"]["value"],
        "reference_source": result["reference"]["evidence_source"],
        "interval_method": result["interval"]["method"],
        "confidence": result["interval"]["confidence"],
        "validation_passed": result["validation"]["passed"],
        "absolute_error_limit": result["validation"]["absolute_error_limit"],
    }
    writer = csv.DictWriter(output, fieldnames=[*metadata, *result["convergence"][0]])
    writer.writeheader()
    writer.writerows({**metadata, **point} for point in result["convergence"])
    return output.getvalue(), "text/csv"
