"""Normalize supervised media analysis into the common evidence contract."""

import json
from hashlib import sha256
from itertools import pairwise
from typing import Literal

from pydantic import model_validator

from .contracts import Request
from .errors import PoolError
from .knowledge import _errors
from .knowledge_contracts import (
    TEXT_DERIVATIONS,
    Candidate,
    Contract,
    Region,
    Representation,
    SourceReference,
)
from .service import execute

MEDIA_OPERATIONS = {
    "analyze_video": {"video"},
    "transcribe": {"audio", "video"},
    "detect_speech_activity": {"audio", "video"},
    "ocr": {"image"},
    "detect_objects": {"image"},
    "embed_image": {"image"},
    "image_signature": {"image"},
    "embed_acoustic": {"audio", "video"},
}


class MediaEvidenceRequest(Contract):
    schema_version: Literal[1] = 1
    source: SourceReference
    analysis: Request
    include_scene_evidence: bool = False

    @model_validator(mode="after")
    def check_request(self):
        request = self.analysis
        capabilities = request.capabilities
        if (
            len(capabilities) != 1
            or self.source.modality not in MEDIA_OPERATIONS.get(capabilities[0], ())
            or not self.source.source_id
            or request.prompt
            or request.preview
            or request.assistance != "off"
            or request.file_refs
            or self.include_scene_evidence
            and capabilities != ["analyze_video"]
        ):
            raise ValueError(
                "Provide one explicit media analysis and an identified matching source"
            )
        if request.inputs.media_window_ms and self.source.timestamp_end is not None:
            end = round(
                (self.source.timestamp_start or 0)
                + request.inputs.media_window_ms[1] / 1000,
                9,
            )
            if end > self.source.timestamp_end:
                raise ValueError("Selected interval exceeds the declared source range")
        return self


