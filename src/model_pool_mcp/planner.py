"""Resolve a bounded intent; never ask an LLM to choose weights."""

from .contracts import PoolError, Request
from .decisions import AUDIO

REQUIRED = {
    "count_pages": ("file_b64", "file_type"),
    "media_info": ("file_b64", "file_type"),
    "detect_speech_activity": ("file_b64", "file_type"),
    "embed_acoustic": ("file_b64", "file_type"),
    "stats": ("values",),
    "anomalies": ("values",),
    "capacity_plan": ("values", "capacity"),
    "literal": ("text", "query"),
    "count": ("text",),
    "fields": ("text",),
    "invoice": ("text",),
    "semantic": ("query", "passages"),
    "align": ("file_refs",),
    "compare": ("texts",),
    "rows": ("file_ref",),
    "read_page": ("file_b64", "file_type"),
    "read_sheet": ("file_b64", "file_type"),
    "analyze_video": ("file_b64", "file_type"),
    "estimate_rate": ("values",),
    "detect_objects": ("file_b64", "file_type"),
    "embed_image": ("file_b64", "file_type"),
    "image_signature": ("file_b64", "file_type"),
    "embed_visual_query": ("query",),
    "verify_claim": ("claim", "evidence"),
    "classify": ("text", "labels"),
    "embed": ("texts", "embedding_role"),
    "rerank": ("query", "passages"),
    "inspect_python": ("code",),
    "extract_entities": ("text", "labels"),
    "inspect_code": ("code", "code_language"),
    "embed_code": ("texts", "embedding_role"),
    "classify_intent": ("text",),
    "analyze_document": ("file_b64", "file_type"),
    "ocr": ("file_b64", "file_type"),
    "transcribe": ("file_b64", "file_type"),
    "solve_linear": ("matrix", "values"),
    "check_constraints": ("matrix", "values"),
    "optimize_selection": ("weights", "values", "capacity"),
    "forecast": ("values",),
    "detect_anomalies": ("matrix",),
}


def plan(req: Request) -> list[str]:
    """Compatibility view of mandatory operations from the common planner."""
    from .service import preview

    out = preview(req)
    if out["status"] != "preview":
        err = out["error"]
        raise PoolError(err["code"], err["message"])
    return [
        node["capability"]
        for node in out["planning"]["graph"]
        if node["condition"] == "required"
    ]


INTENT_LABELS = {
    "verify_claim": "verify a claim against supplied evidence",
    "classify": "classify text into provided categories",
    "embed": "create general text embeddings",
    "rerank": "rank supplied passages by relevance",
    "extract_entities": "extract named entities",
    "inspect_python": "inspect Python syntax",
    "inspect_code": "inspect source code structure",
    "embed_code": "create source code embeddings",
    "analyze_document": "extract document layout and tables",
    "ocr": "recognize text in a scanned image",
    "transcribe": "transcribe speech from audio",
    "solve_linear": "solve a linear system",
    "check_constraints": "check integer linear constraints",
    "optimize_selection": "optimize item selection under capacity",
    "forecast": "forecast future numeric observations",
    "detect_anomalies": "detect anomalies in numeric observations",
}


def eligible_intents(req):
    result = {}
    for cap, label in INTENT_LABELS.items():
        if all(
            (
                cap == "extract_entities"
                and k == "text"
                and (req.inputs.texts or req.inputs.entity_batches)
            )
            or (cap == "embed" and k == "texts" and req.inputs.embedding_batches)
            or (
                cap in ("forecast", "capacity_plan")
                and k == "values"
                and req.inputs.forecast_history
            )
            or getattr(req.inputs, k) is not None
            and getattr(req.inputs, k) != ""
            and getattr(req.inputs, k) != []
            for k in REQUIRED[cap]
        ):
            if cap in ("ocr", "transcribe", "analyze_document"):
                allowed = {
                    "ocr": {"png", "jpg", "jpeg", "tiff"},
                    "transcribe": AUDIO,
                    "analyze_document": {"pdf", "docx", "xlsx", "pptx"},
                }[cap]
                if req.inputs.file_type not in allowed:
                    continue
            result[label] = cap
    return result
