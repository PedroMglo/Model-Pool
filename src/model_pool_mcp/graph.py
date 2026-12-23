"""Finite, request-local capability graph. Only internal operations can be scheduled."""

import re
from dataclasses import asdict, dataclass
from fractions import Fraction
from math import gcd, inf, isfinite, nextafter
from typing import get_args

from . import __version__
from .contracts import Capability, PoolError
from .decisions import AUDIO, CODE, IMAGE, TEXT, VIDEO
from .families import FAMILY
from .media_validation import validate_media
from .native import require
from .planner import REQUIRED

# The public structured vocabulary and the bilingual goal vocabulary share providers.
GOALS = {
    "verify_claim": "verify",
    "extract_entities": "entities",
    "analyze_document": "layout",
    "detect_objects": "objects",
    "embed_image": "visual",
    "solve_linear": "linear",
    "check_constraints": "constraints",
    "optimize_selection": "optimize",
    "estimate_rate": "posterior",
    "count_pages": "page_count",
    "media_info": "metadata",
}
PROVIDERS = {v: k for k, v in GOALS.items()}
PROVIDERS.update(
    duration="media_info",
    cuts="analyze_video",
    frames="analyze_video",
    read="read_page",
    semantic="rerank",
)
TEXT_GOALS = {
    "align",
    "classify",
    "entities",
    "embed",
    "semantic",
    "rerank",
    "verify",
    "literal",
    "count",
    "fields",
    "invoice",
    "compare",
    "read",
}
NATIVE = {
    "align",
    "compare",
    "count",
    "fields",
    "literal",
    "stats",
    "anomalies",
    "rows",
    "invoice",
    "capacity_plan",
}
VERIFIERS = {
    "linear": "rational_substitution",
    "constraints": "integer_substitution",
    "optimize": "knapsack_dp",
}
LINEAR_PROOFS = {
    "unique": VERIFIERS["linear"],
    "inconsistent": "rational_contradiction",
}
TEXT_PROOFS = {"count": "character_scan", "literal": "substring_recount"}
CONSTRAINT_PROOFS = {"sat": VERIFIERS["constraints"], "unsat": "integer_bounds"}
OUTPUTS = {
    "classify": "labels",
    "classify_intent": "labels",
    "verify_claim": "relation",
    "rerank": "ranking",
    "embed": "vectors",
    "embed_code": "vectors",
    "embed_image": "vector",
    "image_signature": "vector",
    "embed_visual_query": "vector",
    "embed_acoustic": "vector|vector_windows",
    "extract_entities": "entities",
    "detect_objects": "objects",
    "analyze_document": "markdown",
    "read_page": "text",
    "read_sheet": "cells",
    "ocr": "text",
    "transcribe": "segments",
    "detect_speech_activity": "intervals",
    "analyze_video": "events",
    "inspect_python": "syntax_valid",
    "inspect_code": "tables|symbols",
    "estimate_rate": "mean",
    "solve_linear": "solution",
    "check_constraints": "status",
    "optimize_selection": "selected",
    "forecast": "forecast",
    "detect_anomalies": "scores",
    "media_info": "streams",
    "count_pages": "pages",
    "align": "alignments",
    "stats": "mean|groups",
    "anomalies": "bounds",
    "capacity_plan": "headroom",
    "literal": "count",
    "fields": "fields",
    "count": "characters",
    "compare": "changes|added",
    "semantic": "ranking",
    "invoice": "total",
    "rows": "rows|groups",
}
FORMATS = {
    "analyze_document": ["docx", "xlsx", "pptx", "pdf"],
    "read_page": ["pdf"],
    "read_sheet": ["xlsx"],
    "count_pages": ["pdf"],
    "transcribe": sorted(AUDIO | VIDEO),
    "detect_speech_activity": sorted(AUDIO | VIDEO),
    "embed_acoustic": sorted(AUDIO | VIDEO),
    "media_info": sorted(AUDIO | VIDEO),
    "analyze_video": sorted(VIDEO),
    **{k: sorted(IMAGE) for k in ("ocr", "detect_objects", "embed_image", "image_signature")},
}


TEXT_FILE_BYTES = 400_000
TEXT_CHARACTERS = 100_000


