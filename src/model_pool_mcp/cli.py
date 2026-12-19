import argparse
import json
import sys
import os
import base64
from pathlib import Path
from .contracts import PoolError, Request
from .provision import install_many, plan_install, verify_artifacts
from .service import discover, execute, execution_slot

def main():
    parser = argparse.ArgumentParser(prog="model-pool")
    parser.add_argument("--debug", action="store_true", help="Local run/file only: show worker logs and traceback on stderr; may contain private content")
    parser.add_argument("--home",help="Existing selected model-store directory; alternatively MODEL_POOL_HOME")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("doctor", help="Report local dependency versions without loading or downloading models")
    admin = sub.add_parser("install", help="Explicitly download approved catalog artifacts")
    admin.add_argument("models", nargs="+", help="Catalog ID(s), or core")
    admin.add_argument("--revision", help="Full commit SHA, only for one model")
    plan = sub.add_parser("plan", help="Resolve sizes and check storage before downloading weights")
    plan.add_argument("models", nargs="+")
    file = sub.add_parser("file",help="Send an explicitly selected local file to a capability")
    file.add_argument("capability",choices=["analyze_document","ocr","transcribe"])
    file.add_argument("path")
    file.add_argument("--language",choices=["pt","en","multilingual"],default="multilingual")
    verify = sub.add_parser("verify", help="Verify installed artifact SHA-256 against local manifest")
    verify.add_argument("model")
    sub.add_parser("run", help="Read a structured JSON request from stdin")
    bench = sub.add_parser("benchmark", help="Repeat a JSON request from stdin and report observed worker metrics")
    bench.add_argument("--repeat", type=int, default=3)
    report = sub.add_parser("compute-report", help="Read private compute receipts and usage")
    for option in ("start", "end", "source", "provider", "account", "resource", "hardware", "capability",
                   "implementation", "workload", "outcome", "request", "job", "attempt", "limit", "offset"):
        report.add_argument("--" + option)
    dashboard = sub.add_parser("compute-dashboard", help="Serve the read-only dashboard on loopback")
    dashboard.add_argument("--port", type=int, default=8890)
    reconcile = sub.add_parser("compute-reconcile", help="Inspect or reconcile an external pilot")
    reconcile.add_argument("--attempt", required=True)
    reconcile.add_argument("--account", help="Recorded account alias for an authenticated provider check")
    reconcile.add_argument("--colab-quota-project")
    reconcile.add_argument("--release", action="store_true", help="Release an exact owned resource")
    billing = sub.add_parser("compute-confirm-billing", help="Record operator-verified Modal billing")
    billing.add_argument("--attempt", required=True)
    billing.add_argument("--usage-usd-cents", required=True, type=int)
    billing.add_argument("--observed-at", required=True, help="Billing observation timestamp with timezone")
    sub.add_parser("serve")
    args = parser.parse_args()
    if args.debug and args.command not in ("run", "file"):
        parser.error("--debug is only available for local run/file commands")
    try:
        if args.home:
            home = Path(args.home).expanduser().resolve()
            if not home.is_dir():
                raise PoolError("invalid_storage", "Create the chosen directory on the mounted SSD first")
            os.environ["MODEL_POOL_HOME"] = str(home)
        if args.command == "status":
            response = discover()
        elif args.command == "doctor":
            from .diagnostics import doctor
            response = doctor()
        elif args.command == "install":
            with execution_slot():
                response = install_many(args.models, args.revision)
        elif args.command == "plan":
            with execution_slot():
                response = plan_install(args.models)
                response["status"] = response["storage"]["status"]
        elif args.command == "file":
            path = Path(args.path)
            if path.stat().st_size > 16*1024**2:
                raise PoolError("invalid_input","File exceeds 16 MiB")
            response = execute(Request(capabilities=[args.capability],language=args.language,
                inputs={"file_b64":base64.b64encode(path.read_bytes()).decode(),"file_type":path.suffix.lower().lstrip(".")}), diagnostics=args.debug)
        elif args.command == "verify":
            with execution_slot():
                response = verify_artifacts(args.model)
        elif args.command == "benchmark":
            from .benchmark import benchmark
            if not 1 <= args.repeat <= 30:
                parser.error("--repeat must be between 1 and 30")
            response = benchmark(Request.model_validate_json(sys.stdin.read(24*1024**2)), args.repeat)
        elif args.command in ("compute-reconcile", "compute-confirm-billing"):
            from datetime import datetime
            from sqlite3 import Error as SQLiteError
            from .catalog import root
            from .compute.ledger import Ledger
            from .compute.recovery import inspect
            ledger = Ledger(root())
            try:
                response = inspect(ledger, args.attempt)
                if args.command == "compute-confirm-billing":
                    from .compute.credits import confirm_billing
                    from .compute.lifecycle import external_slot
                    observed = datetime.fromisoformat(args.observed_at)
                    if observed.utcoffset() is None or args.usage_usd_cents < 0:
                        raise ValueError("Provide a timezone-aware observation and non-negative USD cents")
                    with external_slot(ledger):
                        receipt, _ = ledger.attempt(args.attempt)
                        response = confirm_billing(
                            ledger, receipt, args.usage_usd_cents, observed,
                        ).model_dump(mode="json")
                elif args.account:
                    import asyncio
                    from .compute.recovery import connected_reconcile
                    async def check_provider():
                        async with asyncio.timeout(110):
                            return await connected_reconcile(
                                ledger, args.attempt, args.account, release=args.release,
                                quota_project=args.colab_quota_project,
                            )
                    try:
                        response = asyncio.run(check_provider())
                    except Exception as error:
                        # Provider SDK errors can include private handles or credentials.
                        raise PoolError("compute_recovery_failed",
                                        f"Provider check failed ({type(error).__name__})") from None
                elif args.release or args.colab_quota_project:
                    raise ValueError("Select the recorded account alias for a provider check")
                if args.command == "compute-reconcile" and args.release:
                    if response["resource_status"] not in ("confirmed", "unassigned"):
                        response["status"] = "error"
            except SQLiteError as error:
                raise PoolError("compute_storage_unavailable", "Could not access the compute ledger") from error
        elif args.command in ("compute-report", "compute-dashboard"):
            from .catalog import root
            from .compute.ledger import Ledger
            ledger = Ledger(root())
            if args.command == "compute-report":
                from sqlite3 import Error as SQLiteError
                from .compute.reports import report
                filters = {name: value for name, value in vars(args).items()
                           if name not in ("command", "home", "debug") and value is not None}
                try:
                    response = report(ledger, filters)
                except SQLiteError as exc:
                    raise PoolError("compute_storage_unavailable", "Could not read the compute receipts") from exc
            else:
                from .compute.dashboard import make_server
                if not 0 <= args.port <= 65535:
                    parser.error("--port must be between 0 and 65535")
                with make_server(ledger, args.port) as http:
                    print(f"Model Pool dashboard: http://127.0.0.1:{http.server_port}", file=sys.stderr, flush=True)
                    try:
                        http.serve_forever()
                    except KeyboardInterrupt:
                        pass
                return 0
        elif args.command == "run":
            response = execute(Request.model_validate_json(sys.stdin.read(24*1024**2)), diagnostics=args.debug)
        else:
            from .server import main as serve
            serve()
            return 0
        print(json.dumps(response, indent=2, ensure_ascii=False))
        return 1 if response.get("status") == "error" else 0
    except (PoolError, ValueError, OSError) as exc:
        print(json.dumps({"error": getattr(exc, "code", "invalid_request"), "message": str(exc)}), file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
