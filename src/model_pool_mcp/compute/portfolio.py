"""Read-only portfolio export and aggregation of simulated task results."""

import csv
import io


def export_portfolio_csv(study):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    phases = ("queue", "setup", "transfer", "compute", "validation", "cleanup")
    writer.writerow(
        (
            "study",
            "trace",
            "strategy",
            "task",
            "status",
            "resource",
            "arrival_ms",
            "start_ms",
            "result_ms",
            "evidence",
            "lease_reason",
            *(phase + "_estimate_ms" for phase in phases),
        )
    )
    for trace, case in study["traces"].items():
        for strategy, result in case["strategies"].items():
            for task_id, row in result["tasks"].items():
                writer.writerow(
                    (
                        study.get("study_id"),
                        trace,
                        strategy,
                        task_id,
                        row["status"],
                        row.get("resource"),
                        row["arrival_ms"],
                        row.get("started_ms"),
                        row.get("result_ms"),
                        row.get("evidence_source", "unavailable"),
                        row.get("lease_reason"),
                        *(row.get("phases_ms", {}).get(phase) for phase in phases),
                    )
                )
    return output.getvalue()
