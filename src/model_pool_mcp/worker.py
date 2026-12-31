"""Isolated subprocess: OS releases model memory when it exits."""

import json
import os
import resource
import signal
import sys
import threading
import time
import traceback
from contextlib import redirect_stdout
from pathlib import Path

from .code_analysis import inspect_python
from .errors import ClaimTokenLimit, EmptyOCR, PoolError


def _watch_supervisor(owner):
    """Stop only our private process group if the service can no longer supervise it."""
    pid = os.getpid()
    if (
        type(owner) is not int
        or owner <= 0
        or os.getsid(0) != pid
        or os.getpgrp() != pid
    ):
        raise PoolError("worker_failure", "Expected an isolated inference session")
    # Popen starts a new session. Check synchronously as the service may have
    # died while the interpreter was starting or the job was being decoded.
    if os.getppid() != owner:
        raise PoolError("worker_failure", "Inference supervisor unavailable")

    def watch():
        while os.getppid() == owner:
            time.sleep(0.1)
        os.killpg(pid, signal.SIGKILL)

    threading.Thread(target=watch, daemon=True).start()


def _prepare_torch_user(capability):
    """Allow PyTorch cache naming in a worker with no local passwd entry."""
    if capability not in ("extract_entities", "analyze_document"):
        return
    import getpass

    try:
        getpass.getuser()
    except (KeyError, OSError):
        # The worker exits after this job. Never alter the supervisor's environment
        # or use the cache label for authorization.
        os.environ["USER"] = str(os.getuid())


