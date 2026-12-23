"""Independent acoustic spaces in the same execution and provenance contract."""

import base64
import io
import os
import tempfile
import unittest
import wave
from unittest.mock import patch

from pydantic import ValidationError

from model_pool_mcp import acoustics
from model_pool_mcp.contracts import Inputs, Request
from model_pool_mcp.errors import PoolError
from model_pool_mcp.graph import validate
from model_pool_mcp.media_evidence import MediaEvidenceRequest, observe_media
from model_pool_mcp.service import execute, preview


def request(audio="QUJD", *, policy=None, **options):
    return Request(
        capabilities=["embed_acoustic"],
        inputs={
            "file_type": "wav",
            "file_b64": audio,
            "acoustic_representation": "encoder_mean",
            **options,
        },
        policy=policy or {},
    )


def signal(*parts):
    f = io.BytesIO()
    with wave.open(f, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        for seconds, level in parts:
            wavelet = level.to_bytes(2, "little", signed=True) * 20
            wavelet += (-level).to_bytes(2, "little", signed=True) * 20
            w.writeframes(wavelet * (seconds * 400))
    return base64.b64encode(f.getvalue()).decode()


def project(req):
    return observe_media(
        MediaEvidenceRequest(
            source={
                "source_id": "recording",
                "modality": "audio",
                "timestamp_start": 1.25,
            },
            analysis=req,
        )
    )


class AcousticContract(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, MODEL_POOL_HOME=home))

    def test_explicit_processor_and_window(self):
        self.assertEqual(Inputs().acoustic_representation, "texture")
        for options in (
            {"media_window_ms": [0, 4999]},
            {"media_window_ms": [0, 5001]},
            {"media_window_ms": [0, 5000], "acoustic_segment_ms": 2500},
            {"media_window_ms": [0, 165000], "acoustic_segment_ms": 5000},
            {"acoustic_representation": "automatic"},
        ):
            with self.subTest(options=options), self.assertRaises(ValidationError):
                request(**options)
        request(media_window_ms=[5, 5005])
        request(media_window_ms=[5, 160005], acoustic_segment_ms=5000)
        other = request().model_copy(update={"capabilities": ["media_info"]})
        self.assertEqual(execute(other)["error"]["code"], "unsupported_combination")

    def test_preview_and_execution_no_silent_fallback(self):
        excluded = request(policy={"exclude_models": [acoustics.ENCODER]})
        node = preview(excluded)["planning"]["graph"][0]
        self.assertEqual(node["unavailable"], "model_excluded")
        self.assertEqual(execute(excluded)["error"]["code"], "model_excluded")
        self.assertEqual(
            execute(request(policy={"minimum_quality": "qualified"}))["error"]["code"],
            "quality_threshold",
        )
        self.assertEqual(execute(request())["error"]["code"], "model_unavailable")
        builtin = preview(request(acoustic_representation="texture"))["planning"][
            "graph"
        ][0]
        self.assertNotIn("provider", builtin)
        self.assertEqual(builtin["engine"], "acoustic-texture")

    def test_runtime_changes_are_distinct(self):
        versions = {"ctranslate2": "1", "faster-whisper": "2"}
        info = {"model": acoustics.ENCODER, "revision": "abc", "packages": versions}
        identity = acoustics.encoder_representation(info)
        for override in [{"revision": "xyz"}] + [
            {"packages": {**versions, k: "3"}} for k in versions
        ]:
            self.assertNotEqual(
                acoustics.encoder_representation({**info, **override}), identity
            )
        for override in (
            {"model": "other"},
            {"revision": None},
            {"packages": {**versions, "ctranslate2": None}},
        ):
            with self.assertRaises(PoolError):
                acoustics.encoder_representation({**info, **override})

    def test_worker_must_satisfy_requested_dimension_and_coverage(self):
        audio = request().inputs
        full = {"dimension": 512, "duration_seconds": 5, "vector": [1] + [0] * 511}
        validate("embed_acoustic", full, audio)
        for bad in (
            {"duration_seconds": 4.999},
            {"dimension": 58, "vector": [1] + [0] * 57},
            {"vector": [float("nan")] + [0] * 511},
            {"vector": [0] * 512},
        ):
            with self.assertRaises(PoolError):
                validate("embed_acoustic", {**full, **bad}, audio)
        with self.assertRaises(PoolError):
            validate("embed_acoustic", full, Inputs())


@unittest.skipUnless(
    os.getenv("MODEL_POOL_TEST_LIVE_MODELS") == "1", "needs local weights"
)
class LiveAcousticEncoder(unittest.TestCase):
    def test_encoder_keeps_interval_identity_and_loads_once(self):
        audio = signal((5, 9400), (5, 0), (5, 8000))
        opts = {"media_window_ms": [0, 15000], "acoustic_segment_ms": 5000}
        batch = project(request(audio, acoustic_gap_policy="report", **opts))
        self.assertEqual(batch["status"], "ok", batch.get("errors"))
        self.assertEqual(batch["execution"]["models_loaded"], 1)
        self.assertEqual(
            batch["coverage"]["gaps"],
            [
                {
                    "timestamp_start": 6.25,
                    "timestamp_end": 11.25,
                    "reason": "no_usable_signal",
                }
            ],
        )
        self.assertEqual(len(batch["items"]), 2)
        for item, begin in zip(batch["items"], (0, 10000), strict=True):
            individual = project(request(audio, media_window_ms=[begin, begin + 5000]))
            self.assertEqual(item, individual["items"][0])
            candidate = item["candidate"]
            self.assertEqual(
                candidate["embedding_processing"], acoustics.ENCODER_PROCESSING
            )
            self.assertEqual(candidate["model"], acoustics.ENCODER)
            projection = candidate["representation"]
            self.assertEqual(
                projection["representation_id"],
                acoustics.encoder_representation(batch["provenance"]),
            )
            self.assertEqual(projection["revision"], candidate["model_revision"])
            self.assertEqual((projection["dimension"], len(item["vector"])), (512, 512))
            self.assertAlmostEqual(sum(i * i for i in item["vector"]), 1, places=5)
        rejected = project(request(audio, **opts))
        self.assertNotIn("items", rejected)
        self.assertEqual(rejected["errors"][0]["code"], "empty_result")

    def test_no_padding_and_no_degradation_when_budget_tight(self):
        for req, code in (
            (request(signal((4, 3000))), "coverage_conflict"),
            (request(signal((5, 3000)), policy={"max_mib": 1024}), "resource_budget"),
            (request(signal((6, 3000))), "invalid_input"),
        ):
            result = project(req)
            self.assertNotIn("items", result)
            self.assertEqual(result["errors"][0]["code"], code)
