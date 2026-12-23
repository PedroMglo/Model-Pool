"""Versioned short-window acoustic projections. No label or transcript inference."""

from itertools import pairwise

from .errors import PoolError

RATE = 44100
FRAME = 2048
HOP = 1024
BANDS = 24
DIMENSION = 2 * BANDS + 10
LIMIT_SECONDS = 5
REPRESENTATION = "acoustic-texture:mono44100-spectrum-envelope-v1"
REVISION = "1"
PROCESSING = "mono44100_log_bands_rms_envelope"
ENCODER = "whisper-base"
ENCODER_RATE = 16000
ENCODER_DIMENSION = 512
ENCODER_PROCESSING = "mono16000_logmel80_encoder_mean_l2_5s"


def encoder_representation(provenance):
    """Keep weights, backend, front end and processor in the vector identity."""
    versions = provenance["packages"]
    ct2, fw = versions["ctranslate2"], versions["faster-whisper"]
    revision = provenance.get("revision")
    if not (ct2 and fw and revision and provenance.get("model") == ENCODER):
        raise PoolError("model_unavailable", "Unverified acoustic encoder identity")
    return f"{ENCODER}@{revision}:ct2-{ct2}:fw-{fw}:cpu-int8:{ENCODER_PROCESSING}-v1"


def projector(job):
    """Load once inside the isolated worker, reusing it for up to 32 intervals."""
    if job["inputs"].get("acoustic_representation", "texture") == "texture":
        return RATE, DIMENSION, lambda x: descriptors(x)["combined"].tolist()
    if job["inputs"]["acoustic_representation"] != "encoder_mean":
        raise PoolError("invalid_input", "Unsupported acoustic projection")

    import time

    import numpy as np
    from faster_whisper import WhisperModel

    model = WhisperModel(
        job["directory"],
        device="cpu",
        compute_type="int8",
        cpu_threads=job["threads"],
        local_files_only=True,
    )
    job["loaded"] = time.monotonic()

    def project(pcm):
        if pcm.shape != (ENCODER_RATE * LIMIT_SECONDS,):
            raise PoolError("coverage_conflict", "Expected five seconds of audio")
        if not np.isfinite(pcm).all():
            raise PoolError("invalid_input", "Non-finite samples")
        if not np.any(pcm):
            raise PoolError("empty_result", "Audio contains no usable acoustic signal")
        mel = model.feature_extractor(pcm, padding=0)
        if mel.shape != (80, 500) or not np.isfinite(mel).all():
            raise PoolError("invalid_output", "Unexpected acoustic front end")
        states = np.asarray(model.encode(mel))
        if states.shape != (1, 250, ENCODER_DIMENSION) or not np.isfinite(states).all():
            raise PoolError("invalid_output", "Unexpected acoustic encoder output")
        vector = states[0].mean(axis=0)
        norm = np.linalg.norm(vector)
        if not np.isfinite(norm) or not norm:
            raise PoolError("invalid_output", "Invalid acoustic projection")
        return (vector / norm).tolist()

    return ENCODER_RATE, ENCODER_DIMENSION, project


def _unit(vector):
    import numpy as np

    magnitude = np.linalg.norm(vector)
    if not magnitude:
        raise PoolError("empty_result", "Audio contains no usable acoustic signal")
    return vector / magnitude


def descriptors(pcm):
    import numpy as np

    if not FRAME <= len(pcm) <= RATE * LIMIT_SECONDS:
        raise PoolError(
            "invalid_input", "Acoustic descriptor requires 47 ms to 5 s of audio"
        )
    if not np.isfinite(pcm).all():
        raise PoolError("invalid_input", "Audio must contain finite samples")
    windows = np.lib.stride_tricks.sliding_window_view(pcm, FRAME)[::HOP]
    rms = np.sqrt(np.square(windows).mean(axis=-1))
    peak = rms.max()
    if peak == 0:
        raise PoolError("empty_result", "Audio contains no usable acoustic signal")
    levels = rms / peak
    dynamics = np.diff(levels).std() if len(levels) > 1 else 0
    envelope = _unit(np.append(np.quantile(levels, np.linspace(0.1, 0.9, 9)), dynamics))

    magnitude = np.abs(np.fft.rfft(windows * np.hanning(FRAME), axis=-1)) ** 2
    edges = np.rint(np.geomspace(4, 744, BANDS + 1)).astype(int)
    bands = np.stack(
        [magnitude[:, low:high].sum(axis=-1) for low, high in pairwise(edges)], axis=-1
    )
    active = bands[levels >= 0.05]
    active /= np.maximum(active.sum(axis=-1, keepdims=True), 1e-12)
    shape = np.sqrt(active)
    spectral = _unit(np.concatenate([shape.mean(axis=0), shape.std(axis=0)]))
    return {
        "envelope": envelope,
        "spectral": spectral,
        "combined": _unit(np.concatenate([envelope * 0.5, spectral])),
    }
