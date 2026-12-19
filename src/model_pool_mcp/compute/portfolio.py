"""Read-only portfolio export and aggregation of simulated task results."""

import csv
import io


def export_portfolio_csv(study):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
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
                    )
                )
    return output.getvalue()