def contracts():
    seasonal = {
        "scenario_bounds": "Optional [lower, upper] for a separate, unverified scenario. Null leaves that side unconstrained. Forecast and empirical band remain unconditional.",
        "forecast_history": "Alternative to values. Use only the consecutive tail after the last null. Requires five observations and three full cycles when a period is provided.",
        "forecast_mode": {
            "rolling": "Default rolling MAE",
            "local": "Experimental rolling MAE without the full-history linear trend",
            "phase": "Experimental. NumPy, six cycles, horizon at most one period",
            "phase_peak": "Experimental level transfer and analogs. Same requirements as phase.",
            "prequential": "Experimental choice between last, seasonal repetition, rolling and phase. Needs 6 cycles plus 24 complete horizons, horizon <= period. Descriptive bands only.",
            "seasonal_single": "Experimental choice of one of four seasonal rules. Same history and horizon limits as prequential. No model weights.",
            "seasonal_pair": "Experimental. Allow a pair if it beats the best individual on MAE and in at least seven of twelve past windows. Same limits as prequential.",
            "seasonal_fixed": "Experimental. Supply forecast_members with one or two distinct rules from last, seasonal_naive, seasonal_median (three cycles), history_median (all complete cycles) and level_transfer. Equal weights. Needs six cycles plus twelve horizons with horizon <= period.",
            "capacity_alert": "Experimental horizon alert separate from point headroom. Seven periods plus four horizons, horizon must divide period. Uses up to 128 earlier disjoint windows. Requires capacity and alert_costs.",
            "capacity_cost": "Experimental. Choose by past cost of strict capacity exceedance alerts. Same requirements as phase. Requires capacity and alert_costs.",
        },
        "alert_selector": "For capacity_alert only. Default cost selects the least costly historical rule per price. Experimental brier selects one rule by mean squared probability error across prior horizons for every price. Ties use declared order.",
        "alert_scenarios": "For capacity_alert only. Up to three additional alert_costs pairs with distinct relative costs. Check price_conflict before acting on a set of alerts.",
        "alert_costs": "Positive integers false_alarm and miss up to 1000000, once per horizon. For capacity_alert, ties in empirical risk suppress the vote. For capacity_cost, ties use peak MAE, then point MAE and candidate order. The returned miss_to_false_alarm_interval gives the historical range selecting this method, with exact rational endpoints and null for no upper bound.",
    }
    visual_text = {"ocr_language": ["pt", "en", "multilingual"]}
    speech = {
        "speech_repetition_guard": "Optional. Reject rapid exact word loops before returning speech. May reject intentional repetition. Alone this never retries.",
        "speech_decoding": {
            "adaptive": "Provider defaults, with possible sampling after low confidence.",
            "fixed": "Keep temperature zero. Used for reproducible requests and regional speech.",
        },
    }
    plain_text = {
        "text_recount": (
            "Optional true for critical count or literal on one plain text input "
            "or UTF-8 grant. Two steps per goal. Requires an explicit one-line "
            "query for literal. Withhold the entire result above 500 matches."
        ),
        "text_file_limit": (
            f"UTF-8 text files up to {TEXT_FILE_BYTES} bytes including BOM. "
            f"Above {TEXT_CHARACTERS} characters only count and literal are supported together or alone."
        ),
    }
    modes = {
        "image_signature": {
            "quality": "experimental",
            "scope": "64 normalized horizontal luminance differences for copy search. Use within this representation only. No semantic labels or proof of identity.",
        },
        "rows": {
            "record_window": {
                "source": "One UTF-8 CSV or TSV grant. Up to 64 MiB, one million records.",
                "columns": "1–32 exact header names, optionally equals on up to 16 columns. Delimiter may be comma, semicolon or tab.",
                "first_record": "One-based nonempty record after the header, before filters. Use next_record until null, with the same grant and selectors.",
                "record_count": "1–100 whole matches and up to 100000 projected value characters per response. Includes physical line ranges.",
            },
        },
        "read_sheet": {
            "quality": "experimental",
            "sheet_window": "One-based sheet and first_row, row_count 1–200. Follow next_window until null. Sparse non-empty cells, formulas returned as inert text.",
        },
        "media_info": {
            "audio_streams": "Audio streams include sample_rate_hz and channels when available. Null means unknown. No transcription or frame extraction.",
            "codec": "codec retains the decoder name. Prefer canonical_codec when present for the encoded format.",
        },
        "embed_acoustic": {
            "quality": "experimental",
            "audio_window": "One bounded audio excerpt from 47 ms to 5 s for texture. Encoder mean requires exactly 5 s per excerpt.",
            "acoustic_representation": "Default texture (58 dimensions). Optional encoder_mean (512 dimensions, separate space, local CPU model required). Match processing and representation, never substitute.",
            "acoustic_segment_ms": "Optional 50–5000 ms in steps of 10. Explicit interval covering 1–32 complete consecutive segments. Returns vector_windows or fails as a batch.",
            "acoustic_gap_policy": "Default reject. With report, mark each fully decoded segment lacking usable signal as unavailable. Never substitute a vector or ignore a decode failure.",
        },
        "detect_speech_activity": {
            "quality": "experimental",
            "audio_window": "First audio stream, up to 300 seconds. Returns half-open voice activity intervals.",
        },
        "count": plain_text,
        "literal": {
            **plain_text,
            "critical_verification": "Use text_recount for substring locations or literal_with for unique_line_recount. Each requires two steps.",
            "literal_with": "Optional. Use literal alone with text or one UTF-8 text grant. Require query and 1–7 additional distinct references on one unique line. Each must be printable, trimmed and at most 160 characters. Case sensitive, at word and hyphen boundaries. Return first spans in query-first order, zero-based and end-exclusive within the line. Abstain on no_matching_line or ambiguous_line.",
        },
        "invoice": {
            "invoice_currency": "Optional expected code. Each monetary field must print this exact three-letter uppercase code once, separated from the two-decimal amount by whitespace. No symbols, conversions, or validation of currency codes. Omit for the original parser.",
        },
        "optimize_selection": {
            "selection_max_items": "Optional integer 1–100. Select at most this many distinct items within capacity. Critical decisions also require a bounded independent knapsack proof.",
        },
        "solve_linear": {
            "verification_by_status": dict(LINEAR_PROOFS),
            "inconsistent_proof": "At critical risk, zero-based proof_rows and exact rational proof_multipliers combine the original equations into 0 = 1. Non-unique consistent systems abstain.",
        },
        "check_constraints": {
            "verification_by_status": dict(CONSTRAINT_PROOFS),
            "unsat_limit": "Negative constant, opposing integer bounds, a row contradicted by single-variable bounds, or a negative cycle of difference bounds. Zero-based proof_rows. Optional proof_multipliers apply after common-divisor reduction and flooring.",
        },
        "estimate_rate": {
            "critical_values": {
                "source": "Explicit inputs.values only, 1–1024 zeros or ones. No file or inline series.",
                "critical_verification": "integer_binomial_tails",
                "steps": 2,
                "interval": "Equal-tail 95% Beta interval. Each endpoint checked to absolute error at most 1e-12 using integer CDF bounds. Does not verify independence or a constant event rate.",
            },
        },
        "stats": {
            "critical_values": {
                "source": "Explicit inputs.values only, 1–1024 integers within ±1000000000. No file or inferred series.",
                "critical_verification": "integer_moments",
            },
            "table_summary": {
                "source": "One CSV or TSV file grant, UTF-8, up to 64 MiB and one million rows.",
                "group_by": "Up to four exact column names and 1000 distinct groups.",
                "equals": "Exact text matches, all required. Up to 16 filters.",
                "sum_column": "Optional decimal sum returned as text. Use a dot as decimal separator.",
                "expected_matches": "Optional exact count after filtering. A mismatch fails the request.",
                "unique_by": "Optional nonempty, unique text key for up to 100000 matched records.",
                "expected_keys_sha256": "Requires unique_by. Lowercase SHA-256 of matched keys sorted by UTF-8 bytes, each prefixed with its byte length as four unsigned big-endian bytes. No normalization. A mismatch fails the request.",
                "critical_verification": "integer_table_recount",
                "delimiter": "Optional comma, semicolon or tab.",
            },
        },
        "read_page": {
            **visual_text,
            "page_order": ["native", "rows", "scan"],
            "table_grid": "Experimental with rows only. Attempt a single regular, left-aligned native PDF table. Check grid_status for abstention.",
        },
        "analyze_document": {
            **visual_text,
            "document_pages": "Experimental. Inclusive PDF page range of up to 30 pages. Returns layout schema v1 with original page references.",
            "formulas": "Unsupported. A formula placeholder makes extraction partial. The marker count cannot rule out other missing formulas.",
        },
        "analyze_video": {
            **visual_text,
            **speech,
            "video_coverage": "Observed visual timeline in seconds, based on decoded frames.",
            "video_embeddings": "Attach a CLIP image-space vector to each selected frame.",
            "video_deduplicate": "Skip identical adjacent selected thumbnails outside detected cuts.",
            "video_cut_mode": "Standard by default. Sensitive is experimental and uses a lower RGB change threshold.",
            "video_ocr_region": "Optional normalized top-left [left, top, right, bottom] crop for OCR. The worker reports the region with the excerpt.",
            "video_sampling": {
                "adaptive": "Default. Up to 24 samples selected by cuts and elapsed time.",
                "uniform": "First available probe per equal time bin, at most 24 samples. Cuts are reported separately.",
                "scene": "First probe and detected scene changes only. Cuts remain independent of inference.",
            },
        },
        "embed_visual_query": {"query": "Encode text in the shared CLIP image/text space. English prompts are the baseline."},
        "transcribe": {
            **speech,
            "speech_recovery": "Optional pt_small for a single Portuguese audio transcription or literal search. Requires fixed decoding and speech_repetition_guard=true. Try Whisper Base, then Whisper Small only on speech_repetition and within the original limits.",
        },
        "ocr": visual_text,
        "classify_intent": {
            "labels": "Optional distinct intent alternatives. Supply at least two for a selection. The default list uses English capability names.",
            "decision": "Experimental proposal. Inspect abstained and selection even when status is ok. Minimum entailment 0.8 and margin 0.2. Scores are not calibrated.",
        },
        "embed": {
            "alternative_inputs": ["embedding_batches", "embedding_role"],
            "batch": "Experimental. Supply up to 4 embedding_batches of 1–16 texts each, 192000 characters total. One step per batch, one model load. Flat vectors in input order with batch_sizes. One role, no files or other goals.",
        },
        "extract_entities": {
            "alternative_inputs": ["texts", "labels"],
            "batch": "Supply texts or up to 8 entity_batches of 1–16 independent texts. One step per batch, one model load. Zero-based flattened text_index and half-open character offsets.",
        },
        "align": {
            "alignment_records": "Optional experimental {size, minimum} for two TXT files. Each record has size consecutive unordered fields, preceded by one heading only in record_review. Require a strict majority of field links. No blank lines. Limit 900 characters by default. Field agreement cannot establish equivalence.",
            "alignment_unit": "Experimental. passage (default) or line for reciprocal, centered, consensus or record_review on two TXT files. Preserve each nonblank line intact up to 4096 characters and reject blank lines. Use alignment_overflow=pool to handle token overflow.",
            "alignment_error_cost": "Required only for adaptive alignment. Integer cost of one false link in units of one missed match, from 1 to 1000000. Inspect alignment_selection in preview.",
            "alignment_guard": "Optional. With line units, quantities vetoes differing explicit percentages and supported metric values on reciprocal or consensus lines or record_review headings. Inspect quantity_check for coverage and conflicts. For adaptive mode, overlap requires strict agreement on at least 3 pairs and 1/8 of the longer list. margin additionally requires separation from competing pairs in the primary space or strong local contrast in the secondary space. Both may abstain on sparse matches.",
            "alignment_overflow": "reject (default), or pool up to 16 contiguous fragments per passage when the encoder token limit is exceeded. Experimental. The original source offsets are preserved.",
            "alignment_mode": {
                "reciprocal": "Unique reciprocal nearest passages, one encoder (default).",
                "centered": "Experimental single-encoder suggestions for two largely overlapping TXT lists. Requires line units, at least three lines per side and surviving links for at least 60% of the longer list. Center vectors independently on each side. Review every proposed match.",
                "record_review": "Experimental. Requires line units and alignment_records. Match headings and fields separately. With at least one supported pair, optionally recheck remaining heading pairs with another field encoder. Review suggestions stay outside records.links. No critical decisions.",
                "adaptive": "Experimental calibration on EN to PT software messages. Requires both pinned encoders. Select one-to-one matches by agreement, exchange loss and error cost. No critical decisions.",
                "dual_cosine": "Experimental reciprocal neighbours using the mean of E5 and research MiniLM cosines.",
                "consensus": "Experimental agreement in both directions. Each encoder needs cosine >= 0.5, at least two alternatives per side and a gap >= 0.02 to the runner-up.",
                "assignment": "Experimental. Keep strict anchors. For unresolved pairs with a second encoder, require stable one-to-one assignment and a large exchange loss or mutual agreement. No critical decisions.",
                "cascade": "Experimental. Keep strict reciprocal anchors from the admitted encoder. If needed and affordable, consult a distinct encoder for unresolved pairs. Inspect review and match stage. No critical decisions.",
            },
        },
        "rerank": {
            "retrieval_overflow": "Cooperative only. By default skip an encoder on token overflow. Set pool to combine up to 16 contiguous candidate fragments before normalization. The query must still fit.",
            "context_size": "Optional reading list of 1–16 adjacent passages from one ordered source. Keeps the ranking separate. Neighbours are not relevance judgements.",
            "context_anchors": "Start from up to 1–3 ranked hits (default 1). Must fit context_size. Refuse ambiguous ties at the cutoff.",
            "retrieval_selection": "In cooperative preview, encoder_order estimates the path after mandatory steps. File evidence stays pending. Consensus, resource changes or token limits can change execution.",
            "retrieval_mode": {
                "rank_fusion": "Experimental deterministic review on supplied lists. Use rank_fusion instead of query and passages. No models or automatic decisions.",
                "rerank": "Cross-encoder (default)",
                "dual_cosine": "Experimental symmetric similarity on supplied passages. Requires E5, research MiniLM and three steps. Mean cosine, not a probability.",
                "cooperative": "Experimental standalone ranking. Exact match, BM25 and conditional encoders. No claim verification.",
            },
            "rank_fusion": "Supply size and 2–16 lists of up to 16 unique zero-based positions each. Each list must carry the same scope digest of the query and ordered corpus. limit defaults to 8. reserve protects floor(limit / list count) leaders per list.",
            "unanimity_bound": "Optional rank_fusion.unanimity_groups for one known list, reserve false. One opaque group (0–15) per position. Tests whether a full unanimous top limit is impossible after adding one list. No category prediction.",
            "reserved_unanimity": "For unfinished reserved rank_fusion supply total_lists, reserve true and only the protected prefix of each known list. Set protected_groups to one opaque group (0–15) per supplied position in list order. Stop only when a full unanimous shortlist is impossible.",
            "retrieval_stop": "Optional lexical_margin for cooperative retrieval with one anchor. A distinct BM25 lead with multiple uncommon query terms can skip both encoders. Experimental, no claim verification.",
            "retrieval_support_limit": "Experimental reading suggestion. In cooperative mode choose 1–16 eligible positive BM25 positions. Confirm the primary encoder's unique winner with a unique lexical leader or a second encoder. Ties spanning the cutoff are excluded. Abstain on missing support. A unique exact match needs no model. No claim verification.",
            "retrieval_literals": "Experimental. With retrieval_support_limit, require 1–8 distinct case-sensitive strings of up to 160 characters in the winning passage. Match at word and hyphen boundaries. No rerouting. Return zero-based, end-exclusive character spans in input order. Presence alone does not verify claims.",
            "retrieval_candidate_limit": "Experimental. With retrieval_support_limit, cap each encoder at 2–16 positive BM25 candidates from the entire source. Must cover the support limit. Drop whole ties crossing the cap. Require at least two candidates unless an exact match decides. Only the leading suggestion is confirmed.",
        },
        "forecast": seasonal,
        "capacity_plan": seasonal,
        "detect_anomalies": {
            "anomaly_windows": "Instead of matrix, supply up to 16 independent rectangular windows of 10–1024 rows (32 minimum for temporal), at most 32768 numbers. One step per window. Scores and indices follow concatenated row order.",
            "anomaly_mode": {
                "retrospective": "Isolation Forest on rows (default)",
                "temporal": "Experimental bidirectional context residuals. Ordered matrix with at least 32 rows. Retrospective only.",
            },
        },
        "anomalies": {
            "anomaly_mode": {
                "retrospective": "All records, Tukey fences (default)",
                "latest": "Experimental online alert, 32+ past samples and current value",
            }
        },
        "verify_claim": {
            "claim_pairs": "Instead of claim and evidence, supply 1–64 direct pairs, up to 120000 characters total. One step per pair, one worker. Returns ordered relations with zero-based indices and uncalibrated scores. No partial batches.",
            "evidence_mode": {
                "adaptive": "Review uncertain claims",
                "contrast": "Provide claim, query and at least two distinct passages or a document instead of evidence. Review up to three passages. Multiple files automatically require a grounded verdict from every source.",
            },
        },
    }
    for cap in ("embed_acoustic", "analyze_video", "detect_speech_activity", "transcribe"):
        modes[cap] = {
            **modes.get(cap, {}),
            "media_window_ms": "Optional half-open interval relative to the file. At most 300 s, limited to 5 s per acoustic vector and video_seconds for video. Operation timestamps are relative to the interval.",
        }
    return {
        cap: {
            "family": FAMILY[cap],
            "inputs": list(REQUIRED[cap]),
            **modes.get(cap, {}),
            "output": OUTPUTS[cap],
            "formats": FORMATS.get(cap, []),
            "verification": VERIFIERS.get(GOALS.get(cap, cap), "structural"),
            "limitations": "Critical results require an independent verifier. File grants are local.",
            "accepts_derived_text": GOALS.get(cap, cap) in TEXT_GOALS,
        }
        for cap in get_args(Capability)
    }


