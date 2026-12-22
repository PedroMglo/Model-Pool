"""Independent RIFF counts for the two observed mono WAV layouts, without a decoder."""

import math
from struct import unpack_from


def reference(raw):
    if len(raw) < 12 or unpack_from("<4sI4s", raw) != (b"RIFF", len(raw) - 8, b"WAVE"):
        raise ValueError("RIFF")
    pos = 12
    chunks = {}
    for name in (b"fmt ", b"fact", b"data"):
        if pos + 8 > len(raw):
            raise ValueError("Truncated header")
        tag, size = unpack_from("<4sI", raw, pos)
        pos += 8
        if tag != name or not size or pos + size > len(raw):
            raise ValueError("WAVE chunk")
        chunks[tag] = raw[pos : pos + size]
        pos += size + size % 2
    fmt = chunks[b"fmt "]
    if (
        pos != len(raw)
        or len(fmt) not in (16, 18)
        or fmt[16:] not in (b"", b"\x00\x00")
        or len(chunks[b"fact"]) != 4
    ):
        raise ValueError("Unexpected layout")
    code, ch, rate, speed, width, bits = unpack_from("<HHIIHH", fmt)
    codec = {(7, 8): "pcm_mulaw", (3, 32): "pcm_f32le"}.get((code, bits))
    if (
        not codec
        or ch != 1
        or width * 8 != bits * ch
        or rate <= 0
        or speed != rate * width
    ):
        raise ValueError("WAVE format")
    frames, rest = divmod(len(chunks[b"data"]), width)
    if rest or not frames or frames != int.from_bytes(chunks[b"fact"], "little"):
        raise ValueError("Sample count")
    return {
        "streams": [
            {"type": "audio", "codec": codec, "sample_rate_hz": rate, "channels": ch}
        ],
        "duration_seconds": frames / rate,
    }


def grade(row, expected, lang):
    data = row["answer"]
    if "error" in data:
        return "refusal"
    if (
        data["streams"] != expected["streams"]
        or type(data["duration_seconds"]) not in (int, float)
        or not math.isclose(
            data["duration_seconds"],
            expected["duration_seconds"],
            abs_tol=1e-6,
            rel_tol=0,
        )
    ):
        return "metadata"
    s = expected["streams"][0]
    display = row["display"]
    if not isinstance(display, str) or not all(
        v in display
        for v in (
            s["codec"],
            f"{s['sample_rate_hz']} Hz",
            "1 canal" if lang == "pt" else "1 channel",
        )
    ):
        return "presentation"
    return "correct"
