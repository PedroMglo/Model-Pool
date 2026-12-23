"""Replay the fixed source-routing corpus through the real OpenCode CLI.

The launchers must share the stdio MCP grant namespace. Use a disposable
OpenCode project with a local-only provider, or pass an isolated launcher.
The report stores final text with opaque grants redacted.
"""

import argparse
import hashlib
import json
import re
import subprocess
import time
from pathlib import Path


def run(command, *args):
    return subprocess.run(
        [*command, *map(str, args)], capture_output=True, text=True, timeout=100
    )


def auto_pass(row):
    case = row["expected"]
    routes = [event for event in row["metrics"] if "mode" in event]
    answer = row["answer"]
    if row["exit"] or row["errors"]:
        return False
    if routes and (
        routes[-1]["mode"] != case["route"]
        or any(event.get("outcome") != "ok" for event in routes)
    ):
        return False
    if case.get("files"):
        # The MCP server prefix is configurable. The native tool suffix is stable.
        tools = row["tools"]
        if not (
            len(tools) == 1
            and isinstance(tools[0][0], str)
            and tools[0][0].endswith("_ask_sources_v1")
            and tools[0][1] == "completed"
        ):
            return False
    if "status" not in case:
        return case["value"] in row["text"]
    if not isinstance(answer, dict) or answer.get("status") != case["status"]:
        return False
    if "value" in case:
        return answer.get("value") == case["value"] and row["citation_verified"]
    if "in_excerpt" in case:
        return row["citation_verified"] and any(
            case["in_excerpt"] in citation["quote"] for citation in answer["citations"]
        )
    return "value" not in answer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cases", type=Path, default=Path(__file__).parent / "fixtures/auto-routing"
    )
    parser.add_argument("--model", default="model-pool")
    parser.add_argument("--alias", nargs="+", default=["auto", "local-chat"])
    parser.add_argument(
        "--launcher",
        nargs="+",
        default=["opencode", "--standalone", "run", "--format", "json", "--archived"],
    )
    parser.add_argument("--grant-launcher", nargs="+", default=["model-pool"])
    parser.add_argument("--grant-root", type=Path)
    parser.add_argument("--case", action="append")
    parser.add_argument("--metrics-log", type=Path)
    args = parser.parse_args()
    cases = json.loads((args.cases / "cases.json").read_text())
    refs = {}
    failed = []
    try:
        for index, case in enumerate(cases):
            if args.case and case["id"] not in args.case:
                continue
            files = case.get("files", [])
            for file in files:
                if file not in refs:
                    opened = run(
                        args.grant_launcher,
                        "grant",
                        (args.grant_root or args.cases.absolute()) / file,
                        "--ttl",
                        1200,
                    )
                    opened.check_returncode()
                    refs[file] = json.loads(opened.stdout)["file_ref"]
            question = (
                case.get("question") or f'What is the exact value of "{case["field"]}"?'
            )
            prompt = (
                f"Sources {' '.join(refs[file] for file in files)}: {question}"
                if files
                else question
            )
            aliases = args.alias if index % 2 == 0 else args.alias[::-1]
            for alias in aliases:
                before = args.metrics_log.stat().st_size if args.metrics_log else 0
                start = time.monotonic()
                result = run(args.launcher, "--model", f"{args.model}/{alias}", prompt)
                seconds = time.monotonic() - start
                events = [
                    json.loads(line)
                    for line in result.stdout.splitlines()
                    if line.startswith("{")
                ]
                text = "".join(
                    entry["part"]["text"] for entry in events if entry["type"] == "text"
                )
                text = re.sub(r"local:[0-9a-f]{64}", "[grant]", text)
                tools = [
                    [
                        entry["part"].get("tool"),
                        entry["part"].get("state", {}).get("status"),
                    ]
                    for entry in events
                    if entry["type"] == "tool_use"
                ]
                try:
                    answer = json.loads(text)
                except (ValueError, RecursionError):
                    answer = None
                errors = [
                    entry.get("error", {}).get("message")
                    for entry in events
                    if entry["type"] == "error"
                ]
                metrics = []
                if args.metrics_log:
                    with args.metrics_log.open() as stream:
                        stream.seek(before)
                        for line in stream:
                            if line.startswith(
                                ("model_pool.routing ", "model_pool.runtime ")
                            ):
                                item = dict(
                                    re.findall(
                                        r"(mode|reason|outcome|route_ms|resident|resident_ram_mib|provider|rss_kib|worker_peak_rss_kib)=([^ ]+)",
                                        line.rstrip(),
                                    )
                                )
                                metrics.append(item)
                cited = False
                if (
                    isinstance(answer, dict)
                    and isinstance(answer.get("citations"), list)
                    and files
                ):
                    cited = bool(answer["citations"])
                    for citation in answer["citations"]:
                        try:
                            file = (
                                args.cases
                                / files[
                                    int(citation["source"].removeprefix("source-")) - 1
                                ]
                            )
                            data = file.read_bytes()
                            quote = data.decode("utf-8-sig")[
                                citation["start"] : citation["end"]
                            ]
                            cited &= (
                                quote == citation["quote"]
                                and hashlib.sha256(data).hexdigest()
                                == citation["revision"]
                            )
                        except (KeyError, ValueError, IndexError, TypeError):
                            cited = False
                row = {
                    "id": case["id"],
                    "alias": alias,
                    "expected": case,
                    "seconds": round(seconds, 3),
                    "exit": result.returncode,
                    "errors": errors,
                    "text": text,
                    "answer": answer,
                    "tools": tools,
                    "citation_verified": cited,
                    "metrics": metrics,
                }
                if alias.split("#", 1)[0] == "auto":
                    row["passed"] = auto_pass(row)
                    if not row["passed"]:
                        failed.append(case["id"])
                print(json.dumps(row, ensure_ascii=False), flush=True)
    finally:
        for ref in refs.values():
            run(args.grant_launcher, "revoke", ref).check_returncode()
    if failed:
        parser.exit(1, f"Auto cases failed: {', '.join(failed)}\n")


if __name__ == "__main__":
    main()