def validate_entity_coverage(result, data, seen):
    """Reconcile the whole batch even when there are no returned spans."""
    groups = data.entity_batches or [data.texts]
    if data.text or not (data.texts or data.entity_batches):
        require(
            not {"batch_sizes", "text_count", "without_hits"}.intersection(result),
            "invalid_output",
        )
        return
    sizes = list(map(len, groups))
    count = sum(sizes)
    require(
        type(result.get("text_count")) is int and result["text_count"] == count,
        "invalid_output",
    )
    for field, expected in (
        ("batch_sizes", sizes),
        ("without_hits", sorted(set(range(count)) - seen)),
    ):
        values = result.get(field)
        require(
            isinstance(values, list)
            and all(type(value) is int for value in values)
            and values == expected,
            "invalid_output",
        )


def validate(cap, result, data=None):
    try:
        _validate(cap, result, data)
    except (AttributeError, IndexError, KeyError, ValueError, TypeError):
        raise PoolError("invalid_output", "Malformed result") from None


def feasible_selection(result, data):
    """Validate the concrete indices and objective before exposing a proposal."""
    chosen = result.get("selected")
    total = result.get("total_value")
    return (
        isinstance(chosen, list)
        and type(total) in (float, int)
        and 0 <= total <= 100_000_000
        and int(total) == total
        and 0 < len(data.values) == len(data.weights) <= 100
        and len(chosen) <= len(data.values)
        and all(type(i) is int and 0 <= i < len(data.values) for i in chosen)
        and len(set(chosen)) == len(chosen)
        and (
            data.selection_max_items is None or len(chosen) <= data.selection_max_items
        )
        and sum(data.weights[i] for i in chosen) <= data.capacity
        and sum(data.values[i] for i in chosen) == total
    )


def _validate_intent(result, data):
    from .onnx_adapter import DEFAULT_INTENTS

    ranked = result["labels"]
    require(isinstance(ranked, list) and 1 <= len(ranked) <= 16, "invalid_output")
    seen = set()
    previous = 1.0
    for row in ranked:
        label = row["label"]
        score, neutral = row["score"], row["neutral"]
        require(
            isinstance(label, str)
            and label.strip()
            and label not in seen
            and type(score) in (float, int)
            and 0 <= score <= previous
            and type(neutral) in (float, int)
            and 0 <= neutral <= 1
            and score + neutral <= 1.000001,
            "invalid_output",
        )
        previous = score
        seen.add(label)
    if data is not None:
        expected = data.labels or DEFAULT_INTENTS
        require(
            len(expected) == len(ranked) and set(expected) == seen, "invalid_output"
        )
    top = ranked[0]
    margin = top["score"] - ranked[1]["score"] if len(ranked) > 1 else None
    accepted = margin is not None and margin >= 0.2 and top["score"] >= 0.8
    require(
        (
            result["margin"] is None
            if margin is None
            else type(result["margin"]) in (int, float) and result["margin"] == margin
        )
        and result["abstained"] is (not accepted)
        and result["selection"] == (top["label"] if accepted else None),
        "invalid_output",
    )


def _validate(cap, result, data):
    require(isinstance(result, dict) and result, "empty_result")
    if cap == "verify_claim" and getattr(data, "claim_pairs", None):
        relations = result.get("relations")
        require(
            set(result) <= {"relations", "limitations"}
            and isinstance(relations, list)
            and len(relations) == len(data.claim_pairs),
            "invalid_output",
        )
        for i, row in enumerate(relations):
            require(
                isinstance(row, dict)
                and set(row) == {"index", "relation", "scores"}
                and type(row["index"]) is int
                and row["index"] == i,
                "invalid_output",
            )
            _validate(cap, row, None)
        return
    keys = OUTPUTS.get(cap)
    if keys and not any(k in result for k in keys.split("|")):
        raise PoolError("invalid_output", "Missing result field")
    if cap == "read_sheet":
        from .sheet_window import validate_sheet

        validate_sheet(result, getattr(data, "sheet_window", None))
    if cap == "optimize_selection":
        require(isinstance(result.get("status"), str), "invalid_output")
        require(feasible_selection(result, data), "verification_conflict")
    for key in (
        "text",
        "markdown",
        "ranking",
        "forecast",
        "labels",
        "entities",
        "vectors",
        "objects",
        "vector",
        "streams",
        "events",
        "scores",
    ):
        if key in result and not (key == "ranking" and cap == "analyze_video"):
            value = result[key]
            require(value.strip() if isinstance(value, str) else value, "empty_result")
    validate_media(cap, result, data)
    if cap in ("read_page", "count_pages"):
        require(
            type(result.get("pages")) is int and result["pages"] > 0, "invalid_output"
        )
    if cap == "read_page":
        require(
            type(result.get("page")) is int
            and 1 <= result["page"] <= result["pages"]
            and (data is None or result["page"] == data.page)
            and isinstance(result.get("text"), str)
            and type(result.get("truncated")) is bool,
            "invalid_output",
        )
    if cap == "read_page" and data is not None:
        if data.page_order == "rows":
            from .pdf_page import validate_rows

            validate_rows(result, data.page)
            if data.table_grid:
                from .pdf_grid import validate_grid

                validate_grid(result)
        elif data.page_order == "scan":
            require(
                result.get("schema_version") == 1
                and result.get("page_kind") in (
                    "native", "hybrid_candidate", "scanned_candidate", "no_native_text"
                )
                and isinstance(result.get("quality"), dict)
                and isinstance(result.get("ocr_attempted"), bool)
                and result["truncated"] is False,
                "invalid_output",
            )
    if cap == "forecast":
        require(
            len(result["forecast"]) == data.horizon == len(result["empirical_band"]),
            "invalid_output",
        )
        if data.forecast_mode == "seasonal_fixed":
            from .seasonal_pairs import fixed

            expected = fixed(data.model_dump())
            require(
                all(
                    result.get(k) == v
                    for k, v in expected.items()
                    if k != "limitations"
                ),
                "invalid_output",
            )
        elif data.forecast_mode in ("seasonal_single", "seasonal_pair"):
            from .seasonal_pairs import validate_selection

            validate_selection(data, result)
        elif data.forecast_mode == "prequential":
            from .prequential import validate_selection

            validate_selection(data, result)
        elif data.forecast_mode == "capacity_alert":
            from .alerts import validate_selection

            validate_selection(data, result)
        elif data.alert_costs is not None:
            from .seasonal import ALERT_MEMBERS, cost_interval

            decision = result["alert_selection"]
            offsets = list(
                range(
                    len(data.values) - data.period,
                    max(3 * data.period - 1, len(data.values) - 9 * data.period),
                    -data.period,
                )
            )
            found = sum(
                max(data.values[i : i + data.horizon]) > data.capacity for i in offsets
            )
            scores = decision["candidates"]
            require(
                decision["costs"] == data.alert_costs.model_dump()
                and decision["capacity"] == data.capacity
                and decision["origins"] == offsets
                and decision["observed_excesses"] == found
                and set(scores) == set(ALERT_MEMBERS),
                "invalid_output",
            )
            for entry in scores.values():
                fp, fn = entry["false_alarms"], entry["misses"]
                require(
                    type(fp) is int
                    and type(fn) is int
                    and 0 <= fp <= len(offsets) - found
                    and 0 <= fn <= found
                    and entry["loss"]
                    == fp * data.alert_costs.false_alarm + fn * data.alert_costs.miss
                    and isfinite(entry["peak_mae"])
                    and entry["peak_mae"] >= 0,
                    "invalid_output",
                )
            best = min(
                ALERT_MEMBERS,
                key=lambda k: (
                    scores[k]["loss"],
                    scores[k]["peak_mae"],
                    result["validation_mae"][k],
                ),
            )
            require(best == decision["selected"] == result["method"], "invalid_output")
            require(
                decision.get("miss_to_false_alarm_interval")
                == cost_interval(scores, result["validation_mae"], best),
                "invalid_output",
            )
        else:
            require("alert_selection" not in result, "invalid_output")
        scenario = result.get("scenario")
        if data.scenario_bounds is None:
            require("scenario" not in result, "invalid_output")
        else:
            low, high = data.scenario_bounds
            expected = [
                max(
                    low if low is not None else -float("inf"),
                    min(high if high is not None else float("inf"), value),
                )
                for value in result["forecast"]
            ]
            require(
                scenario["source"] == "inputs.scenario_bounds"
                and scenario["verified"] is False
                and scenario["bounds"] == data.scenario_bounds
                and scenario["forecast"] == expected
                and scenario["changed_steps"]
                == [
                    i
                    for i, (x, y) in enumerate(
                        zip(result["forecast"], expected, strict=True), 1
                    )
                    if x != y
                ],
                "invalid_output",
            )
    if cap == "extract_entities":
        batch = not data.text and bool(data.texts or data.entity_batches)
        groups = data.entity_batches or [data.texts]
        texts = [text for g in groups for text in g] if batch else [data.text]
        seen = set()
        for item in result["entities"]:
            require(batch or "text_index" not in item, "invalid_output")
            i = item["text_index"] if batch else 0
            start, end = item["start"], item["end"]
            require(
                type(i) is int
                and 0 <= i < len(texts)
                and type(start) is int
                and type(end) is int
                and 0 <= start < end <= len(texts[i])
                and item["text"] == texts[i][start:end]
                and item["label"] in data.labels
                and type(item["score"]) in (int, float)
                and 0 <= item["score"] <= 1,
                "invalid_output",
            )
            seen.add(i)
        validate_entity_coverage(result, data, seen)
    if cap == "rerank":
        require(
            sorted(x["index"] for x in result["ranking"])
            == list(range(len(data.passages))),
            "invalid_output",
        )
    if cap == "detect_anomalies":
        sizes = list(map(len, data.anomaly_windows or [data.matrix]))
        if data.anomaly_windows:
            require(result["window_sizes"] == sizes, "invalid_output")
        scores = result["scores"]
        require(
            len(scores) == sum(sizes)
            and all(type(v) in (float, int) and isfinite(v) for v in scores)
            and result["anomalies"] == [i for i, v in enumerate(scores) if v < 0],
            "invalid_output",
        )
    if cap == "analyze_document":
        require(result["tables"] >= 0, "invalid_output")
        if data is not None and data.document_pages:
            layout = result.get("layout", {})
            require(
                layout.get("schema_version") == 1
                and layout.get("range") == list(data.document_pages)
                and isinstance(layout.get("blocks"), list),
                "invalid_output",
            )
    if cap == "verify_claim":
        scores = result.get("scores")
        require(
            isinstance(scores, dict)
            and set(scores) == {"neutral", "contradiction", "entailment"}
            and all(type(v) in (float, int) and 0 <= v <= 1 for v in scores.values())
            and abs(sum(scores.values()) - 1) <= 1e-5
            and scores[result["relation"]] == max(scores.values()),
            "invalid_output",
        )
    if cap == "classify_intent":
        _validate_intent(result, data)


