import argparse
import json
import sys
from .catalog import catalog
from .contracts import PoolError, Request
from .provision import install, verify_artifacts
from .service import discover, execute, execution_slot

def main():
    parser = argparse.ArgumentParser(prog="model-pool")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    admin = sub.add_parser("install", help="Explicitly download approved catalog artifacts")
    admin.add_argument("models", nargs="+", help="Catalog ID(s), or core")
    admin.add_argument("--revision", help="Full commit SHA, only for one model")
    verify = sub.add_parser("verify", help="Verify installed artifact SHA-256 against local manifest")
    verify.add_argument("model")
    sub.add_parser("run", help="Read a structured JSON request from stdin")
    bench = sub.add_parser("benchmark", help="Repeat a JSON request from stdin and report observed worker metrics")
    bench.add_argument("--repeat", type=int, default=3)
    sub.add_parser("serve")
    args = parser.parse_args()
    try:
        if args.command == "status":
            response = discover()
        elif args.command == "install":
            ids = [m["id"] for m in catalog() if m["installable"]] if args.models == ["core"] else args.models
            if args.revision and len(ids) != 1:
                parser.error("--revision requires one model")
            with execution_slot():
                response = {model_id: install(model_id, args.revision) for model_id in ids}
        elif args.command == "verify":
            with execution_slot():
                response = verify_artifacts(args.model)
        elif args.command == "benchmark":
            from .benchmark import benchmark
            if not 1 <= args.repeat <= 30:
                parser.error("--repeat must be between 1 and 30")
            response = benchmark(Request.model_validate_json(sys.stdin.read(1000000)), args.repeat)
        elif args.command == "run":
            response = execute(Request.model_validate_json(sys.stdin.read(1000000)))
        else:
            from .server import main as serve
            serve()
            return 0
        print(json.dumps(response, indent=2, ensure_ascii=False))
        return 1 if response.get("status") == "error" else 0
    except (PoolError, ValueError) as exc:
        print(json.dumps({"error": getattr(exc, "code", "invalid_request"), "message": str(exc)}), file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