class _Projection:
    def __init__(self, source, window=None):
        self.source = source
        self.origin = source.timestamp_start or 0
        identity = source.model_dump(exclude={"provenance"}, exclude_none=True)
        if window:
            self.origin = round(self.origin + window[0] / 1000, 9)
            identity["media_window_ms"] = window
        self.scope = sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        self.items = []

    def timeline(self, start, end=None, segment=None):
        first = round(self.origin + start, 9)
        last = round(self.origin + end, 9) if end is not None else None
        bound = self.source.timestamp_end
        if bound is not None and (first >= bound or last is not None and last > bound):
            raise PoolError(
                "coverage_conflict", "Media result exceeds the declared source interval"
            )
        return SourceReference.model_validate(
            {
                **self.source.model_dump(),
                "timestamp_start": first,
                "timestamp_end": last,
                "segment_id": segment,
            }
        )

    def record(
        self,
        key,
        source,
        derivation,
        *,
        model=None,
        text=None,
        vector=None,
        representation=None,
        processing=None,
        related=(),
        quality=None,
    ):
        values = (
            [text[i : i + 1200] for i in range(0, len(text), 1200)] if text else [None]
        )
        identifiers = []
        for i, part in enumerate(values):
            if part is not None and not part.strip():
                continue
            identity = f"{self.scope}:{key}:{i}"
            offset = i * 1200 if derivation in TEXT_DERIVATIONS and part else None
            candidate = Candidate(
                id=identity,
                text=part,
                start=offset,
                end=offset + len(part) if offset is not None else None,
                source=source,
                derivation=derivation,
                model=(model.get("id") or model.get("model") or model.get("engine"))
                if model
                else None,
                model_revision=model.get("revision") if model else None,
                representation=representation,
                embedding_processing=processing,
                related_ids=list(related),
                quality=quality or {},
            )
            item = {"candidate": candidate.model_dump(exclude_none=True)}
            if vector is not None:
                item["vector"] = vector
            self.items.append(item)
            identifiers.append(identity)
        return identifiers

    def transcript(self, segments, model, language=None):
        keys = {}
        for i, item in enumerate(segments):
            key = f"speech-{item['start']:.4f}-{item['end']:.4f}-{i}"
            keys[i] = self.record(
                key,
                self.timeline(item["start"], item["end"], key),
                "transcript",
                text=item["text"],
                model=model,
                quality={"language": language} if language else None,
            )
        return keys

    @staticmethod
    def region(source, coords):
        if source.region is not None:
            x0, y0, x1, y1 = source.region.xyxy
            left, top, right, bottom = coords
            coords = (
                x0 + left * (x1 - x0),
                y0 + top * (y1 - y0),
                x0 + right * (x1 - x0),
                y0 + bottom * (y1 - y0),
            )
        return source.model_copy(update={"region": Region(xyxy=coords)})

    def objects(self, key, source, objects, model, related=()):
        for i, item in enumerate(objects):
            x, y, width, height = item["cxcywh"]
            x0, y0 = max(0, x - width / 2), max(0, y - height / 2)
            x1, y1 = min(1, x + width / 2), min(1, y + height / 2)
            located = (
                self.region(source, (x0, y0, x1, y1)) if x0 < x1 and y0 < y1 else source
            )
            self.record(
                f"{key}-object-{i}",
                located,
                "detection",
                model=model,
                text=item["label"],
                related=related,
                quality={"detector_score": str(item["score"])},
            )

    def video(self, result, components, include_scenes=False):
        speech = self.transcript(
            result["transcribed"],
            components.get("transcribe"),
            result["speech_language"],
        )
        frame_rep = result.get("frame_representation")
        representation = Representation.model_validate(frame_rep) if frame_rep else None
        frames = []
        for event in result["events"]:
            key = f"frame-{event['at']:.4f}"
            source = self.timeline(event["at"], segment=key)
            linked = [
                item
                for index in event["speech_indices"]
                for item in speech.get(index, [])
            ]
            encoded = event.get("vector")
            quality = {"mean_rgb_change": str(event["observed"]["mean_rgb_change"])}
            if len(linked) > 16:
                quality["unlinked_overlapping_excerpts"] = str(len(linked) - 16)
            frame = self.record(
                key,
                source,
                "direct_observation",
                related=linked[:16],
                model=components.get("embed_image") if encoded else None,
                vector=encoded,
                representation=representation if encoded else None,
                processing=result["frame_processing"] if encoded else None,
                quality=quality,
            )
            frames.append((event["at"], encoded, frame))
            if event.get("ocr"):
                region = event.get("ocr_region")
                self.record(
                    f"{key}-ocr",
                    self.region(source, region) if region else source,
                    "ocr",
                    text=event["ocr"],
                    model=components.get("ocr"),
                    related=frame,
                    quality={"truncated": "true"}
                    if event.get("ocr_truncated")
                    else None,
                )
            self.objects(
                key,
                source,
                event.get("classified", []),
                components.get("detect_objects"),
                frame,
            )
        for at in result["cuts"]:
            key = f"cut-{at:.4f}"
            self.record(
                key,
                self.timeline(at, segment=key),
                "model_inference",
                quality={
                    "signal": "mean_rgb_threshold",
                    "cut_mode": result.get("sampling", {}).get("cut_mode", "standard"),
                },
            )

        if include_scenes:
            self.scenes(result, frames, representation, components.get("embed_image"))

    def scenes(self, result, frames, representation, model):
        coverage = result.get("video_coverage")
        if coverage is not None:
            start, end = coverage["start"], coverage["end"]
        else:
            start, end = 0.0, result["sampling"]["span_seconds"]
            if result["truncated"] or result["metadata"]["duration"] is None:
                end = min(end, result["last_probe"])
        bounds = [start, *(cut for cut in result["cuts"] if start < cut < end), end]
        for first, last in pairwise(bounds):
            if last <= first:
                continue
            possible = [
                (at, vector, ids) for at, vector, ids in frames if first <= at < last
            ]
            # Prefer the earliest frame carrying a vector, then an observed frame.
            selected = next(
                (frame for frame in possible if frame[1]),
                possible[0] if possible else None,
            )
            vector = selected[1] if selected else None
            key = f"scene-{first:.4f}-{last:.4f}"
            self.record(
                key,
                self.timeline(first, last, key),
                "model_inference",
                model=model if vector else None,
                vector=vector,
                representation=representation if vector else None,
                processing="clip_representative_keyframe" if vector else None,
                related=selected[2] if selected else (),
                quality={
                    "interval_signal": "rgb_cut_heuristic",
                    "coverage": "sampled_frame" if selected else "no_sampled_frame",
                },
            )


def observe_media(request: MediaEvidenceRequest, *, cancelled=None):
    out = execute(request.analysis, cancelled=cancelled)
    return project_media(request, out)