@dataclass(frozen=True)
class Node:
    id: str
    capability: str
    depends_on: tuple[str, ...]
    source: int | None = None
    condition: str = "required"


def validate_text_source(run, goals):
    """Keep character-level proofs bound to a single original text."""
    data = run.data
    require(
        len(run.sources) == 1
        and (not run.ext or run.ext in TEXT and run.stream is not None)
        and not run.d.search_track,
        "unsupported_combination",
    )
    if data.text_recount:
        require(
            run.req.policy.risk == "critical"
            and goals
            and set(goals) <= TEXT_PROOFS.keys(),
            "unsupported_combination",
        )
        if "literal" in goals:
            require(data.query and data.query.strip(), "missing_inputs")
            require(data.query.splitlines() == [data.query], "invalid_input")
            require(run.d.query == data.query, "conflict")
        else:
            require(data.query is None and not run.d.arguments, "conflict")
    else:
        require(goals == ["literal"], "unsupported_combination")
    require(not run.d.arguments or set(run.d.arguments) == {data.query}, "conflict")
    require(run.ext or (data.text or "").strip(), "missing_inputs")


def compile_graph(run):
    """Emit a topologically sorted plan, deduplicating shared prerequisites."""
    nodes = {}

    def add(key, cap, deps=(), source=None, condition="required"):
        if cap == "analyze_document" and "ocr" in run.denied:
            raise PoolError("excluded", "Document layout requires OCR permission")
        if cap in run.denied:
            if condition == "required":
                raise PoolError("excluded", "A required operation was excluded")
            return None
        nodes.setdefault(key, Node(key, cap, tuple(deps), source, condition))
        if run.data.speech_recovery and cap == "transcribe" and condition == "required":
            nodes.setdefault(
                "speech:review",
                Node("speech:review", cap, (key,), source, "speech_repetition"),
            )
        return key

    def audio_source():
        # A single audio file has one cached transcript, including when a
        # text consumer is requested before the transcript itself.
        if "transcribe" in run.d.goals:
            return add("transcribe", "transcribe")
        if run.d.search_track == "transcribe":
            return add("track", "transcribe")
        return add("source:0", "transcribe", source=0)

    def sources():
        ids = []
        for i, item in enumerate(run.sources):
            ext = item.ext
            cap = (
                "ocr"
                if ext in IMAGE
                else "transcribe"
                if ext in AUDIO | VIDEO
                else "read_page"
                if ext == "pdf"
                else "analyze_document"
                if ext in FORMATS["analyze_document"]
                else "text"
            )
            key = (
                audio_source()
                if ext in AUDIO and len(run.sources) == 1
                else add(f"source:{i}", cap, source=i)
            )
            if cap == "read_page" and item.data.page_order != "rows":
                add(
                    f"fallback:{i}",
                    "ocr",
                    [key],
                    i,
                    "required" if item.image_text else (
                        "scan_requires_ocr" if item.data.page_order == "scan" else "empty_text_layer"
                    ),
                )
            ids.append(key)
        return ids

    for goal in run.d.goals:
        cap = PROVIDERS.get(goal, goal)
        deps = []
        if goal == "embed" and run.ext in CODE and not run.explicit:
            cap = "embed_code"
        compare_code = (
            goal == "compare" and len(run.sources) == 1 and not run.data.texts
        )
        if goal == "code" or compare_code:
            cap = (
                "inspect_python"
                if (run.inspection_language or "python") == "python"
                else "inspect_code"
            )
            if compare_code:
                deps = [add(f"compare:input:{i}", cap) for i in range(2)]
                cap = "compare"
        if (
            goal == "anomalies"
            and (run.data.matrix or run.data.anomaly_windows)
            and not run.data.values
        ):
            cap = "detect_anomalies"
        if goal == "capacity_plan":
            deps.append(add("forecast", "forecast"))
        if goal == "literal" and run.d.search_track:
            if run.ext in AUDIO and len(run.sources) == 1:
                deps.append(audio_source())
            else:
                deps.append(add("track", run.d.search_track))
        elif (
            goal in TEXT_GOALS
            and run.ext
            and not run.data.literal_with
            and not run.data.text_recount
            and not (goal == "verify" and run.data.evidence)
        ):
            deps.extend(sources())
        if goal == "align":
            if run.data.alignment_mode in (
                "reciprocal",
                "centered",
                "cascade",
                "assignment",
                "record_review",
            ):
                originals = deps
                deps = [
                    add(f"embed:{i}", "embed", [key], i) for i, key in enumerate(deps)
                ]
                if run.data.alignment_mode == "record_review":
                    deps.extend(
                        add(f"fields:{i}", "embed", [key], i)
                        for i, key in enumerate(originals)
                    )
                if run.data.alignment_mode in (
                    "cascade",
                    "assignment",
                    "record_review",
                ):
                    primary = tuple(deps)
                    for i, key in enumerate(originals):
                        deps.append(
                            add(
                                f"second:{i}",
                                "embed",
                                [key, *primary],
                                i,
                                condition="unresolved_pairs",
                            )
                        )
            else:
                from .retrieval import ENCODERS

                deps = [
                    add(f"alignment:{i}:{name}", "embed", [key], i)
                    for name in ENCODERS
                    for i, key in enumerate(deps)
                ]
        if goal in ("semantic", "rerank") and run.data.retrieval_mode in (
            "cooperative",
            "dual_cosine",
        ):
            from .retrieval import ENCODERS, PRIMARY

            for name, condition in ENCODERS.items():
                if run.data.retrieval_mode == "dual_cosine":
                    key = add(f"retrieval:{name}", "embed")
                else:
                    if run.data.retrieval_support_limit:
                        condition = (
                            "positive_lexical_candidates"
                            if condition == "no_exact_match"
                            else "eligible_primary_needs_confirmation"
                        )
                        if run.data.retrieval_candidate_limit and name == PRIMARY:
                            condition = "at_least_two_lexical_candidates"
                    elif run.data.retrieval_stop:
                        condition = (
                            "no_lexical_stop"
                            if condition == "no_exact_match"
                            else "no_lexical_stop_or_consensus"
                        )
                    key = add(
                        f"retrieval:{name}", "embed", list(deps), condition=condition
                    )
                if key:
                    deps.append(key)
        elif goal in ("semantic", "rerank", "verify") and not (
            goal == "verify" and run.data.evidence
        ):
            if run.ext:
                add("shortlist", "embed", deps, condition="over_16_passages")
            if goal == "verify" and (run.data.passages or run.ext):
                deps = [add("rerank", "rerank", deps)]
        if goal == "ocr" and run.ext == "pdf":
            deps.extend(sources())
            cap = "read"
        if goal == "read" and deps:
            cap = "read"
        if goal == "literal" and run.data.speech_recovery:
            deps.append("speech:review")
        verifier = VERIFIERS.get(goal)
        if run.data.text_recount:
            verifier = TEXT_PROOFS[goal]
        elif goal == "literal" and run.data.literal_with:
            verifier = "unique_line_recount"
        elif goal == "stats" and run.data.table_summary is not None:
            verifier = "integer_table_recount"
        elif (
            goal == "posterior"
            and run.req.policy.risk == "critical"
            and not run.ext
            and not run.data.matrix
            and not any(c in run.req.instruction for c in "[]")
            and binary_series(run.data.values)
        ):
            verifier = "integer_binomial_tails"
        elif (
            goal == "stats"
            and run.req.policy.risk == "critical"
            and not run.ext
            and not run.data.matrix
            and not re.search(r"\[[+\-0-9.,\s]+\]", run.req.instruction)
            and integer_series(run.data.values)
        ):
            verifier = "integer_moments"
        if run.req.policy.risk == "critical" and not verifier:
            raise PoolError(
                "independent_verification_unavailable",
                "No independent verifier for this decision",
            )
        conditional = goal == "verify" and run.data.evidence_mode == "contrast"
        add(
            goal,
            cap,
            deps,
            source=0
            if run.data.text_recount or (goal == "literal" and run.data.literal_with)
            else None,
            condition="distinct_with_lexical_anchor" if conditional else "required",
        )
        if goal == "read_page" and run.data.page_order != "rows":
            add(
                "fallback:page",
                "ocr",
                [goal],
                condition="required" if run.image_text else (
                    "scan_requires_ocr" if run.data.page_order == "scan" else "empty_text_layer"
                ),
            )
        if goal == "analyze_video":
            if run.data.video_embeddings and "embed_image" in run.denied:
                raise PoolError("excluded", "Frame embeddings were excluded by policy")
            for task in ("ocr", "transcribe", "detect_objects", "embed_image"):
                if task != "embed_image" or run.data.query or run.data.video_embeddings:
                    add("video:" + task, task, [goal], condition="available_track")
        if goal == "code" and run.requests_lint:
            add("code:lint", "inspect_code", [goal])
        if (
            goal == "verify"
            and (run.data.passages or run.ext)
            and not run.data.evidence
            and run.data.evidence_mode == "adaptive"
        ):
            add(
                "review",
                "verify_claim",
                [goal],
                condition="uncertain_and_second_passage",
            )
        if run.req.policy.risk == "critical":
            add("verify:" + goal, verifier, [goal])
    plan = [asdict(node) for node in nodes.values()]
    for step in plan:
        if step["capability"] == "read_page" and run.data.page_order != "native":
            step["page_order"] = run.data.page_order
            if run.data.table_grid:
                step["table_grid"] = True
        if step["id"] == "verify:linear":
            step["verification_by_status"] = dict(LINEAR_PROOFS)
        if step["id"] == "verify:constraints":
            step["verification_by_status"] = dict(CONSTRAINT_PROOFS)
    return plan


