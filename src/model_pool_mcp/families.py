"""Capabilities describe roles. Sharing a family alone never implies compatibility."""

from math import isfinite

from .catalog import usable_dependencies

GROUPS = {
    "retrieval": ("embed", "rerank", "semantic", "literal", "align"),
    "language": ("verify_claim", "classify", "classify_intent", "extract_entities"),
    "documents": (
        "analyze_document",
        "ocr",
        "read_page",
        "read_sheet",
        "count_pages",
        "fields",
        "invoice",
    ),
    "speech": ("transcribe", "detect_speech_activity"),
    "acoustic": ("embed_acoustic",),
    "vision": (
        "detect_objects", "embed_image", "image_signature", "embed_visual_query",
        "analyze_video", "media_info",
    ),
    "code": ("inspect_python", "inspect_code", "embed_code"),
    "exact": ("solve_linear", "check_constraints", "optimize_selection"),
    "statistics": (
        "stats",
        "estimate_rate",
        "forecast",
        "capacity_plan",
        "detect_anomalies",
        "anomalies",
    ),
    "inspection": ("rows", "compare", "count"),
}
FAMILY = {cap: name for name, caps in GROUPS.items() for cap in caps}


def inventory(models, *, exclude_models=()):
    blocked = set(exclude_models)

    def available(model):
        return model["installed"] and model["id"] not in blocked

    by_id = {m["id"]: m for m in models}
    result = {}
    for family, roles in GROUPS.items():
        result[family] = {}
        for role in roles:
            members = [m for m in models if role in m["capabilities"]]
            result[family][role] = {
                "providers": [m["id"] for m in members],
                "ready": [
                    m["id"]
                    for m in members
                    if available(m)
                    and m["status"] != "disabled"
                    and not m.get("missing_runtime")
                    and usable_dependencies(m, by_id, available) is not None
                ],
            }
    return result


def describe_providers(run, graph):
    """Check manifests and runtime availability without loading models."""
    from . import service
    from .catalog import catalog
    from .contracts import PoolError

    model_caps = {cap for item in catalog() for cap in item["capabilities"]}
    workers = {}
    for node in graph:
        cap = node["capability"]
        if run.data.media_window_ms is not None:
            node["media_window_ms"] = list(run.data.media_window_ms)
        if run.data.acoustic_segment_ms is not None:
            node["acoustic_segment_ms"] = run.data.acoustic_segment_ms
        if cap == "read_sheet" and run.data.sheet_window:
            node["sheet_window"] = run.data.sheet_window.model_dump()
        if cap == "analyze_video":
            node["video_sampling"] = run.data.video_sampling
        if cap in FAMILY:
            node["family"] = FAMILY[cap]
        if cap == "embed_acoustic":
            node["acoustic_representation"] = run.data.acoustic_representation
            if run.data.acoustic_representation == "texture":
                node["engine"] = service.BUILTINS[cap]
                continue
        if cap == "rerank" and run.data.retrieval_mode != "rerank":
            node["engine"] = run.data.retrieval_mode
            node["excluded"] = ["embed"] if "embed" in run.denied else []
            continue
        if cap not in model_caps:
            continue
        shared = node["id"].startswith(("video:", "fallback:"))
        memory = None
        if shared:
            parent = node["depends_on"][0]
            memory = workers.setdefault(parent, service.WorkerMemory())
        lang, options = run.worker_settings(
            "analyze_video" if node["id"].startswith("video:") else cap
        )
        if cap == "ocr":
            lang = run.data.ocr_language or lang
        if cap in ("ocr", "analyze_document"):
            node["ocr_language"] = lang
        if cap == "transcribe":
            if run.data.speech_repetition_guard:
                node["speech_repetition_guard"] = True
            node["speech_decoding"] = (
                "fixed"
                if run.req.policy.profile == "reproducible"
                else run.data.speech_decoding
            )
        node["comparison"] = {"rejected": [], "shadow_provider": None}
        try:
            provider_id = None
            if cap == "embed_acoustic":
                from .acoustics import ENCODER

                provider_id = ENCODER
            elif cap == "transcribe" and run.data.speech_recovery:
                provider_id = (
                    "whisper-small"
                    if node["condition"] == "speech_repetition"
                    else "whisper-base"
                )
            elif node["id"].startswith(("retrieval:", "alignment:")):
                provider_id = node["id"].split(":")[-1]
            elif node["condition"] == "unresolved_pairs":
                from .search import review_encoder

                primary = next(n for n in graph if n["id"] == "embed:0")
                provider_id = review_encoder(primary.get("provider", {}).get("id"))
            model, record = service.resolve(
                cap,
                lang,
                policy=run.req.policy,
                locale=(options or {}).get("speech_locale")
                if cap == "transcribe"
                else None,
                committed_mib=memory.committed(cap) if memory else 0,
                rejected=node["comparison"]["rejected"],
                comparison=node["comparison"],
                provider_id=provider_id,
                image_query=bool(run.d.query),
                file_type=run.data.file_type,
            )
            node["provider"] = {
                "id": model["id"],
                "revision": record["revision"],
                "estimated_peak_mib": model["estimated_peak_mib"],
            }
            if cap == "transcribe" and model["id"] == "whisper-ep-x":
                node["speech_decoding"] = "fixed"
            if memory:
                node["combined_peak_mib"] = memory.admit(cap, model)
        except PoolError as exc:
            node["unavailable"] = exc.code


def timing_exclusion(row):
    samples = row["samples"]
    ms = row["observed_latency_ms"]
    if type(samples) is not int or samples <= 0:
        return "quality"
    if type(ms) not in (int, float) or not isfinite(ms) or ms <= 0:
        return "missing_latency"
    return None


