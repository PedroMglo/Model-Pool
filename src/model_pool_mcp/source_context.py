"""Source-specific admission and evidence locations for the request dispatcher."""

import re

from .decisions import AUDIO, VIDEO
from .native import require


def validate_source_options(run, data):
    """Match bounded input selectors to an unambiguous admitted source."""
    if data.acoustic_representation != "texture":
        require(run.explicit == ["embed_acoustic"], "unsupported_combination")
    if data.sheet_window is not None or "read_sheet" in run.explicit:
        require(
            run.explicit == ["read_sheet"]
            and len(run.sources) == 1
            and run.ext == "xlsx",
            "unsupported_combination",
        )
    if data.media_window_ms is not None:
        require(
            run.explicit
            in (
                ["transcribe"],
                ["detect_speech_activity"],
                ["embed_acoustic"],
                ["analyze_video"],
            )
            and len(run.sources) == 1
            and run.ext in AUDIO | VIDEO,
            "unsupported_combination",
        )
        start, end = data.media_window_ms
        if data.acoustic_segment_ms is not None:
            require(run.explicit == ["embed_acoustic"], "unsupported_combination")
        elif run.explicit == ["embed_acoustic"]:
            require(end - start <= 5000, "input_limit")
        if run.explicit == ["analyze_video"]:
            require(end - start <= data.video_seconds * 1000, "input_limit")
    if data.table_grid:
        require(
            run.explicit == ["read_page"] and data.page_order == "rows",
            "unsupported_combination",
        )
        require(run.req.policy.minimum_quality == "experimental", "quality_threshold")
    if data.page_order == "rows":
        require(
            run.ext == "pdf"
            and len(run.sources) == 1
            and list(run.explicit or run.d.goals) in (["read_page"], ["read"])
            and not run.image_text,
            "unsupported_combination",
        )
    if data.invoice_currency is not None:
        require("invoice" in (run.explicit or run.d.goals), "unsupported_combination")
    if data.record_window is not None:
        require(
            run.explicit == ["rows"]
            and not run.structured.prompt
            and len(run.sources) == 1
            and run.ext in ("csv", "tsv")
            and run.stream is not None
            and not (data.values or data.matrix or data.table_summary),
            "unsupported_combination",
        )
    if data.table_summary is not None:
        require(
            (run.explicit or run.d.goals) == ["stats"]
            and len(run.sources) == 1
            and run.ext in ("csv", "tsv")
            and run.stream is not None
            and not (data.values or data.matrix),
            "unsupported_combination",
        )
        require(
            not re.search(
                r"[<>=]|\b(?:group\w* by|agrupa\w* por|filtr\w*|filter\w*|top|where|onde|sort\w*|ordena\w*)\b",
                run.d.positive,
            ),
            "conflicting_sources",
        )


def worker_location(run, op, cap, result, data, lang, candidate_indices, options, key):
    """Record the exact location and processing metadata of a completed step."""
    location = {"page": data.page} if cap == "read_page" else {}
    if cap == "read_sheet":
        location = {"sheet": result["sheet"]["index"], "rows": result["rows"]}
    if data.media_window_ms is not None:
        location["media_window_ms"] = list(data.media_window_ms)
        location["time_origin"] = "window_start"
    if cap in ("classify", "classify_intent"):
        location = {
            "template_language": "pt" if lang == "pt" else "en",
            "alternatives": len(result["labels"]),
        }
        if cap == "classify_intent":
            location["abstained"] = result["abstained"]
    if candidate_indices is not None:
        location["candidate_indices"] = candidate_indices
    if (
        cap == "embed"
        and (options or {}).get("candidates")
        and "fragment_counts" in result
    ):
        location["fragment_counts"] = result["fragment_counts"]
    if cap == "read_page" and data.page_order == "rows":
        op["provenance"]["page_order"] = "rows"
        location["row_count"] = len(result["rows"])
        if data.table_grid:
            op["provenance"]["table_grid"] = result["grid_status"]
    if cap == "detect_anomalies" and data.anomaly_windows:
        location["window_sizes"] = result["window_sizes"]
    if cap == "embed" and data.embedding_batches:
        location["batch_sizes"] = result["batch_sizes"]
        location["texts"] = len(result["vectors"])
    if cap == "embed" and "additional_passages" in (options or {}):
        location["passages"] = len(result["vectors"])
        if run.data.alignment_mode == "record_review":
            location.update(role=key[-2], lines=list(key[-1]), first_line=key[-1][0])
        elif run.data.alignment_records or run.data.alignment_unit == "line":
            # Alignment cache keys end with the zero-based passage offset.
            location["first_line"] = key[-1] + 1
        if "fragment_counts" in result:
            location["fragment_counts"] = result["fragment_counts"]
        op["provenance"]["representation_id"] = result["representation_id"]
    if cap == "transcribe":
        location["intervals"] = [[s["start"], s["end"]] for s in result["segments"]]
    if cap == "analyze_video":
        location["timestamps"] = [e["at"] for e in result["events"]]
        location["intervals"] = [
            [s["start"], s["end"]] for s in result.get("transcribed", [])
        ]
    if cap == "detect_objects":
        location["regions"] = [x["cxcywh"] for x in result["objects"]]
    if cap == "analyze_document":
        location["tables"] = result["tables"]
        if result.get("undecoded_formula_markers"):
            location["undecoded_formula_markers"] = result["undecoded_formula_markers"]
    if cap == "forecast":
        location["observations"] = len(data.values)
        if "selection" in result:
            location["validation_origins"] = result["selection"]["origins"]
        if data.alert_costs:
            location["cost_source"] = "inputs.alert_costs"
            location["validation_origins"] = result["alert_selection"]["origins"]
        if data.scenario_bounds is not None:
            location["scenario_source"] = "inputs.scenario_bounds"
        if run.history_window:
            location.update(run.history_window)
    if cap == "extract_entities" and "text_count" in result:
        location["batch_sizes"] = result["batch_sizes"]
        location["texts"] = result["text_count"]
        location["spans"] = [
            [item["text_index"], item["start"], item["end"]]
            for item in result["entities"]
        ]
    if cap == "verify_claim" and "passage_indices" in op["provenance"]:
        location["passage_indices"] = op["provenance"]["passage_indices"]
    elif cap == "verify_claim" and data.claim_pairs:
        location["pair_indices"] = list(range(len(data.claim_pairs)))
    elif cap == "verify_claim":
        location["passage_index"] = getattr(run, "passage_index", None)
    return location
