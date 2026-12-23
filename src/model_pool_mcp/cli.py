import argparse
import json
import os
import sys
from pathlib import Path

from .contracts import PoolError, Request
from .provision import install_many, plan_install, verify_artifacts
from .router import configure_metrics
from .service import discover, execute, execution_slot


def main():
    configure_metrics()
    parser = argparse.ArgumentParser(prog="model-pool")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Local run/file only: show worker logs and traceback on stderr; may contain private content",
    )
    parser.add_argument(
        "--home",
        help="Existing selected model-store directory; alternatively MODEL_POOL_HOME",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    daily = sub.add_parser("ask", help="Ask a local question in Portuguese or English")
    daily.add_argument("instruction")
    source = daily.add_mutually_exclusive_group()
    source.add_argument("--file", type=Path, action="append")
    source.add_argument("--file-ref", action="append")
    daily.add_argument("--policy", type=json.loads, default={})
    daily.add_argument("--preview", action="store_true")
    daily.add_argument(
        "--inputs", action="store_true", help="Read typed Inputs JSON from stdin"
    )
    mode = daily.add_mutually_exclusive_group()
    mode.add_argument("--json", "--structured", action="store_true")
    mode.add_argument("--diagnostic", action="store_true")
    from .source_cli import add_source_questions

    add_source_questions(sub)
    grant = sub.add_parser("grant")
    grant.add_argument("file", type=Path)
    grant.add_argument("--ttl", type=int, default=300)
    sub.add_parser("revoke").add_argument("file_ref")
    sub.add_parser("status", aliases=["capabilities"])
    sub.add_parser(
        "preview", help="Plan a structured request from stdin without inference"
    )
    sub.add_parser("freeze", help="Approve a local reproducible profile")
    sub.add_parser(
        "doctor",
        help="Report local dependency versions without loading or downloading models",
    )
    admin = sub.add_parser(
        "install", help="Explicitly download approved catalog artifacts"
    )
    admin.add_argument("models", nargs="+", help="Catalog ID(s), or core")
    admin.add_argument("--revision", help="Full commit SHA, only for one model")
    plan = sub.add_parser(
        "plan", help="Resolve sizes and check storage before downloading weights"
    )
    plan.add_argument("models", nargs="+")
    file = sub.add_parser(
        "file", help="Send an explicitly selected local file to a capability"
    )
    file.add_argument(
        "capability",
        choices=[
            "analyze_document",
            "ocr",
            "transcribe",
            "embed_image",
            "detect_objects",
            "analyze_video",
            "read_page",
        ],
    )
    file.add_argument("path")
    file.add_argument("--page", type=int, default=1)
    file.add_argument("--query")
    file.add_argument("--seconds", type=int, default=180)
    file.add_argument(
        "--language", choices=["pt", "en", "multilingual"], default="multilingual"
    )
    verify = sub.add_parser(
        "verify", help="Verify installed artifact SHA-256 against local manifest"
    )
    verify.add_argument("model")
    sub.add_parser(
        "run", aliases=["analyze"], help="Read a structured JSON request from stdin"
    )
    bench = sub.add_parser(
        "benchmark",
        help="Repeat a JSON request from stdin and report observed worker metrics",
    )
    bench.add_argument("--repeat", type=int, default=3)
    evidence = sub.add_parser(
        "qualification",
        help="Inspect a sealed experiment or compare control/candidate pairs offline",
    )
    evidence.add_argument("records", type=Path, nargs="+")
    comparison = evidence.add_mutually_exclusive_group()
    comparison.add_argument(
        "--select",
        metavar="LIMITS",
        help="Compare offline costs across origins. JSON with score_limit, minimum_coverage and optional max_p95_ms, max_peak_mib",
    )
    comparison.add_argument(
        "--stress",
        metavar="LIMITS",
        help="Apply --select limits to evaluations and paired diagnostic partitions. Rank by evaluation cost only",
    )
    comparison.add_argument(
        "--transfer",
        metavar="LIMITS",
        help="Require a stable --stress choice when each origin is withheld in turn. At least three origins",
    )
    comparison.add_argument(
        "--tradeoff",
        metavar="LIMITS",
        help="Compare paired offline results against the fastest eligible option. Add mean_loss_metric and ms_per_loss_unit to --stress limits",
    )
    comparison.add_argument(
        "--marginal",
        type=int,
        metavar="ERROR_COST",
        help="Compare control and candidate with omission cost 1. Optional third record holds paired outcome counts",
    )
    comparison.add_argument(
        "--error-cost-range",
        metavar="CANDIDATE",
        help="Compute integer error costs where the named option matches or beats every control in every origin, with omission cost 1",
    )
    comparison.add_argument(
        "--escalation",
        type=int,
        metavar="ERROR_COST",
        help="Replay selective review offline using two experiments and a paired receipt",
    )
    comparison.add_argument(
        "--open-set",
        type=int,
        metavar="ERROR_COST",
        help="Measure pooled precision from supported loss and unsupported false rate records, in that order",
    )
    comparison.add_argument(
        "--review",
        metavar="LIMITS",
        help="Compare supported/outside pairs offline. JSON with error_cost, minimum_coverage and optional max_p95_ms, max_peak_mib",
    )
    sub.add_parser("serve")
    inference = sub.add_parser("serve-inference", help="Start the optional loopback inference API")
    inference.add_argument("--config", type=Path, required=True)
    inference.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.debug and args.command not in ("run", "file"):
        parser.error("--debug is only available for local run/file commands")
    try:
        if args.home:
            home = Path(args.home).expanduser().resolve()
            if not home.is_dir():
                raise PoolError(
                    "invalid_storage",
                    "Create the chosen directory on the mounted SSD first",
                )
            os.environ["MODEL_POOL_HOME"] = str(home)
        if args.command == "ask-sources":
            from .source_cli import run_source_question

            return run_source_question(args)
        if args.command == "ask":
            from .contracts import AskRequest
            from .daily import ask

            mode = (
                "diagnostic"
                if args.diagnostic
                else "structured"
                if args.json
                else "normal"
            )
            req = AskRequest(
                instruction=args.instruction,
                file_refs=args.file_ref or [],
                policy=args.policy,
                preview=args.preview,
                presentation=mode,
                inputs=json.loads(sys.stdin.read(24 * 1024**2)) if args.inputs else {},
            )
            response = ask(req, path=args.file)
            if mode == "normal" and not args.preview:
                print(response["answer"])
            else:
                print(json.dumps(response, ensure_ascii=False, indent=2))
            return 0 if response["status"] in ("ok", "preview") else 2
        if args.command == "grant":
            from .references import grant

            response = grant(args.file, args.ttl)
        elif args.command == "revoke":
            from .references import revoke

            response = revoke(args.file_ref)
        elif args.command == "freeze":
            from .policy import freeze

            with execution_slot():
                response = freeze()
        elif args.command in ("status", "capabilities"):
            response = discover()
        elif args.command == "serve-inference":
            if not 1 <= args.port <= 65535:
                parser.error("--port must be between 1 and 65535")
            try:
                from .inference_api import serve as serve_inference
            except ImportError:
                raise PoolError("dependency_missing", "Install the project's inference extra") from None
            serve_inference(args.config, args.port)
            return 0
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
            from .daily import dispatch

            response = dispatch(
                Request(
                    capabilities=[args.capability],
                    language=args.language,
                    inputs={
                        "query": args.query,
                        "page": args.page,
                        "video_seconds": args.seconds,
                    },
                ),
                path=Path(args.path),
                diagnostics=args.debug,
            )
        elif args.command == "verify":
            with execution_slot():
                response = verify_artifacts(args.model)
        elif args.command == "qualification":
            from .qualification import report

            if args.error_cost_range is not None:
                from .marginal import error_cost_range
                from .qualification import read_record

                response = error_cost_range(
                    (read_record(path) for path in args.records), args.error_cost_range
                )
            elif args.escalation is not None:
                from .marginal import marginal_report

                response = marginal_report(args.records, args.escalation, replay=True)
            elif args.marginal is not None:
                from .marginal import marginal_report

                response = marginal_report(args.records, args.marginal)
            elif args.open_set is not None:
                from .open_set import open_set_report

                response = open_set_report(args.records, args.open_set)
            elif args.review is not None:
                from .review_selection import review_report

                response = review_report(args.records, json.loads(args.review))
            elif args.tradeoff is not None:
                from .tradeoff import tradeoff_report

                response = tradeoff_report(args.records, json.loads(args.tradeoff))
            elif args.transfer is not None:
                response = report(
                    args.records, selection=json.loads(args.transfer), transfer=True
                )
            elif args.stress is not None:
                response = report(
                    args.records, selection=json.loads(args.stress), stress=True
                )
            elif args.select is None:
                response = report(args.records)
            else:
                limits = json.loads(args.select)
                if not isinstance(limits, dict):
                    raise ValueError("Expected selection limits")
                response = report(args.records, selection=limits)
        elif args.command == "benchmark":
            from .benchmark import benchmark

            if not 1 <= args.repeat <= 30:
                parser.error("--repeat must be between 1 and 30")
            response = benchmark(
                Request.model_validate_json(sys.stdin.read(24 * 1024**2)), args.repeat
            )
        elif args.command in ("run", "analyze", "preview"):
            req = Request.model_validate_json(sys.stdin.read(24 * 1024**2))
            if args.command == "preview":
                req.preview = True
            response = execute(req, diagnostics=args.debug)
        else:
            from .server import main as serve

            serve()
            return 0
        print(json.dumps(response, indent=2, ensure_ascii=False))
        return 1 if response.get("status") in ("error", "abstain") else 0
    except (PoolError, ValueError, OSError) as exc:
        if args.command in ("grant", "ask", "ask-sources", "revoke"):
            print(getattr(exc, "code", "invalid_request"), file=sys.stderr)
            return 1
        print(
            json.dumps(
                {
                    "error": getattr(exc, "code", "invalid_request"),
                    "message": str(exc)
                    if isinstance(exc, PoolError)
                    else "Invalid request",
                }
            ),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
