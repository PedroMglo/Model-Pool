"""Compare the fixed T4 fixture on local CPU and supervised Colab and Modal pilots."""

import argparse
import asyncio
import json
import os
import statistics
import subprocess
import sys
from datetime import timedelta
from time import perf_counter

from model_pool_mcp.catalog import root
from model_pool_mcp.compute.contracts import utcnow
from model_pool_mcp.compute.ledger import Ledger
from model_pool_mcp.compute.phases import phases
from scripts.t4_pilot_fixture import SIZES, fixture_source

CPU = "local-cpu"
PROVIDERS = (CPU, "google-colab", "modal")
SEED = 18


def local_sample(size):
    code = fixture_source(size, cpu=True)
    env = {
        **os.environ,
        "CUDA_VISIBLE_DEVICES": "",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
    }
    start = perf_counter()
    try:
        # The local process uses the synthetic fixture and exits before delivery.
        with subprocess.Popen(
            [sys.executable, "-c", code],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as process:
            launched = perf_counter()
            try:
                stdout, _ = process.communicate(timeout=90)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                raise
            if process.returncode:
                raise subprocess.CalledProcessError(
                    process.returncode, "synthetic fixture"
                )
        report = json.loads(stdout)
        (row,) = report["results"]
        return {
            "outcome": "completed",
            "engine_version": report["pytorch"],
            "held_out_accuracy": row["held_out_accuracy"],
            "prediction_digest": row["prediction_digest"],
            "data_digest": row["data_digest"],
            "phases": {
                "queue_ms": 0.0,
                "allocation_observation_ms": (launched - start) * 1000,
                "preparation_ms": row["setup_wall_seconds"] * 1000,
                "transfer_ms": row["transfer_wall_seconds"] * 1000,
                "computation_ms": row["computation_wall_seconds"] * 1000,
                "release_observation_ms": None,
                "request_to_release_ms": (perf_counter() - start) * 1000,
            },
        }
    except (subprocess.SubprocessError, ValueError, KeyError) as error:
        return {"outcome": "incomplete", "reason": type(error).__name__}


def provider_sample(receipt):
    measured = receipt.notebook_measurement
    chosen = receipt.target or (
        receipt.decision.selection.target if receipt.decision else None
    )
    return {
        "account": chosen.account_ref if chosen else None,
        "hardware": chosen.hardware if chosen else None,
        "outcome": receipt.outcome or receipt.state,
        "release_status": receipt.release_status,
        "reason": receipt.error_code,
        "engine_version": measured.engine_version if measured else None,
        "held_out_accuracy": measured.held_out_accuracy if measured else None,
        "prediction_digest": measured.prediction_digest if measured else None,
        "data_digest": measured.data_digest if measured else None,
        "phases": phases(receipt),
    }


def comparison(samples, expected):
    def correct(row):
        return (
            row["outcome"] == "completed"
            and row.get("held_out_accuracy", 0) >= 0.90
            and row.get("release_status", "confirmed") == "confirmed"
            and row["phases"]["request_to_release_ms"] is not None
        )

    cpu = [row for row in samples[CPU] if correct(row)]
    cpu_signatures = {(row["data_digest"], row["prediction_digest"]) for row in cpu}
    results = {}
    for provider, rows in samples.items():
        comparable = []
        for row in rows:
            signature = (row.get("data_digest"), row.get("prediction_digest"))
            row["parity"] = (
                len(cpu_signatures) == 1 and signature in cpu_signatures
                if correct(row)
                else None
            )
            if row["parity"]:
                comparable.append(row)
        durations = [row["phases"]["request_to_release_ms"] for row in comparable]
        computation = [row["phases"]["computation_ms"] for row in comparable]
        results[provider] = {
            "requested_samples": expected,
            "observed_samples": len(rows),
            "missing_samples": max(0, expected - len(rows)),
            "comparable_samples": len(comparable),
            "median_end_to_end_ms": statistics.median(durations) if durations else None,
            "median_computation_ms": statistics.median(computation)
            if computation
            else None,
            "p95_end_to_end_ms": statistics.quantiles(
                durations, n=20, method="inclusive"
            )[-1]
            if len(durations) >= 20
            and len(
                {
                    (row["engine_version"], row.get("account"), row.get("hardware"))
                    for row in comparable
                }
            )
            == 1
            else None,
            "samples": rows,
        }
    for provider in PROVIDERS[1:]:
        baseline, remote = results[CPU], results[provider]
        local_ms, remote_ms = (
            baseline["median_end_to_end_ms"],
            remote["median_end_to_end_ms"],
        )
        local_compute, remote_compute = (
            baseline["median_computation_ms"],
            remote["median_computation_ms"],
        )
        remote["median_end_to_end_gain_ms"] = (
            local_ms - remote_ms if remote_ms is not None else None
        )
        remote["median_computation_gain_ms"] = (
            local_compute - remote_compute if remote_compute is not None else None
        )
        baseline_p95, remote_p95 = (
            baseline["p95_end_to_end_ms"],
            remote["p95_end_to_end_ms"],
        )
        remote["p95_gain_fraction"] = (
            (baseline_p95 - remote_p95) / baseline_p95
            if baseline_p95 and remote_p95 is not None
            else None
        )
        remote["clears_p95_gain_threshold"] = (
            remote["p95_gain_fraction"] >= 0.20
            if remote["p95_gain_fraction"] is not None
            else None
        )
    return results


async def run_live(provider, size, ledger, args):
    if provider == "modal":
        import modal

        from scripts.modal_t4_pilot import run

        return await run(
            modal, ledger, args.account, size=size, workspace=args.modal_workspace
        )
    from model_pool_mcp.compute import provider_mcp
    from model_pool_mcp.compute.recovery import colab_credential_scope
    from scripts.colab_t4_pilot import run

    token = os.environ.get(provider_mcp.TOKEN_ENV[provider], "")
    project = args.colab_billing_disabled_project
    if not token or not token.isascii() or any(char.isspace() for char in token):
        raise ValueError("An existing official Colab token is required")
    if not project or not provider_mcp.GOOGLE_PROJECT.fullmatch(project):
        raise ValueError("Select the approved billing-disabled Colab project")
    headers = {"Authorization": f"Bearer {token}", "x-goog-user-project": project}
    async with provider_mcp._session(provider, headers=headers, timeout=105) as session:
        return await run(
            session,
            ledger,
            args.account,
            size=size,
            credential_scope=colab_credential_scope(project, token),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--live", choices=PROVIDERS[1:])
    parser.add_argument("--account", help="Approved private account alias")
    parser.add_argument("--colab-billing-disabled-project")
    parser.add_argument("--modal-workspace")
    args = parser.parse_args()
    if not 1 <= args.repeat <= 30:
        parser.error("Choose between 1 and 30 samples per size")
    if args.live and not args.account:
        parser.error("An explicit account alias is required for a live pilot")
    if args.live == "modal" and not args.modal_workspace:
        parser.error(
            "Select the approved Modal workspace for the recorded billing evidence"
        )
    ledger = Ledger(root())
    data = {"fixture_seed": SEED, "precision": "fp32", "sizes": {}}
    now = utcnow()
    live_stopped = False
    for size, (train, test) in SIZES.items():
        rows = {provider: [] for provider in PROVIDERS}
        rows[CPU] = [local_sample(size) for _ in range(args.repeat)]
        if args.live and not live_stopped:
            baseline = comparison(rows, args.repeat)[CPU]
            live_stopped = baseline["comparable_samples"] != args.repeat
        if args.live and not live_stopped:
            for _ in range(args.repeat):
                try:
                    receipt = asyncio.run(run_live(args.live, size, ledger, args))
                except Exception as error:  # noqa: BLE001 - retain attempts without exposing provider payloads
                    rows[args.live].append(
                        {
                            "outcome": "refused"
                            if isinstance(error, ValueError)
                            else "incomplete",
                            "reason": type(error).__name__,
                        }
                    )
                    live_stopped = True
                    break
                rows[args.live].append(provider_sample(receipt))
                live = comparison(rows, args.repeat)[args.live]
                if live["comparable_samples"] != len(rows[args.live]):
                    live_stopped = True
                    break
        for provider in PROVIDERS[1:]:
            if provider == args.live:
                continue
            receipts, truncated = ledger.read(
                now - timedelta(days=30),
                now,
                {
                    "provider": provider,
                    "workload": "t4-benchmark-" + size,
                    **({"account": args.account} if args.account else {}),
                },
            )
            if truncated:
                parser.error(
                    "The benchmark ledger selection exceeds the receipt window"
                )
            rows[provider].extend(provider_sample(receipt) for receipt in receipts)
        data["sizes"][size] = {
            "training_samples": train,
            "held_out_samples": test,
            "providers": comparison(rows, args.repeat),
        }
    print(json.dumps(data, indent=2))
    return int(
        live_stopped or any(
            row["providers"][CPU]["comparable_samples"] != args.repeat
            for row in data["sizes"].values()
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