def selection_layout(data):
    """Bound verification before starting a critical selection with an item limit."""
    numbers = [*data.weights, *data.values, data.capacity]
    require(
        0 < len(data.weights) == len(data.values) <= 100
        and all(x is not None and 0 <= x <= 1_000_000 and int(x) == x for x in numbers),
        "unverified",
    )
    limit = data.selection_max_items
    weights = list(map(int, data.weights))
    if limit is None or limit >= len(weights):
        return weights, min(int(data.capacity), sum(weights)), None
    scale = gcd(*weights) or 1
    weights = [w // scale for w in weights]
    capacity = min(
        int(data.capacity) // scale, sum(sorted(weights, reverse=True)[:limit])
    )
    require((capacity + 1) * (limit + 1) <= 2_000_000, "verification_budget")
    return weights, capacity, limit


def limited_optimum(weights, values, capacity, limit, check):
    """best[k, c] holds the value attainable with at most k items and cost c."""
    # Descending count prevents item reuse even for a zero-weight item.
    cells = (capacity + 1) * (limit + 1)
    if cells * len(weights) <= 1_000_000:
        best = [[0] * (capacity + 1) for _ in range(limit + 1)]
        for weight, value in zip(weights, values, strict=True):
            for k in range(limit, 0, -1):
                if check:
                    check()
                previous, current = best[k - 1], best[k]
                for c in range(weight, capacity + 1):
                    current[c] = max(current[c], previous[c - weight] + int(value))
        return best[-1][-1]

    try:
        import numpy as np
    except ImportError as exc:
        raise PoolError(
            "verification_budget", "Large selection requires NumPy"
        ) from exc
    # The layout caps this at two million int32 entries, with one scratch row.
    table = np.zeros((limit + 1, capacity + 1), dtype=np.int32)
    trial = np.empty_like(table[0])
    for weight, value in zip(weights, values, strict=True):
        if check:
            check()
        if weight > capacity:
            continue
        n = capacity + 1 - weight
        for k in range(limit, 0, -1):
            if check:
                check()
            np.add(table[k - 1, :n], int(value), out=trial[:n])
            np.maximum(table[k, weight:], trial[:n], out=table[k, weight:])
    return int(table[-1, -1])


def selection_optimum(data, check=None):
    """Exact 0/1 dynamic program independent of the CP-SAT proposal."""
    weights, capacity, limit = selection_layout(data)
    if limit is not None:
        return limited_optimum(weights, data.values, capacity, limit, check)
    # Keep the dependency-free path for small requests. Larger cases use two
    # bounded int32 buffers. Even the maximum possible value is only 10**8.
    if (capacity + 1) * len(data.weights) <= 1_000_000:
        best = [0] * (capacity + 1)
        for w, v in zip(data.weights, data.values, strict=True):
            if check:
                check()
            for i in range(capacity, int(w) - 1, -1):
                best[i] = max(best[i], best[i - int(w)] + int(v))
        return best[-1]
    try:
        import numpy as np
    except ImportError as exc:
        raise PoolError(
            "verification_budget", "Large selection requires NumPy"
        ) from exc
    best = np.zeros(capacity + 1, dtype=np.int32)
    trial = np.empty_like(best)
    for w, v in zip(data.weights, data.values, strict=True):
        if check:
            check()
        weight = int(w)
        if weight > capacity:
            continue
        # Snapshot before updating, including when weight == 0.
        n = capacity + 1 - weight
        np.add(best[:n], int(v), out=trial[:n])
        np.maximum(best[weight:], trial[:n], out=best[weight:])
    return int(best[-1])


def verify_recount(goal, text, query, result, check):
    """Reconstruct counts or exact spans without split, splitlines or str.find."""
    import json

    breaks = "\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029"
    if goal == "count":
        lines = words = characters = 0
        previous = ""
        for ch in text:
            if characters % 4096 == 0:
                check()
            characters += 1
            if ch in breaks and not (ch == "\n" and previous == "\r"):
                lines += 1
            if not ch.isspace() and (not previous or previous.isspace()):
                words += 1
            previous = ch
        if previous and previous not in breaks:
            lines += 1
        expected = {"characters": characters, "words": words, "lines": lines}
    else:
        require(goal == "literal" and query and query.strip(), "unverified")
        pattern = re.compile(re.escape(query))
        matches = []
        start = 0
        # Match only inside a single line. CRLF counts as one boundary.
        for number, end in enumerate(
            re.finditer(r"\r\n|[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]|\Z", text), 1
        ):
            if number % 4096 == 1:
                check()
            for hit in pattern.finditer(text, start, end.start()):
                require(len(matches) < 500, "unverified")
                pos = hit.start()
                matches.append(
                    {
                        "page": None,
                        "line": number,
                        "column": pos - start + 1,
                        "excerpt": text[
                            max(start, pos - 60) : min(end.start(), pos + 120)
                        ],
                    }
                )
            start = end.end()
        expected = {
            "matches": matches,
            "count": len(matches),
            "truncated": False,
            "case_sensitive": True,
        }
    check()
    require(
        json.dumps(result, sort_keys=True) == json.dumps(expected, sort_keys=True),
        "verification_conflict",
    )
    return TEXT_PROOFS[goal]


def verify_line(text, data, result, check):
    """Recount on raw text by character scan, independent of splitlines and find."""
    import json
    import unicodedata

    terms = [data.query, *data.literal_with]
    invalid = "verification_conflict"

    def blocked(i):
        if not 0 <= i < len(text):
            return False
        c = text[i]
        if c in "-_" or unicodedata.category(c)[0] in "LMN":
            return True
        return (
            c in ".,"
            and 0 < i < len(text) - 1
            and all(unicodedata.category(text[k]) == "Nd" for k in (i - 1, i + 1))
        )

    # Group by initial character so even the longest allowed file needs one pass.
    starts = {}
    for k, term in enumerate(terms):
        starts.setdefault(term[0], []).append(k)
    line = 1
    offset = 0
    found = {}
    expected = None
    for i, char in enumerate(text):
        if i % 4096 == 0:
            check()
        if char in "\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029":
            if not (char == "\n" and i and text[i - 1] == "\r"):
                line += 1
            offset = i + 1
            found.clear()
            continue
        for k in starts.get(char, ()):
            end = i + len(terms[k])
            if (
                k not in found
                and text.startswith(terms[k], i)
                and not blocked(i - 1)
                and not blocked(end)
            ):
                found[k] = {"start": i - offset, "end": end - offset}
                if len(found) == len(terms):
                    require(expected is None, invalid)
                    expected = {
                        "page": None,
                        "line": line,
                        "column": found[0]["start"] + 1,
                        "spans": [found[j] for j in range(len(terms))],
                    }
    check()
    # Compare the complete public payload, distinguishing booleans from integers.
    payload = {
        "method": "unique_line",
        "matches": [expected],
        "count": 1,
        "truncated": False,
        "case_sensitive": True,
    }
    require(
        expected is not None
        and json.dumps(result, sort_keys=True) == json.dumps(payload, sort_keys=True),
        invalid,
    )
    return "unique_line_recount"


def verify_written_equations(parts, result, data):
    """Bind the entire certified matrix to the written terms, even without a point."""
    variables = result["variables"]
    require(
        len(parts) == len(data.matrix) and len(variables) == len(data.matrix[0]),
        "verification_conflict",
    )
    seen = set()
    for part, row, rhs in zip(parts, data.matrix, data.values, strict=True):
        sides = part.split("=")
        require(len(sides) == 2, "verification_conflict")
        totals = dict.fromkeys([*variables, ""], Fraction())
        for sign, side in zip((1, -1), sides, strict=True):
            compact = "".join(side.split())
            terms = re.findall(r"[+-]?[^+-]+", compact)
            require(terms and "".join(terms) == compact, "verification_conflict")
            for term in terms:
                name = ""
                if term[-1].isalpha():
                    name = term[-1]
                    require(name in variables, "verification_conflict")
                    seen.add(name)
                    term = term[:-1].removesuffix("*")
                    if term in ("", "-", "+"):
                        term += "1"
                require(
                    re.fullmatch(r"[+-]?[0-9]{1,10}(?:\.[0-9]{1,8})?", term),
                    "verification_conflict",
                )
                totals[name] += sign * Fraction(term)
        require(
            all(
                totals[v] == Fraction(str(a))
                for v, a in zip(variables, row, strict=True)
            )
            and -totals[""] == Fraction(str(rhs)),
            "verification_conflict",
        )
    require(variables == sorted(seen), "verification_conflict")


def linear_contradiction(data, check):
    """Track row operations to derive a candidate rational proof of 0 = 1."""
    n = len(data.matrix)
    require(
        1 <= n == len(data.values) <= 32
        and 1 <= len(data.matrix[0]) <= 32
        and all(len(row) == len(data.matrix[0]) for row in data.matrix),
        "unverified",
    )
    original = [
        [Fraction(str(x)) for x in (*row, rhs)]
        for row, rhs in zip(data.matrix, data.values, strict=True)
    ]
    width = len(original[0]) - 1
    pivots = {}
    for i, source in enumerate(original):
        if check:
            check()
        # The last n entries track this row as a combination of the input rows.
        row = source + [Fraction(int(i == j)) for j in range(n)]
        for j in range(width):
            if not row[j]:
                continue
            if check:
                check()
            factor = row[j]
            if j not in pivots:
                pivots[j] = [x / factor for x in row]
                break
            row = [x - factor * y for x, y in zip(row, pivots[j], strict=True)]
        else:
            if not row[width]:
                continue
            weights = [v / row[width] for v in row[width + 1 :]]
            indices = [k for k, v in enumerate(weights) if v]
            # Bound the serialized certificate before converting integers to text.
            require(
                all(
                    max(v.numerator.bit_length(), v.denominator.bit_length()) <= 1536
                    for v in weights
                ),
                "unverified",
            )
            return {
                "proof_rows": indices,
                "proof_multipliers": [str(weights[k]) for k in indices],
                "proof_rhs": "1",
            }
    raise PoolError(
        "verification_conflict", "No contradiction in the supplied equations"
    )


def replay_contradiction(proof, data, check=None):
    """Check the serialized combination against every column and the original RHS."""
    indices = proof.get("proof_rows")
    encoded = proof.get("proof_multipliers")
    require(
        proof.get("proof_rhs") == "1"
        and isinstance(indices, list)
        and isinstance(encoded, list)
        and 0 < len(indices) == len(encoded) <= len(data.matrix)
        and all(type(k) is int and 0 <= k < len(data.matrix) for k in indices)
        and indices == sorted(set(indices))
        and all(
            isinstance(s, str)
            and len(s) <= 928
            and re.fullmatch(r"-?[1-9][0-9]{0,462}(?:/[1-9][0-9]{0,462})?", s)
            for s in encoded
        ),
        "verification_conflict",
    )
    weights = [Fraction(s) for s in encoded]
    require(encoded == list(map(str, weights)), "verification_conflict")
    for j in range(len(data.matrix[0]) + 1):
        if check:
            check()
        rhs = j == len(data.matrix[0])
        total = sum(
            v * Fraction(str(data.values[k] if rhs else data.matrix[k][j]))
            for k, v in zip(indices, weights, strict=True)
        )
        require(total == int(rhs), "verification_conflict")


def verify_linear(result, data, check=None):
    """Verify the exact point, its uniqueness and the displayed solution together."""
    values = result.get("rational_values")
    require(
        result.get("consistent") is True
        and isinstance(values, list)
        and 1 <= len(values) <= len(data.matrix) == len(data.values) <= 32
        and all(
            isinstance(v, str) and re.fullmatch(r"-?[0-9]+(?:/[1-9][0-9]*)?", v)
            for v in values
        )
        and all(len(row) == len(values) for row in data.matrix),
        "unverified",
    )
    try:
        point = [Fraction(v) for v in values]
    except (ValueError, ZeroDivisionError, OverflowError):
        raise PoolError("unverified", "Invalid rational certificate") from None
    canonical = [str(x) for x in point]
    suffix = "," if len(point) == 1 else ""
    if (
        values != canonical
        or result.get("solution") != "{(" + ", ".join(canonical) + suffix + ")}"
    ):
        return False
    matrix = [[Fraction(str(a)) for a in row] for row in data.matrix]
    for row, rhs in zip(matrix, data.values, strict=True):
        if sum(a * x for a, x in zip(row, point, strict=True)) != Fraction(str(rhs)):
            return False
    # Substitution alone would also accept one of infinitely many solutions.
    # Full column rank is sufficient even with redundant extra equations.
    for col in range(len(point)):
        if check:
            check()
        pivot = next((i for i in range(col, len(matrix)) if matrix[i][col]), None)
        if pivot is None:
            return False
        matrix[col], matrix[pivot] = matrix[pivot], matrix[col]
        for i in range(col + 1, len(matrix)):
            if matrix[i][col]:
                factor = matrix[i][col] / matrix[col][col]
                for j in range(col + 1, len(point)):
                    matrix[i][j] -= factor * matrix[col][j]
    return True


def difference_cycle(bounds, width, check):
    """Find a negative cycle of x[v] - x[u] <= b, using a common zero vertex."""
    edges = []
    for key, (limit, row) in bounds.items():
        if sum(abs(a) for a in key) > 2 or abs(sum(key)) > 1:
            continue
        # A nonzero primitive row satisfying these tests has at most one
        # +1 and one -1. Missing endpoints stand for the constant zero.
        u = key.index(-1) if -1 in key else width
        v = key.index(1) if 1 in key else width
        edges.append((u, v, limit, row))

    # Bellman-Ford from a virtual source with free edges to every vertex.
    # A relaxation on pass |V| gives a path into a negative cycle.
    size = width + 1
    dist = [0] * size
    parent = {}
    for _ in range(size):
        if check:
            check()
        last = None
        for u, v, limit, row in edges:
            if dist[u] + limit < dist[v]:
                dist[v] = dist[u] + limit
                parent[v] = (u, limit, row)
                last = v
        if last is None:
            return None

    # A path may end downstream of the contradiction. Only the repeated
    # segment cancels every variable. Never accept a relaxation by itself.
    seen, path = {}, []
    while last in parent and last not in seen:
        seen[last] = len(path)
        last, limit, row = parent[last]
        path.append((limit, row))
    if last in seen:
        cycle = path[seen[last] :]
        if sum(limit for limit, _ in cycle) < 0:
            return [row for _, row in reversed(cycle)]
    return None


def contradictory_bounds(data, check=None, *, details=None):
    """Prove a negative upper bound on zero with exact integer arithmetic."""
    bounds = {}
    for i, (row, rhs) in enumerate(zip(data.matrix, data.values, strict=True)):
        if check:
            check()
        coefficients = tuple(map(int, row))
        scale = gcd(*coefficients)
        if not scale:
            if rhs < 0:
                return [i]
            continue
        # With integral variables the primitive linear form is an integer,
        # so floor division is exact even when the right side is negative.
        key = tuple(a // scale for a in coefficients)
        limit = int(rhs) // scale
        other = bounds.get(tuple(-a for a in key))
        if other is not None and limit + other[0] < 0:
            return [other[1], i]
        if key not in bounds or limit < bounds[key][0]:
            bounds[key] = (limit, i)

    # To cancel a*x, we need an upper bound on -sign(a)*x. Add
    # abs(a) copies of that normalized row. This is sound only when
    # every nonzero term can be cancelled by an actual input row.
    for key, (limit, i) in bounds.items():
        if check:
            check()
        if sum(bool(a) for a in key) < 2:
            continue
        rows, multipliers = [i], [1]
        for j, a in enumerate(key):
            if not a:
                continue
            unit = [0] * len(key)
            unit[j] = -1 if a > 0 else 1
            bound = bounds.get(tuple(unit))
            if bound is None:
                break
            rows.append(bound[1])
            multipliers.append(abs(a))
            limit += abs(a) * bound[0]
        else:
            if limit < 0:
                if details is not None:
                    details["proof_multipliers"] = multipliers
                return rows
    cycle = difference_cycle(bounds, len(data.matrix[0]), check)
    if cycle and details is not None:
        details["proof_multipliers"] = [1] * len(cycle)
    return cycle


def integer_series(values):
    return 0 < len(values) <= 1024 and all(
        type(x) in (float, int) and abs(x) <= 10**9 and int(x) == x for x in values
    )


def verify_moments(result, values, check):
    """Recount frequencies and integer moments without the statistics provider."""
    require(integer_series(values), "unverified")
    n = len(values)
    frequencies = {}
    total = squares = 0
    for i, x in enumerate(values):
        if check and i % 64 == 0:
            check()
        v = int(x)
        frequencies[v] = frequencies.get(v, 0) + 1
        total += v
        squares += v * v

    def rank(k):
        for value in keys:
            k -= frequencies[value]
            if k <= 0:
                return value

    keys = sorted(frequencies)
    expected = {
        "count": n,
        "sum": total,
        "mean": total / n,
        "min": keys[0],
        "max": keys[-1],
        "median": (rank((n + 1) // 2) + rank(n // 2 + 1)) / 2,
        "p95": rank((95 * n + 99) // 100),
        "p99": rank((99 * n + 99) // 100),
    }
    sd = result.get("population_stddev")
    require(
        set(result) - {"column", "population_stddev"} == set(expected)
        and result.get("column") is None
        and type(result["count"]) is int
        and all(
            type(result[k]) in (float, int) and result[k] == v
            for k, v in expected.items()
        )
        and type(sd) in (float, int)
        and 0 <= sd <= 10**9,
        "verification_conflict",
    )
    # Check the proposed root against exact squares of both rounding midpoints.
    # A midpoint tie is rejected. Zero variance is exact, even for large offsets.
    variance = Fraction(n * squares - total * total, n * n)
    if not variance:
        require(sd == 0, "verification_conflict")
    else:
        lower = (Fraction(nextafter(sd, -inf)) + Fraction(sd)) / 2
        upper = (Fraction(nextafter(sd, inf)) + Fraction(sd)) / 2
        require(sd > 0 and lower**2 < variance < upper**2, "verification_conflict")
    return "integer_moments"


def binary_series(values):
    return 0 < len(values) <= 1024 and all(
        type(x) in (float, int) and x in (0, 1) for x in values
    )


def _beta_tail_sign(a, b, point, scale, target, check):
    """Sign of I_(point/scale)(a,b) - target/40, using exact binomial counts."""
    # I_x(a,b) = P(Binomial(a+b-1,x) >= a). Sum the shorter tail.
    # For b < a count failures with parameter 1-x instead.
    n = a + b - 1
    p = point if a <= b else scale - point
    q = scale - p
    term = total = q**n
    for k in range(1, min(a, b)):
        if check and k % 32 == 0:
            check()
        term = term * (n + 1 - k) * p // (q * k)
        total += term
    denominator = scale**n
    numerator = denominator - total if a <= b else total
    diff = 40 * numerator - target * denominator
    return (diff > 0) - (diff < 0)


def verify_posterior(result, values, check=None, *, details=None):
    """Verify a uniform-prior Bernoulli posterior without SciPy or its quantiles."""
    require(binary_series(values), "unverified")
    if check:
        check()
    a, b = 1 + values.count(1), 1 + values.count(0)
    require(isinstance(result, dict), "verification_conflict")
    interval = result.get("interval_95")
    require(
        all(
            type(result.get(k)) in (int, float) and result[k] == expected
            for k, expected in (("alpha", a), ("beta", b), ("mean", a / (a + b)))
        )
        and result.get("column") is None
        and isinstance(interval, list)
        and len(interval) == 2
        and all(type(x) is float and 0 < x < 1 for x in interval)
        and interval[0] < interval[1],
        "verification_conflict",
    )
    scale = 10**13
    brackets = []
    for endpoint, target in zip(interval, (1, 39), strict=True):
        # Round the proposed binary float down exactly. The outer bounds
        # enclose the endpoint and are at most 10/scale from it on either side.
        num, den = endpoint.as_integer_ratio()
        tick = num * scale // den
        lo, hi = tick - 9, tick + 10
        require(0 < lo < hi < scale, "verification_conflict")
        for point, sign in ((lo, -1), (hi, 1)):
            if check:
                check()
            require(
                _beta_tail_sign(a, b, point, scale, target, check) in (0, sign),
                "verification_conflict",
            )
        brackets.append([lo, hi])
    if details is not None:
        details.update(
            observations=len(values),
            successes=a - 1,
            mean_ratio=[a, a + b],
            cdf_targets_over_40=[1, 39],
            interval_scale=scale,
            interval_brackets=brackets,
        )
    return "integer_binomial_tails"


def independently_verify(goal, result, data, check=None, *, details=None):
    """Check a certificate without calling the proposing solver."""
    if goal == "stats":
        return verify_moments(result, data.values, check)
    if goal == "posterior":
        return verify_posterior(result, data.values, check, details=details)
    if goal == "constraints":
        x = result.get("witness")
        require(
            0 < len(data.matrix) == len(data.values) <= 64
            and all(len(row) == len(data.matrix[0]) for row in data.matrix)
            and all(int(v) == v for row in data.matrix for v in row)
            and all(int(v) == v for v in data.values),
            "unverified",
        )
        if result.get("status") == "unsat":
            require(x is None, "verification_conflict")
            rows = contradictory_bounds(data, check, details=details)
            require(rows, "unverified")
            if details is not None:
                details["proof_rows"] = rows
            return CONSTRAINT_PROOFS["unsat"]
        require(
            result.get("status") == "sat"
            and isinstance(x, list)
            and len(x) == len(data.matrix[0])
            and all(type(v) is int for v in x),
            "unverified",
        )
        valid = all(
            sum(int(a) * v for a, v in zip(row, x, strict=True)) <= int(b)
            for row, b in zip(data.matrix, data.values, strict=True)
        )
    elif goal == "linear":
        if result.get("consistent") is False:
            require(
                result.get("solution") == "EmptySet"
                and "rational_values" in result
                and result["rational_values"] is None,
                "verification_conflict",
            )
            proof = linear_contradiction(data, check)
            replay_contradiction(proof, data, check)
            if details is not None:
                details.update(proof)
            return LINEAR_PROOFS["inconsistent"]
        valid = verify_linear(result, data, check)
    elif goal == "optimize":
        valid = (
            result.get("status", "OPTIMAL") == "OPTIMAL"
            and feasible_selection(result, data)
            and result["total_value"] == selection_optimum(data, check)
        )
    else:
        raise PoolError("unverified", "No verifier")
    require(valid, "verification_conflict")
    return VERIFIERS[goal]


class Trace:
    def __init__(self, policy, cancelled, deadline):
        self.policy = policy
        self.cancelled = cancelled
        self.deadline = deadline
        self.operations = []
        self.evidence = []
        self.origins = {}
        self.bindings = {}
        self.errors = []
        self.charged = []
        self.worker_attempts = 0
        self.provider_refusals = set()
        self.empty_searches = []
        self.native_slot = False
        self.may_have_loaded_models = False
        self.phase = "planning"

    @property
    def steps(self):
        return len(self.charged)

    def check(self, charge=None):
        import time

        require(not self.cancelled or not self.cancelled.is_set(), "cancelled")
        require(time.monotonic() < self.deadline, "timeout")
        if charge:
            require(self.steps < self.policy.max_steps, "step_budget")
            self.charged.append(charge)

    def execution_summary(self, may_load_model, *, speech_recovery):
        """Account for all attempts before projecting work onto returned goals."""
        trace = [op.get("provenance", {}) for op in self.operations]
        execution = {
            "engine": " + ".join(
                dict.fromkeys(t["engine"] for t in trace if "engine" in t)
            )
            or None,
            "models_loaded": sum(
                int("model" in t) + len(t.get("components", {})) for t in trace
            ),
            "generative_calls": 0,
            "steps_used": self.steps,
            "rss_scope": "worker_tree_only",
            "peak_tree_rss_kib": max(
                (op.get("peak_tree_rss_kib", 0) for op in self.operations), default=0
            ),
            "steps": [op["capability"] for op in self.operations],
        }
        if speech_recovery:
            execution.update(self.speech_cost())
        execution.update(self.no_match_cost())
        rejected = self.rejected_encoders()
        if rejected:
            execution["rejected_encoders"] = rejected
        if any(
            "error" in op
            and may_load_model(op["capability"])
            and not self.measured_limit(op)
            and op not in self.empty_searches
            # Admission failures precede worker startup.
            and index not in self.provider_refusals
            and not (
                op["error"] == "speech_repetition"
                and op.get("provenance", {}).get("model")
            )
            for index, op in enumerate(self.operations)
        ):
            execution["models_loaded"] = None
        return execution

    def failure(self, code, *, phase=None):
        # A grant can be revoked while returning the response. Never reuse
        # intermediate evidence, locations, user inputs or exception text here.
        return {
            "phase": phase if phase is not None else self.phase,
            "code": code,
            "charged_steps": self.charged.copy(),
            "step_limit": self.policy.max_steps,
            "worker_attempts": self.worker_attempts,
            "worker_errors": [
                {"capability": op["capability"], "code": op["error"]}
                for op in self.operations
                if "error" in op and code != "invalid_reference"
            ],
        }

    def supporting_work(self, outcomes):
        """Project validated work onto the answers actually being delivered."""
        if not outcomes:
            return [], []
        keep = {key for keys in outcomes.values() for key in keys}
        # Parents precede children, so one reverse pass includes shared inputs.
        for entry in reversed(self.evidence):
            if entry["id"] in keep:
                keep.update(entry["depends_on"])
        return (
            [entry for entry in self.evidence if entry["id"] in keep],
            [op for op in self.operations if op.get("evidence_id") in keep],
        )

    def validate_delivery(self, graph, results, outcomes, source_count):
        """Check final evidence before releasing normal, partial or diagnostic replies."""
        self.phase = "verification"
        self.check()
        invalid = "invalid_evidence"
        require(len(self.bindings) == len(self.evidence) == len(self.origins), invalid)
        roots = {}
        for i, entry in enumerate(self.evidence):
            key = f"e{i}"
            require(
                isinstance(entry, dict)
                and entry.get("id") == key
                and key in self.bindings,
                invalid,
            )
            cap, parents = self.bindings[key]
            where = entry.get("location")
            source = entry.get("source")
            require(
                entry.get("capability") == cap
                and entry.get("depends_on") == list(parents)
                and all(parent in roots for parent in parents)
                and isinstance(where, dict)
                and isinstance(entry.get("provenance"), dict)
                and entry["provenance"]
                and "source" in entry,
                invalid,
            )
            origins = {s for parent in parents for s in roots[parent]}
            if source is not None:
                require(type(source) is int and 0 <= source < source_count, invalid)
                if not parents:
                    origins.add(source)
            require(origins and origins == self.origins.get(key), invalid)
            if len(origins) == 1:
                require(source in origins and "sources" not in where, invalid)
            else:
                require(
                    source is None
                    and where.get("sources") == sorted(origins)
                    and all(type(s) is int for s in where["sources"]),
                    invalid,
                )
            roots[key] = origins

        completed = {}
        for op in self.operations:
            if "error" in op:
                require("evidence_id" not in op, invalid)
                continue
            key = op.get("evidence_id")
            require(
                isinstance(key, str)
                and key in roots
                and key not in completed
                and self.bindings[key][0] == op.get("capability"),
                invalid,
            )
            completed[key] = op["capability"]
        planned = {node["id"]: node["capability"] for node in graph}
        for goal in results:
            ids = outcomes.get(goal)
            providers = {planned.get(goal)}
            # Reading may project page results or OCR. Several video requests
            # can share a single pass over the same file.
            if "read" in providers:
                providers.update(("ocr", "read_page"))
            if goal in ("ocr", "objects", "visual", "transcribe"):
                providers.add("analyze_video")
            require(
                isinstance(ids, list)
                and all(isinstance(k, str) and k in roots for k in ids)
                and len(set(ids)) == len(ids)
                and goal in planned
                and any(completed.get(k) in providers for k in ids),
                invalid,
            )
            if goal == "align":
                last = ids[-1]
                cap, parents = self.bindings[last]
                require(
                    cap == "align"
                    and last in completed
                    and list(parents) == ids[:-1]
                    and len(parents) >= 2
                    and roots[last] == {0, 1}
                    and all(
                        k in completed and self.bindings[k][0] == "embed"
                        for k in parents
                    ),
                    invalid,
                )
        self.phase = "execution"

    def critical_checks(self, graph, results, outcomes):
        """Bind each critical result to its own charged, completed proof."""
        self.phase = "verification"
        self.check()
        nodes = {node["id"]: node for node in graph}
        steps = [key for key in nodes if key.startswith("verify:")]
        # Current critical operations are direct proposals with one independent
        # check each. A new composite verifier needs an explicit accounting rule.
        require(
            self.policy.risk == "critical"
            and results
            and set(results)
            == set(outcomes)
            == {s.removeprefix("verify:") for s in steps}
            and len(self.operations) == len(steps)
            and len(self.evidence) == len(self.charged) == 2 * len(steps),
            "unverified",
        )
        checks = []
        for i, step in enumerate(steps):
            goal = step.removeprefix("verify:")
            check = nodes[step]
            proposal = nodes.get(goal, {}).get("capability")
            result = results[goal]
            method = check["capability"]
            if goal == "constraints":
                method = CONSTRAINT_PROOFS.get(result.get("status"))
            elif goal == "linear" and result.get("consistent") is False:
                method = LINEAR_PROOFS["inconsistent"]
            source, proof = self.evidence[2 * i : 2 * i + 2]
            ids = [f"e{2 * i}", f"e{2 * i + 1}"]
            certificate = result.get("verification")
            require(
                proposal == PROVIDERS.get(goal, goal)
                and list(check["depends_on"]) == [goal]
                and self.charged[2 * i : 2 * i + 2] == [proposal, step]
                and self.operations[i].get("capability") == proposal
                and self.operations[i].get("evidence_id") == ids[0]
                and "error" not in self.operations[i]
                and outcomes[goal] == ids == [source.get("id"), proof.get("id")]
                and source.get("capability") == proposal
                and source.get("depends_on") == []
                and proof.get("depends_on") == ids[:1]
                and proof.get("source") == source.get("source")
                and method
                and isinstance(certificate, dict)
                and certificate.get("verified") is True
                and certificate.get("method") == proof.get("capability") == method,
                "verification_conflict",
            )
            checks.append(
                {
                    "goal": goal,
                    "capability": proposal,
                    "method": method,
                    "verified": True,
                    "proposal_id": ids[0],
                    "verification_id": ids[1],
                }
            )
        self.phase = "execution"
        return checks

    def no_match_cost(self):
        """Only total model loads when all worker attempts are accounted for."""
        if not self.empty_searches:
            return {}
        entries = [
            {
                "capability": op["capability"],
                "model": op["provenance"]["model"],
                "revision": op["provenance"]["revision"],
                "elapsed_ms": op["elapsed_ms"],
                "peak_tree_rss_kib": op["peak_tree_rss_kib"],
            }
            for op in self.empty_searches
        ]
        costs = {"no_matches": entries}
        if len(entries) == self.worker_attempts:
            costs["models_loaded"] = len(entries)
            costs["peak_tree_rss_kib"] = max(e["peak_tree_rss_kib"] for e in entries)
        return costs

    def speech_cost(self, code=None):
        """Only account for completed decodes. Never copy hypotheses to failures."""
        if code not in (None, "speech_repetition"):
            return {}
        attempts = [op for op in self.operations if op["capability"] == "transcribe"]
        if (
            not attempts
            or len(attempts) != self.worker_attempts
            or not all(
                op.get("provenance", {}).get("model")
                and op.get("error") in (None, "speech_repetition")
                for op in attempts
            )
        ):
            return {}
        reason = attempts[-1].get("review_skipped")
        decision = (
            ("skipped" if reason else "refused")
            if code
            else ("recovered" if len(attempts) == 2 else "not_needed")
        )
        return {
            "models_loaded": len(attempts),
            "peak_tree_rss_kib": max(op.get("peak_tree_rss_kib", 0) for op in attempts),
            "speech_recovery": {
                "mode": "pt_small",
                "decision": decision,
                "reason": reason,
                "attempts": [
                    {
                        "model": op["provenance"]["model"],
                        "revision": op["provenance"]["revision"],
                        "error": op.get("error"),
                        "elapsed_ms": op["elapsed_ms"],
                        "peak_tree_rss_kib": op.get("peak_tree_rss_kib", 0),
                    }
                    for op in attempts
                ],
            },
        }

    def alignment_cost(self, code):
        """Only report measured totals after every encoder returned cleanly."""
        if code not in ("ambiguous_alignment", "insufficient_alignment_support"):
            return {}
        return self.completed_model_cost(("embed",))

    @staticmethod
    def measured_limit(op):
        return (
            op.get("capability") in ("embed", "rerank")
            and op.get("error") == "token_limit"
            and bool(op.get("provenance", {}).get("model"))
            and op.get("peak_tree_rss_kib", 0) > 0
        )

    def rejected_encoders(self):
        return [
            {
                "capability": op["capability"],
                "model": op["provenance"]["model"],
                "revision": op["provenance"]["revision"],
                "error": op["error"],
                "elapsed_ms": op["elapsed_ms"],
                "peak_tree_rss_kib": op["peak_tree_rss_kib"],
            }
            for op in self.operations
            if self.measured_limit(op)
        ]

    def claim_limit_cost(self, code):
        if (
            code != "token_limit"
            or self.worker_attempts != 1
            or len(self.operations) != 1
            or "claim_preflight" not in self.operations[0]
            or not self.charged
            or set(self.charged) != {"verify_claim"}
        ):
            return {}
        op = self.operations[0]
        return {
            "models_loaded": 0,
            "steps": ["verify_claim"],
            "peak_tree_rss_kib": op["peak_tree_rss_kib"],
            "claim_preflight": op["claim_preflight"],
        }

    def claim_conflict_cost(self):
        # A strict refusal may report completed work, never the rejected texts.
        steps = [op["capability"] for op in self.operations]
        if (
            steps != self.charged
            or steps[-2:] != ["verify_claim", "verify_claim"]
            or any("error" in op for op in self.operations)
        ):
            return {}
        cost = self.completed_model_cost(("embed", "rerank", "verify_claim"))
        return {"steps": steps, **cost} if cost else {}

    def completed_model_cost(self, capabilities):
        if not self.operations or len(self.operations) != self.worker_attempts:
            return {}
        if not all(
            op.get("capability") in capabilities
            and ("error" not in op or self.measured_limit(op))
            and op.get("provenance", {}).get("model")
            and op.get("peak_tree_rss_kib", 0) > 0
            for op in self.operations
        ):
            return {}
        rejected = self.rejected_encoders()
        return {
            **({"rejected_encoders": rejected} if rejected else {}),
            "models_loaded": sum(
                1 + len(op["provenance"].get("components", {}))
                for op in self.operations
            ),
            "peak_tree_rss_kib": max(op["peak_tree_rss_kib"] for op in self.operations),
        }

    def record(self, cap, result, deps, source=None, provenance=None, location=None):
        parents = list(dict.fromkeys(deps))
        origins = set()
        for parent in parents:
            require(parent in self.origins, "invalid_evidence")
            origins.update(self.origins[parent])
        if not origins and source is not None:
            origins.add(source)
        if len(origins) > 1:
            source = None
            location = {**(location or {}), "sources": sorted(origins)}
        elif origins:
            source = next(iter(origins))
        entry = {
            "id": f"e{len(self.evidence)}",
            "capability": cap,
            "kind": {
                "ocr": "text",
                "read_page": "text",
                "transcribe": "intervals",
                "detect_objects": "regions",
                "analyze_document": "document",
                "extract_entities": "entities",
                "verify_claim": "relation",
                "classify": "hypotheses",
                "check_constraints": "constraints",
                "forecast": "series",
                "solve_linear": "solution",
                "align": "associations",
                "analyze_video": "events",
            }.get(cap, cap),
            "source": source,
            "depends_on": parents,
            "location": location or {},
            "provenance": provenance or {"engine": "python", "revision": __version__},
            "uncertainty": result.get("scores", result.get("validation_mae")),
            "limitations": result.get("limitations", []),
        }
        if self.policy.include_intermediate:
            entry["value"] = result
        self.origins[entry["id"]] = origins
        self.bindings[entry["id"]] = (cap, tuple(parents))
        self.evidence.append(entry)
        return entry["id"]