def project_media(request: MediaEvidenceRequest, out):
    """Project an already supervised operation without decoding the source twice."""
    result = out.get("result")
    if not result:
        return {"schema_version": 1, "status": "error", "errors": _errors(out)}
    requested = request.analysis.capabilities[0]
    operations = [
        op
        for op in out["operations"]
        if op.get("capability") == requested and "provenance" in op
    ]
    if len(operations) != 1:
        raise PoolError(
            "invalid_output", "Expected one matching media operation with provenance"
        )
    op = operations[0]
    projection = _Projection(request.source, request.analysis.inputs.media_window_ms)
    cap, provenance = op["capability"], op["provenance"]
    if cap == "analyze_video":
        projection.video(
            result, provenance.get("components", {}), request.include_scene_evidence
        )
    elif cap == "transcribe":
        projection.transcript(result["segments"], provenance, result.get("language"))
    elif cap == "detect_speech_activity":
        for index, span in enumerate(result["intervals"]):
            key = f"speech-activity-{index}"
            projection.record(
                key,
                projection.timeline(span["start"], span["end"], key),
                "detection",
                model=provenance,
                quality={"activity": "speech"},
            )
    elif cap == "detect_objects":
        projection.objects("image", request.source, result["objects"], provenance)
    elif cap == "ocr":
        # The public analyze result presents OCR as pages. The matching
        # operation retains the original OCR text, limits and diagnostics.
        result = op.get("result") or {}
        if not isinstance(result.get("text"), str) or not result["text"].strip():
            raise PoolError("empty_result", "Image OCR returned no usable text")
        if not isinstance(result.get("truncated"), bool):
            raise PoolError("invalid_output", "Missing image OCR coverage")
        projection.record(
            "image-ocr",
            request.source,
            "ocr",
            model=provenance,
            text=result["text"],
            quality={"truncated": "true"} if result["truncated"] else None,
        )
    else:
        rep = Representation(
            representation_id=result["representation_id"],
            revision=provenance["revision"],
            dimension=result["dimension"],
        )

        def encoded(target, key, source, vector):
            target.record(
                key,
                source,
                "direct_observation",
                model=provenance,
                vector=vector,
                representation=rep,
                processing=result["processing"],
            )

        if cap != "embed_acoustic":
            encoded(projection, "image", request.source, result["vector"])
        elif "vector_windows" in result:
            start = request.analysis.inputs.media_window_ms[0]
            for item in result["vector_windows"]:
                if "unavailable" in item:
                    continue
                # Identity and timestamps are invariant to the batch boundary.
                window = (start + item["start_ms"], start + item["end_ms"])
                target = _Projection(request.source, window)
                source = target.timeline(
                    0, (window[1] - window[0]) / 1000, "acoustic-window"
                )
                encoded(target, "acoustic-window", source, item["vector"])
                projection.items.extend(target.items)
        else:
            source = projection.timeline(
                0, result["duration_seconds"], "acoustic-window"
            )
            encoded(projection, "acoustic-window", source, result["vector"])
    coverage = (
        {
            key: result[key]
            for key in (
                "sampling",
                "truncated",
                "decoded",
                "last_probe",
                "metadata",
                "video_coverage",
                "window_decoding",
            )
            if key in result
        }
        if cap == "analyze_video"
        else {}
    )
    if cap in ("detect_speech_activity", "embed_acoustic"):
        coverage = {"duration_seconds": result["duration_seconds"]}
        if "vector_windows" in result:
            coverage.update(
                segments=len(result["vector_windows"]),
                acoustic_segment_ms=request.analysis.inputs.acoustic_segment_ms,
            )
            if request.analysis.inputs.acoustic_gap_policy == "report":
                coverage["gaps"] = [
                    {
                        "timestamp_start": round(
                            projection.origin + w["start_ms"] / 1000, 9
                        ),
                        "timestamp_end": round(
                            projection.origin + w["end_ms"] / 1000, 9
                        ),
                        "reason": w["unavailable"],
                    }
                    for w in result["vector_windows"]
                    if "unavailable" in w
                ]
                if (
                    len(projection.items) + len(coverage["gaps"])
                    != coverage["segments"]
                ):
                    raise PoolError(
                        "coverage_conflict", "Unaccounted acoustic interval"
                    )
    if cap == "ocr":
        coverage = {"truncated": result["truncated"]}
    if request.analysis.inputs.media_window_ms:
        coverage.update(
            media_window_ms=list(request.analysis.inputs.media_window_ms),
            time_origin="window_start",
            source_time_origin=projection.origin,
        )
    return {
        "schema_version": 1,
        "status": out["status"],
        "items": projection.items,
        "coverage": coverage,
        "execution": out["execution"],
        "provenance": provenance,
        "errors": _errors(out),
        "limitations": result.get("limitations", []),
    }
