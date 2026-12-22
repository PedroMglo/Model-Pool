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
    file.add_argument("capability",choices=["analyze_document","ocr","transcribe","embed_image","detect_objects","analyze_video","read_page"])
    file.add_argument("path")
    file.add_argument("--page",type=int,default=1)
    file.add_argument("--query")
    file.add_argument("--seconds",type=int,default=180)
    file.add_argument("--language",choices=["pt","en","multilingual"],default="multilingual")
    verify = sub.add_parser("verify", help="Verify installed artifact SHA-256 against local manifest")
    verify.add_argument("model")
    sub.add_parser("run", help="Read a structured JSON request from stdin")
    bench = sub.add_parser("benchmark", help="Repeat a JSON request from stdin and report observed worker metrics")
    bench.add_argument("--repeat", type=int, default=3)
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
            if args.capability=="read_page":
                from .service import page_file
                response=page_file(path,args.page,args.language,args.debug)
                print(json.dumps(response,ensure_ascii=False))
                return 0
            if args.capability=="analyze_video":
                from .service import video_file
                response=video_file(path,args.language,args.query,args.seconds,args.debug)
                print(json.dumps(response,ensure_ascii=False))
                return 0
            if path.stat().st_size > 16*1024**2:
                raise PoolError("invalid_input","File exceeds 16 MiB")
            response = execute(Request(capabilities=[args.capability],language=args.language,
                inputs={"query":args.query,"file_b64":base64.b64encode(path.read_bytes()).decode(),"file_type":path.suffix.lower().lstrip(".")}), diagnostics=args.debug)
        elif args.command == "verify":
            with execution_slot():
                response = verify_artifacts(args.model)
        elif args.command == "benchmark":
            from .benchmark import benchmark
            if not 1 <= args.repeat <= 30:
                parser.error("--repeat must be between 1 and 30")
            response = benchmark(Request.model_validate_json(sys.stdin.read(24*1024**2)), args.repeat)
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