def main():
    def offline(event, args):
        if event in ("socket.connect", "socket.getaddrinfo"):
            raise PoolError("offline", "Network disabled in inference worker")

    sys.addaudithook(offline)
    diagnostics = False
    encoder_loaded = False
    try:
        job = json.load(sys.stdin)
        if "supervisor_pid" in job:
            _watch_supervisor(job.pop("supervisor_pid"))
        diagnostics = job.get("diagnostics") is True
        start = time.monotonic()
        with redirect_stdout(sys.stderr):
            if job["capability"] == "inspect_python":
                result = inspect_python(job["inputs"]["code"])
            elif job["capability"] in ("read_page", "count_pages"):
                from .pdf_page import read_page

                result = read_page(job)
            elif job["capability"] == "read_sheet":
                from .sheet_window import read_sheet

                result = read_sheet(job["inputs"])
            elif job["capability"] == "image_signature":
                from .image_signature import analyze

                result = analyze(job["inputs"])
            elif (
                job["capability"]
                in (
                    "analyze_video",
                    "media_info",
                    "embed_acoustic",
                    "detect_speech_activity",
                )
                or job.get("engine") == "vision-onnx-cpu"
            ):
                from .media import analyze

                result = analyze(job)
            elif job.get("engine") == "builtin":
                from .extended import builtins

                result = builtins(job["capability"], job["inputs"])
            elif job.get("engine") != "onnx-cpu":
                from .extended import specialized

                _prepare_torch_user(job["capability"])
                result = specialized(job)
            else:
                from .onnx_adapter import Engine

                pairs = (
                    job["inputs"].get("claim_pairs")
                    if job["capability"] == "verify_claim"
                    else None
                )
                model = Engine(
                    Path(job["directory"]),
                    job["threads"],
                    job["artifacts"],
                    claim_pairs=pairs,
                    external_embedding=job.get("external_embedding", False),
                )
                encoder_loaded = job["capability"] in ("embed", "rerank")
                model.symmetric = job.get("symmetric_embedding", False)
                job["loaded"] = time.monotonic()
                candidates = job.get("options", {}).get("candidates")
                if pairs:
                    relations = []
                    for index, pair in enumerate(pairs):
                        prediction = model.run("verify_claim", pair, job["language"])
                        relations.append(
                            {
                                "index": index,
                                "scores": prediction["scores"],
                                "relation": prediction["relation"],
                            }
                        )
                    result = {
                        "relations": relations,
                        "limitations": prediction["limitations"],
                    }
                elif job["capability"] == "verify_claim" and job["options"].get(
                    "contrast_locations"
                ):
                    result = {
                        "checks": [
                            model.run(
                                "verify_claim",
                                {"evidence": text, "claim": job["inputs"]["claim"]},
                                job["language"],
                            )
                            for text in job["inputs"]["passages"]
                        ]
                    }
                    # Check competing premises if they produced the same
                    # decisive verdict. Reuse this worker and its loaded NLI.
                    result["pairs"] = []
                    passages = job["inputs"]["passages"]
                    for j, right in enumerate(result["checks"]):
                        for i, left in enumerate(result["checks"][:j]):
                            if left["relation"] == right["relation"] != "neutral":
                                comparison = model.run(
                                    "verify_claim",
                                    {"evidence": passages[i], "claim": passages[j]},
                                    job["language"],
                                )
                                result["pairs"].append([i, j, comparison])
                elif job["capability"] == "embed" and candidates:

                    def encode(texts, role, pool=False):
                        return model.run(
                            "embed",
                            {
                                "texts": texts,
                                "embedding_role": role,
                                "pool_fragments": pool,
                            },
                            job["language"],
                        )

                    query = encode([job["inputs"]["query"]], "query")["vectors"][0]
                    encoded = encode(
                        candidates,
                        job["options"].get("candidate_role", "passage"),
                        job["options"].get("pool_fragments", False),
                    )
                    result = {
                        "similarities": [
                            sum(a * b for a, b in zip(query, v, strict=True))
                            for v in encoded["vectors"]
                        ]
                    }
                    if "fragment_counts" in encoded:
                        result["fragment_counts"] = encoded["fragment_counts"]
                elif job["capability"] == "embed" and job["inputs"].get(
                    "embedding_batches"
                ):
                    groups = job["inputs"]["embedding_batches"]
                    result = model.run(
                        "embed",
                        {
                            "texts": [text for group in groups for text in group],
                            "embedding_role": job["inputs"]["embedding_role"],
                        },
                        job["language"],
                    )
                    result["batch_sizes"] = list(map(len, groups))
                else:
                    result = model.run(
                        job["capability"], job["inputs"], job["language"]
                    )
        end = time.monotonic()
        loaded = job.get("loaded")
        timings = {
            "provider_ms": round((end - start) * 1000),
            "load_ms": round((loaded - start) * 1000) if loaded else None,
            "inference_ms": round((end - loaded) * 1000) if loaded else None,
        }
        print(
            json.dumps(
                {
                    "result": result,
                    "timings": timings,
                    "used": job.get("used", []),
                    "peak_worker_rss_kib": resource.getrusage(
                        resource.RUSAGE_SELF
                    ).ru_maxrss,
                },
                allow_nan=False,
            )
        )
    except PoolError as exc:
        if diagnostics:
            traceback.print_exc(file=sys.stderr)
        payload = {
            "error": {"code": exc.code, "message": str(exc)},
            "peak_worker_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        }
        if encoder_loaded and exc.code == "token_limit":
            payload["encoder_loaded"] = True
        if isinstance(exc, ClaimTokenLimit):
            payload["claim_preflight"] = exc.indices
        if isinstance(exc, EmptyOCR):
            payload["ocr_completed"] = True
        print(json.dumps(payload))
    except ImportError:
        if diagnostics:
            traceback.print_exc(file=sys.stderr)
        print(
            json.dumps(
                {
                    "error": {
                        "code": "dependency_missing",
                        "message": "Install the relevant optional dependencies with repository setup",
                    }
                }
            )
        )
    except Exception as exc:  # noqa: BLE001 - sanitize failures at the process boundary
        # Do not expose user inputs or paths in tool responses. Only the
        # explicitly enabled local admin CLI can receive the worker traceback.
        if diagnostics:
            traceback.print_exc(file=sys.stderr)
        print(
            json.dumps(
                {"error": {"code": "inference_failure", "message": type(exc).__name__}}
            )
        )


if __name__ == "__main__":
    main()