def _selected_cost(work, limits, *, base=None):
    """Price only the selected revisions, including experimental pilot timings."""
    base = base or {}
    participants = list(base.get("participants", ()))
    missing = list(base.get("missing_profile", ()))
    unavailable = dict(base.get("unavailable", {}))
    for node, units in work:
        key = node["id"]
        if "unavailable" in node:
            unavailable[key] = node["unavailable"]
            continue
        provider = node.get("provider")
        if not provider:
            continue
        row = next(
            (
                r
                for r in node["comparison"]["admissible"]
                if r["id"] == provider["id"] and r["revision"] == provider["revision"]
            ),
            None,
        )
        if row is None or timing_exclusion(row):
            missing.append(key)
            continue
        participants.append(
            {
                "node": key,
                "provider": provider["id"],
                "status": row["status"],
                "samples": row["samples"],
                "units": units,
                "ms": row["observed_latency_ms"] * units,
            }
        )
    total = sum(item["ms"] for item in participants)
    return {
        "participants": participants,
        "missing_profile": missing,
        "unavailable": unavailable,
        "profiled_ms": total if participants else None,
        # A partial sum can flag a risk, never certify a deadline.
        "deadline_risk": total > limits["budget_seconds"] * 1000,
    }


def review_encoders(graph, limits, review, selection):
    """Scenario if every shortlisted encoder runs before cooperative retrieval ends."""
    nodes = {node["id"]: node for node in graph}
    order = selection["encoder_order"]
    work = [(nodes[f"retrieval:{name}"], 1) for name in order]
    return {
        "steps": review["required_steps"] + len(order),
        **_selected_cost(work, limits, base=review["selected"]),
    }


def review_cost(graph, limits, batch_count=0, *, alignment=None, embedding_batches=0):
    """Price the required path and, separately, a possible second opinion."""
    conditional = []
    unknown = []
    uncovered = []
    participants = []
    work = []
    known_ms = 0
    step_count = 0
    review_steps = 0
    reviewers = []
    for node in graph:
        key = node["id"]
        # A text source contributes evidence but never charges a worker step.
        if node["capability"] == "text" and key.startswith("source:"):
            continue
        batches = loads = 1
        if embedding_batches and node["capability"] == "embed":
            batches = embedding_batches
        if (
            alignment
            and "batches" in alignment
            and node["capability"] == "embed"
            and key.startswith(("embed:", "alignment:", "second:", "fields:"))
        ):
            sizing = (
                alignment.get("headings", alignment)
                if key.startswith("embed:")
                else alignment
            )
            batches = sizing["batches"][node["source"]]
            if "loads_per_encoder" in sizing:
                loads = sizing["loads_per_encoder"][node["source"]]
        if node["condition"] != "required":
            conditional.append(key)
            # A second encoder must process both sources or neither. Speech
            # recovery has one reviewer shared by transcription and lookup.
            if node["condition"] in ("unresolved_pairs", "speech_repetition"):
                reviewers.append((node, loads))
                review_steps += batches
            continue
        repeats = (
            max(1, batch_count)
            if node["capability"]
            in ("extract_entities", "detect_anomalies", "verify_claim")
            else 1
        )
        # A single encoder load can process multiple charged batches.
        step_count += repeats * batches
        calls = repeats * loads
        work.append((node, calls))
        comparison = node.get("comparison")
        if not comparison:
            unknown.append(key)
            continue
        provider = comparison.get("shadow_provider")
        if not provider:
            uncovered.append(key)
            continue
        row = next(c for c in comparison["admissible"] if c["id"] == provider)
        cost = row["observed_latency_ms"] * calls
        known_ms += cost
        participants.append(
            {"node": key, "provider": provider, "calls": calls, "ms": cost}
        )
    reasons = []
    if alignment and alignment.get("blocker"):
        reasons.append(alignment["blocker"])
    if step_count > limits["max_steps"]:
        reasons.append("step_budget")
    if known_ms > limits["budget_seconds"] * 1000:
        reasons.append("deadline")
    if uncovered:
        reasons.append("missing_qualified_provider")
    selected = _selected_cost(work, limits)
    result = {
        "advisory_only": True,
        **(
            {
                "alignment": {
                    **alignment,
                    "conditional_steps": review_steps
                    if "batches" in alignment
                    else None,
                }
            }
            if alignment
            else {}
        ),
        "required_steps": step_count,
        "selected": selected,
        "measured_model_ms": known_ms if participants else None,
        "participants": participants,
        "conditional": conditional,
        "unmeasured": unknown,
        "uncovered": uncovered,
        "blockers": reasons,
        "remaining_steps": max(0, limits["max_steps"] - step_count),
    }
    if reviewers:
        # File extraction can change the number of batches. Do not turn a
        # lower bound into a claim that the full review fits the budget.
        sized = alignment is None or "batches" in alignment
        total = step_count + review_steps
        over = total > limits["max_steps"]
        scenario = _selected_cost(reviewers, limits, base=selected)
        blockers = []
        if alignment and alignment.get("blocker"):
            blockers.append(alignment["blocker"])
        if over:
            blockers.append("step_budget")
        blockers.extend(scenario["unavailable"].values())
        result["with_review"] = {
            "condition": reviewers[0][0]["condition"],
            "additional_steps": review_steps if sized else None,
            "steps": total if sized else None,
            "fits_steps": not over if sized or over else None,
            "blockers": list(dict.fromkeys(blockers)),
            **scenario,
        }
    return result
