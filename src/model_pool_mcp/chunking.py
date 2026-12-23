"""Source-preserving, character-based chunking. Token bounds belong to encoders."""

from .errors import PoolError
from .knowledge_contracts import Candidate, ChunkRequest, EvidenceAnnotations

SEPARATORS = ("\n\n", "\n", ". ", " ")


def chunk(request: ChunkRequest):
    output = []
    empty = []
    for segment in request.segments:
        if not segment.text.strip():
            empty.append(segment.id)
            continue
        annotations = segment.model_dump(include=set(EvidenceAnnotations.model_fields))
        start = 0
        while start < len(segment.text):
            end = min(start + request.size, len(segment.text))
            if request.strategy == "recursive" and end < len(segment.text):
                minimum = start + max(request.overlap + 1, request.size // 2)
                for separator in SEPARATORS:
                    split = segment.text.rfind(separator, minimum, end)
                    if split >= minimum:
                        end = split + len(separator)
                        break
            value = segment.text[start:end]
            if value.strip():
                first, last = segment.offset + start, segment.offset + end
                # Length prefix makes the identifier unambiguous even when segment IDs
                # contain colons. Offset fields remain the reference to the source.
                key = f"{len(segment.id)}:{segment.id}:{first}:{last}"
                if len(key) > 256:
                    raise PoolError(
                        "input_limit", "Use segment IDs shorter than 220 characters"
                    )
                output.append(
                    Candidate(
                        id=key,
                        text=value,
                        source=segment.source,
                        start=first,
                        end=last,
                        metadata=segment.metadata,
                        **annotations,
                    )
                )
                if len(output) > 512:
                    raise PoolError(
                        "output_limit", "Segment request into smaller groups"
                    )
            if end == len(segment.text):
                break
            start = end - request.overlap
    return {
        "schema_version": 1,
        "status": "ok" if output else "insufficient_evidence",
        "strategy": request.strategy,
        "chunks": [item.model_dump(exclude_none=True) for item in output],
        "empty_segments": empty,
    }
