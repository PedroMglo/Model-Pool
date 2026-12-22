"""Private acceptance. Only aggregate counters leave this process."""

import base64
import collections
import json
import sys
import time
from pathlib import Path

from model_pool_mcp.contracts import PoolError, Request
from model_pool_mcp.service import execute


def main():
    directory = Path.home() / "Downloads/Model-Pool-Tests"
    counts = collections.Counter()
    video = "--video" in sys.argv
    for p in sorted(directory.rglob("*")):
        if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(directory.resolve()):
            continue
        ext = p.suffix.lower()[1:]
        if video != (ext == "mp4"):
            continue
        if ext not in ("pdf", "jpg", "docx", "mp4"):
            counts["unsupported"] += 1
            continue
        try:
            if video:
                from model_pool_mcp.service import video_file

                def call(path=p):
                    try:
                        return video_file(path)
                    except PoolError as exc:
                        return {"error": {"code": exc.code}}
            else:
                if p.stat().st_size > 16 * 1024**2:
                    counts["oversize"] += 1
                    continue
                req = Request(
                    capabilities=["ocr" if ext == "jpg" else "analyze_document"],
                    inputs=dict(file_type=ext, file_b64=base64.b64encode(p.read_bytes()).decode()),
                )

                def call(request=req):
                    return execute(request)

            result = call()
            while result.get("error", {}).get("code") == "busy":
                time.sleep(2)
                result = call()
            if "error" in result:
                counts[ext + "_" + result["error"]["code"]] += 1
                continue
            op = result["operations"][0]
            r = op["result"]
            counts[ext + "_completed"] += 1
            counts[ext + "_ms"] += op["elapsed_ms"]
            counts[ext + "_max_kib"] = max(counts[ext + "_max_kib"], op["peak_tree_rss_kib"])
            counts["tables"] += r.get("tables", 0)
            counts["images_with_text"] += int(r.get("text_detected", False))
            if video:
                counts["frames"] = r["decoded"]
                counts["sampled"] = len(r["events"])
                counts["segments"] = len(r["transcribed"])
                counts["partial_errors"] = len(r["errors"])
        except Exception:
            counts["other_error"] += 1
    print(json.dumps(counts), flush=True)


if __name__ == "__main__":
    main()
