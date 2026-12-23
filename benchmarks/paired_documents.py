"""Private, aggregate-only agreement replay for an authorised local ZIP.

Baseline text is supplied by the operator keyed by exact SHA-256. No access to
an application, database, network or service is required. The MCP receives a
temporary grant for one regular file at a time, never an archive path.
"""

import argparse
import asyncio
import hashlib
import json
import math
import statistics
import tempfile
import time
import unicodedata
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from benchmarks.independent_multimodal import registered_mcp_session
from model_pool_mcp.references import grant, revoke

MAX_FILE = 128 * 1024**2
MAX_TOTAL = 512 * 1024**2
FORMATS = {".pdf", ".jpg", ".jpeg", ".png", ".tiff"}
POLICY = {"max_seconds": 90, "max_threads": 2, "max_mib": 4096}


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def agreement(reference, observed):
    from rapidfuzz.distance import Levenshtein

    a, b = normalized(reference), normalized(observed)
    x, y = a.split(), b.split()
    return {
        "chars": len(a),
        "observed_chars": len(b),
        "words": len(x),
        "observed_words": len(y),
        "shared": sum((Counter(x) & Counter(y)).values()),
        "char_edits": Levenshtein.distance(a, b),
        "word_edits": Levenshtein.distance(x, y),
    }


def aggregate(counts):
    def ratio(key, denominator):
        return counts[key] / counts[denominator] if counts[denominator] else None

    return {
        **counts,
        "cer_distance": ratio("char_edits", "chars"),
        "wer_distance": ratio("word_edits", "words"),
        "word_overlap_recall": ratio("shared", "words"),
        "word_overlap_precision": ratio("shared", "observed_words"),
    }


def inventory(archive):
    result = {}
    entries = archive.infolist()
    if len(entries) > 2048:
        raise ValueError("Too many archive members")
    total = 0
    selected = 0
    for member in entries:
        ext = Path(member.filename).suffix.lower()
        if member.is_dir() or ext not in FORMATS:
            continue
        total += member.file_size
        if (
            not 0 < member.file_size <= MAX_FILE
            or total > MAX_TOTAL
            or member.flag_bits & 1
        ):
            raise ValueError("Archive exceeds the local replay limits")
        with archive.open(member) as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        result.setdefault(digest, (ext, member))
        selected += 1
    return result, selected - len(result)


async def read(session, token, cap, language, **inputs):
    request = {
        "capabilities": [cap],
        "file_ref": token,
        "language": language,
        "inputs": inputs,
        "policy": POLICY,
    }
    if cap == "ocr":
        tool = "observe_media_v1"
        request = {
            "source": {"source_id": "local", "modality": "image"},
            "analysis": request,
        }
    else:
        tool = "analyze"
    response = await session.call_tool(tool, {"request": request})
    if response.isError or not response.structuredContent:
        return {"status": "error", "error": {"code": "tool_error"}}
    return response.structuredContent


async def compare(path, baseline, workspace, *, language="pt"):
    latency = []
    stats, errors, kinds, flags = Counter(), Counter(), Counter(), Counter()
    by_format = {}
    peak = processed = incomplete = empty_references = 0
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
    with ZipFile(path) as archive:
        members, duplicates = inventory(archive)
        refs = baseline(set(members))
        if (
            not refs
            or not refs.keys() <= members.keys()
            or not all(isinstance(s, str) for s in refs.values())
        ):
            raise ValueError("Expected text for a nonempty subset of exact originals")
        async with registered_mcp_session() as session:
            for digest, reference in refs.items():
                empty_references += int(not reference.strip())
                suffix, member = members[digest]
                with tempfile.NamedTemporaryFile(dir=workspace, suffix=suffix) as file:
                    check = hashlib.sha256()
                    with archive.open(member) as stream:
                        while block := stream.read(1 << 20):
                            file.write(block)
                            check.update(block)
                    file.flush()
                    if check.hexdigest() != digest:
                        raise ValueError("Source changed during comparison")
                    token = grant(Path(file.name), ttl=3600)["file_ref"]
                    try:
                        pages = 1
                        if suffix == ".pdf":
                            info = await read(session, token, "count_pages", language)
                            if info["status"] != "ok":
                                errors["count_failed"] += 1
                                incomplete += 1
                                continue
                            pages = info["result"]["pages"]
                        if not 1 <= pages <= 1000:
                            raise ValueError("Split large files before replay")
                        pieces = []
                        for page in range(1, pages + 1):
                            start = time.perf_counter()
                            if suffix == ".pdf":
                                out = await read(
                                    session,
                                    token,
                                    "read_page",
                                    language,
                                    page=page,
                                    page_order="scan",
                                )
                            else:
                                out = await read(session, token, "ocr", language)
                            latency.append((time.perf_counter() - start) * 1000)
                            peak = max(
                                peak,
                                out.get("execution", {}).get("peak_tree_rss_kib") or 0,
                            )
                            if out["status"] != "ok":
                                error = (
                                    out.get("error") or (out.get("errors") or [{}])[0]
                                )
                                errors[error.get("code", "unknown")] += 1
                                continue
                            if suffix == ".pdf":
                                result = out["result"]
                                if (
                                    result["page"] != page
                                    or result["pages"] != pages
                                    or result["truncated"]
                                ):
                                    raise ValueError("Incomplete PDF coverage")
                                kinds[result["page_kind"]] += 1
                                flags.update(result["quality"]["flags"])
                                text = result["text"]
                            else:
                                if out["coverage"]["truncated"]:
                                    raise ValueError("Incomplete image coverage")
                                text = "".join(
                                    row["candidate"]["text"] for row in out["items"]
                                )
                                kinds["image"] += 1
                            if text.strip():
                                pieces.append(text)
                            else:
                                errors["empty"] += 1
                        incomplete += int(len(pieces) != pages)
                        observed = agreement(reference, "\n".join(pieces))
                        by_format.setdefault(suffix, Counter()).update(observed)
                        stats.update(observed)
                        processed += 1
                    finally:
                        revoke(token)
    return {
        "method": "paired OCR agreement, no gold",
        "matched": len(refs),
        "empty_references": empty_references,
        "processed": processed,
        "unmatched": len(members) - len(refs),
        "duplicates": duplicates,
        "incomplete": incomplete,
        "units": len(latency),
        "types": kinds,
        "quality_flags": flags,
        "errors": errors,
        "overall": aggregate(stats),
        "by_type": {k: aggregate(v) for k, v in by_format.items()},
        "peak_tree_rss_kib": peak,
        "p50_ms": statistics.median(latency) if latency else None,
        "p95_ms": sorted(latency)[math.ceil(0.95 * len(latency)) - 1]
        if latency
        else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--baseline-json", required=True, type=Path)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument(
        "--language", choices=("pt", "en", "multilingual"), default="pt"
    )
    args = parser.parse_args()

    def provide(keys):
        return {
            k: v
            for k, v in json.loads(args.baseline_json.read_text()).items()
            if k in keys
        }

    report = asyncio.run(
        compare(args.archive, provide, args.workspace, language=args.language)
    )
    target = args.workspace / "paired-agreement.json"
    with target.open("x") as stream:
        target.chmod(0o600)
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
