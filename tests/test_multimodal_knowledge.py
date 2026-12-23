import base64
import io
import os
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from model_pool_mcp.contracts import Request
from model_pool_mcp.errors import PoolError
from model_pool_mcp.knowledge import ProviderRegistry, compose
from model_pool_mcp.knowledge_contracts import (
    Candidate,
    KnowledgeRequest,
    Ranking,
    SearchFilter,
    SearchRequest,
    SourceReference,
)
from model_pool_mcp.media import sample_frame
from model_pool_mcp.media_evidence import MediaEvidenceRequest, observe_media
from model_pool_mcp.service import execute

VISUAL = {"representation_id": "clip:test", "revision": "a", "dimension": 3}
TEXT = {"representation_id": "text:test", "revision": "b", "dimension": 3}
FRAME = {
    "id": "frame",
    "source": {
        "source_id": "clip",
        "modality": "video",
        "timestamp_start": 3.24,
        "segment_id": "f1",
    },
    "representation": VISUAL,
    "derivation": "direct_observation",
}
SPEECH = {
    "id": "speech",
    "text": "The lift is controlled by a red button.",
    "source": {
        "source_id": "clip",
        "modality": "video",
        "timestamp_start": 3.12,
        "timestamp_end": 4.65,
        "segment_id": "a1",
    },
    "derivation": "transcript",
    "representation": TEXT,
    "related_ids": ["frame"],
}


def ranking(name, rep, *items):
    return {
        "id": name,
        "channel": "dense",
        "representation": rep,
        "hits": [{"candidate": item, "raw_score": 0.25} for item in items],
    }


def providers(*, fail=None):
    class FixtureProvider:
        def __init__(self, key, rep, candidate):
            self.key, self.rep, self.candidate = key, rep, candidate
            self.requests = []

        def describe(self):
            from model_pool_mcp.knowledge_contracts import ProviderDescription

            return ProviderDescription(
                id=self.key,
                strategies=["dense", "lexical", "hybrid"],
                representation=self.rep,
            )

        def search(self, request):
            self.requests.append(request)
            if self.key == fail:
                raise PoolError("provider_timeout", "Fixture timeout")
            return [Ranking.model_validate(ranking("dense", self.rep, self.candidate))]

    return (
        FixtureProvider("vision", VISUAL, FRAME),
        FixtureProvider("speech", TEXT, SPEECH),
    )


def searches():
    return [
        {
            "id": name,
            "provider_id": provider,
            "search": {
                "strategy": "dense",
                "vector": {"representation": rep, "values": [1, 0, 0]},
                "filters": {"time_window": {"start": 3.24, "end": 4}},
            },
        }
        for name, provider, rep in (
            ("frames", "vision", VISUAL),
            ("words", "speech", TEXT),
        )
    ]


class MultimodalContracts(unittest.TestCase):
    def test_multi_provider_fuses_ordinal_ranks_and_preserves_receipts(self):
        vision, speech = providers()
        request = KnowledgeRequest(searches=searches(), fusion="independent_rankings")
        out = compose(request, ProviderRegistry([vision, speech]))
        self.assertEqual(out["mode"], "provider")
        self.assertEqual(out["method"], "rrf")
        self.assertEqual(set(out["retrieval_order"]), {"frame", "speech"})
        self.assertEqual(
            out["stages"]["retrieval"]["list_sizes"],
            {
                "frames:dense": 1,
                "words:dense": 1,
            },
        )
        self.assertEqual(
            out["stages"]["retrieval"]["searches"]["words"]["provider_id"], "speech"
        )

    def test_multi_provider_preflight_never_queries_wrong_routes(self):
        vision, speech = providers()
        registry = ProviderRegistry([vision, speech])
        routes = searches()
        with self.assertRaises(PoolError) as err:
            compose(KnowledgeRequest(searches=routes), registry)
        self.assertEqual(err.exception.code, "representation_mismatch")
        routes[1]["provider_id"] = "missing"
        with self.assertRaises(PoolError) as err:
            compose(
                KnowledgeRequest(searches=routes, fusion="independent_rankings"),
                registry,
            )
        self.assertEqual(err.exception.code, "provider_unavailable")
        self.assertFalse(vision.requests or speech.requests)

    def test_multi_provider_keeps_evidence_on_timeout(self):
        req = KnowledgeRequest(searches=searches(), fusion="independent_rankings")
        out = compose(req, ProviderRegistry(providers(fail="speech")))
        self.assertEqual(out["status"], "partial")
        self.assertEqual(out["retrieval_order"], ["frame"])
        self.assertEqual(
            out["stages"]["retrieval"]["searches"]["words"]["code"], "provider_timeout"
        )

    def test_time_window_matches_points_and_intervals_with_half_open_bounds(self):
        frame, speech = Candidate(**FRAME), Candidate(**SPEECH)
        self.assertTrue(
            SearchFilter(time_window={"start": 3.24, "end": 4}).matches(frame)
        )
        self.assertFalse(
            SearchFilter(time_window={"start": 0, "end": 3.24}).matches(frame)
        )
        self.assertTrue(
            SearchFilter(time_window={"start": 3.24, "end": 4}).matches(speech)
        )
        self.assertFalse(
            SearchFilter(time_window={"start": 4.65, "end": 5}).matches(speech)
        )
        self.assertFalse(
            SearchFilter(time_window={"start": 0, "end": 5}).matches(
                Candidate(id="document", text="text", source={"source_id": "doc"})
            )
        )
        with self.assertRaises(ValidationError):
            SearchFilter(time_window={"start": 5, "end": 5})

    def test_explicit_rank_only_fusion(self):
        rankings = [ranking("visual", VISUAL, FRAME), ranking("text", TEXT, SPEECH)]
        with self.assertRaises(PoolError) as err:
            compose(KnowledgeRequest(rankings=rankings), ProviderRegistry())
        self.assertEqual(err.exception.code, "representation_mismatch")
        output = compose(
            KnowledgeRequest(
                rankings=rankings,
                fusion="independent_rankings",
            ),
            ProviderRegistry(),
        )
        self.assertEqual(output["method"], "rrf")
        items = {item["candidate"]["id"]: item for item in output["hits"]}
        self.assertNotIn("text", items["frame"]["candidate"])
        self.assertEqual(items["speech"]["candidate"]["source"]["timestamp_end"], 4.65)
        self.assertEqual(items["frame"]["source_ranks"][0]["representation"], VISUAL)
        self.assertEqual(items["speech"]["source_ranks"][0]["representation"], TEXT)

    def test_same_candidate_can_declare_two_independent_spaces(self):
        ranks = [
            ranking("visual", VISUAL, FRAME),
            ranking(
                "other",
                TEXT,
                {
                    **FRAME,
                    "representation": TEXT,
                    "embedding_processing": "another-space",
                },
            ),
        ]
        out = compose(
            KnowledgeRequest(rankings=ranks, fusion="independent_rankings"),
            ProviderRegistry(),
        )
        item = out["hits"][0]
        self.assertNotIn("representation", item["candidate"])
        self.assertEqual(
            {
                row["representation"]["representation_id"]
                for row in item["source_ranks"]
            },
            {"clip:test", "text:test"},
        )

    def test_supplied_ranks_cannot_overwrite_the_frame_encoder(self):
        primary = {**FRAME, "model": "camera-encoder", "model_revision": "a"}
        second = {**FRAME, "model": "comparison", "model_revision": "b"}
        dense = ranking("visual", VISUAL, primary)

        def replay(other, swap, channel):
            entry = {"id": "aux", "channel": channel, "hits": [{"candidate": other}]}
            return compose(
                KnowledgeRequest(
                    rankings=[entry, dense] if swap else [dense, entry],
                    fusion="independent_rankings",
                ),
                ProviderRegistry(),
            )

        for swap in (True, False):
            for channel in ("provided", "lexical"):
                for conflicting in (second, {**second, "representation": None}):
                    with self.assertRaises(PoolError) as raised:
                        replay(conflicting, swap, channel)
                    self.assertEqual(raised.exception.code, "candidate_conflict")
                out = replay({**second, "representation": TEXT}, swap, channel)
                item = out["hits"][0]
                self.assertNotIn("model", item["candidate"])
                self.assertNotIn("representation", item["candidate"])
                ranks = {r["ranking"]: r for r in item["source_ranks"]}
                self.assertEqual(ranks["visual"]["model"], "camera-encoder")
                self.assertEqual(ranks["aux"]["model_revision"], "b")
                self.assertNotIn("representation", ranks["aux"])
                self.assertEqual(ranks["aux"]["indexed_representation"], TEXT)

    def test_nli_only_receives_verified_textual_derivative_contract(self):
        fixture = {
            "status": "ok",
            "result": {
                "relations": [
                    {
                        "relation": "entailment",
                        "scores": {
                            "entailment": 0.9,
                            "neutral": 0.06,
                            "contradiction": 0.04,
                        },
                    },
                ]
            },
            "operations": [{"provenance": {}, "elapsed_ms": 1, "peak_tree_rss_kib": 1}],
        }
        rank = {
            "id": "visual-search",
            "channel": "provided",
            "hits": [
                {"candidate": FRAME},
                {
                    "candidate": {
                        **FRAME,
                        "id": "label",
                        "text": "red button",
                        "derivation": "detection",
                    }
                },
                {"candidate": SPEECH},
            ],
        }
        with patch("model_pool_mcp.knowledge.execute", return_value=fixture) as worker:
            out = compose(
                KnowledgeRequest(
                    rankings=[rank],
                    claims=[
                        {"id": "test", "text": "There is a red lift control."},
                    ],
                ),
                ProviderRegistry(),
            )
        inputs = worker.call_args.args[0].inputs
        self.assertEqual(
            [pair.evidence for pair in inputs.claim_pairs], [SPEECH["text"]]
        )
        self.assertEqual(out["claims"][0]["checks"][0]["basis"], "transcript")
        self.assertEqual(out["claims"][0]["support"], ["speech"])
        self.assertEqual(
            out["stages"]["nli"]["excluded_candidates"], ["frame", "label"]
        )

    def test_visual_only_evidence_abstains_without_worker(self):
        rank = ranking("visual", VISUAL, FRAME)
        with patch("model_pool_mcp.knowledge.execute") as worker:
            out = compose(
                KnowledgeRequest(
                    query="Is that a lift?",
                    rerank=True,
                    rankings=[rank],
                    claims=[{"id": "question", "text": "That is a lift."}],
                ),
                ProviderRegistry(),
            )
        worker.assert_not_called()
        self.assertEqual(out["stages"]["rerank"]["code"], "no_textual_evidence")
        self.assertEqual(out["stages"]["nli"]["code"], "no_textual_evidence")
        self.assertTrue(out["abstained"])

    def test_bounds_and_dense_image_query(self):
        with self.assertRaises(ValidationError):
            SourceReference(modality="video", timestamp_start=3, timestamp_end=2)
        with self.assertRaises(ValidationError):
            SourceReference(modality="image", timestamp_start=3)
        with self.assertRaises(ValidationError):
            Candidate(**{**FRAME, "text": "image caption", "derivation": None})
        vector = {
            "representation": VISUAL,
            "modality": "image",
            "values": [0.2, 0.1, 0.4],
        }
        self.assertIsNone(SearchRequest(strategy="dense", vector=vector).query)
        with self.assertRaises(ValidationError):
            SearchRequest(strategy="hybrid", vector=vector)

    def test_projection_preserves_time_derivation_model_and_links(self):
        source = {"source_id": "movie", "modality": "video", "timestamp_start": 20}
        request = MediaEvidenceRequest(
            source=source,
            analysis={
                "capabilities": ["analyze_video"],
                "inputs": {"file_type": "mp4", "file_b64": "AAAA"},
            },
        )
        result = {
            "events": [
                {
                    "at": 1.4,
                    "speech_indices": [0],
                    "ocr": "ENTRY",
                    "observed": {"mean_rgb_change": 0.2},
                    "vector": [1, 0, 0],
                }
            ],
            "transcribed": [
                {"start": 0.2, "end": 1.5, "text": "This is the entrance."}
            ],
            "speech_language": "en",
            "cuts": [1.4],
            "frame_representation": VISUAL,
            "frame_processing": "center_crop",
        }
        components = {
            "ocr": {"id": "tesseract", "revision": "r3"},
            "transcribe": {"id": "whisper", "revision": "r4"},
        }
        with patch(
            "model_pool_mcp.media_evidence.execute",
            return_value={
                "status": "ok",
                "result": result,
                "execution": {},
                "operations": [
                    {
                        "capability": "analyze_video",
                        "provenance": {"components": components},
                    }
                ],
            },
        ):
            out = observe_media(request)
        speech, frame, ocr, cut = [item["candidate"] for item in out["items"]]
        self.assertEqual(speech["source"]["timestamp_end"], 21.5)
        self.assertEqual(speech["model_revision"], "r4")
        self.assertEqual(frame["source"]["timestamp_start"], 21.4)
        self.assertEqual(frame["related_ids"], [speech["id"]])
        self.assertEqual(frame["representation"], VISUAL)
        self.assertEqual(ocr["related_ids"], [frame["id"]])
        self.assertEqual(ocr["model"], "tesseract")
        self.assertEqual(cut["derivation"], "model_inference")

    def test_image_ocr_projects_worker_coverage_instead_of_page_summary(self):
        request = MediaEvidenceRequest(
            source={"source_id": "poster", "modality": "image"},
            analysis={"capabilities": ["ocr"], "inputs": {}},
        )
        op = {
            "capability": "ocr",
            "provenance": {"model": "reader", "revision": "r3"},
            "result": {"text": "Entrada", "truncated": True},
        }
        out = {
            "status": "ok",
            "operations": [op],
            "execution": {},
            "result": {"pages": [{"page": 1, "text": "Entrada"}]},
        }
        with patch("model_pool_mcp.media_evidence.execute", return_value=out):
            observed = observe_media(request)
            self.assertTrue(observed["coverage"]["truncated"])
            candidate = observed["items"][0]["candidate"]
            self.assertEqual(candidate["text"], "Entrada")
            self.assertEqual(candidate["quality"], {"truncated": "true"})
            self.assertEqual(candidate["derivation"], "ocr")
            self.assertEqual(candidate["model_revision"], "r3")
            op["capability"] = "read_page"
            with self.assertRaises(PoolError) as failed:
                observe_media(request)
            self.assertEqual(failed.exception.code, "invalid_output")

    def test_scene_representation_is_linked_and_source_local(self):
        request = MediaEvidenceRequest(
            source={"source_id": "clip", "modality": "video", "timestamp_start": 100},
            analysis={"capabilities": ["analyze_video"], "inputs": {}},
            include_scene_evidence=True,
        )
        result = {
            "events": [
                {
                    "at": 1.0,
                    "observed": {"mean_rgb_change": 0.1},
                    "speech_indices": [],
                    "vector": [1.0, 0.0, 0.0],
                }
            ],
            "transcribed": [],
            "speech_language": None,
            "cuts": [3.0],
            "frame_representation": VISUAL,
            "frame_processing": "center_crop",
            "sampling": {"span_seconds": 8.0},
            "video_coverage": {"start": 0.5, "end": 6.0},
            "truncated": False,
            "metadata": {"duration": 8.0},
        }
        operation = {"capability": "analyze_video", "provenance": {}}
        with patch(
            "model_pool_mcp.media_evidence.execute",
            return_value={
                "status": "ok",
                "result": result,
                "execution": {},
                "operations": [operation],
            },
        ):
            out = observe_media(request)
        frames = [
            row
            for row in out["items"]
            if row["candidate"]["derivation"] == "direct_observation"
        ]
        scene, gap = [
            row
            for row in out["items"]
            if row["candidate"]["quality"].get("interval_signal")
        ]
        self.assertEqual(
            scene["candidate"]["related_ids"], [frames[0]["candidate"]["id"]]
        )
        self.assertEqual(scene["candidate"]["source"]["timestamp_start"], 100.5)
        self.assertEqual(scene["candidate"]["source"]["timestamp_end"], 103)
        self.assertEqual(scene["candidate"]["representation"], VISUAL)
        self.assertEqual(gap["candidate"]["quality"]["coverage"], "no_sampled_frame")
        self.assertEqual(gap["candidate"]["source"]["timestamp_end"], 106)
        self.assertNotIn("vector", gap)

    def test_scene_sampling_is_independent_from_periodic_probes(self):
        events = [{"at": 0.0}]
        self.assertTrue(sample_frame([], 0, False, 8, "scene"))
        self.assertFalse(sample_frame(events, 5, False, 8, "scene"))
        self.assertTrue(sample_frame(events, 5, True, 8, "scene"))


@unittest.skipUnless(
    os.getenv("MODEL_POOL_TEST_LIVE_MODELS") == "1", "Needs installed CLIP"
)
class MultimodalWorkers(unittest.TestCase):
    def test_real_image_ocr_projection(self):
        from PIL import Image, ImageDraw, ImageFont

        image = Image.new("RGB", (850, 200), "white")
        ImageDraw.Draw(image).text(
            (35, 44),
            "MODEL POOL TEST",
            fill="black",
            font=ImageFont.load_default(size=74),
        )
        png = io.BytesIO()
        image.save(png, format="PNG")
        result = observe_media(
            MediaEvidenceRequest(
                source={"source_id": "sign", "modality": "image"},
                analysis={
                    "capabilities": ["ocr"],
                    "language": "en",
                    "inputs": {
                        "file_type": "png",
                        "file_b64": base64.b64encode(png.getvalue()).decode(),
                    },
                },
            )
        )
        self.assertEqual(result["status"], "ok", result["errors"])
        self.assertFalse(result["coverage"]["truncated"])
        candidate = result["items"][0]["candidate"]
        self.assertIn("MODEL POOL TEST", candidate["text"])
        self.assertTrue(candidate["model_revision"])

    def test_silence_returns_empty_bounded_speech_activity(self):
        import wave
        from importlib.util import find_spec

        if not find_spec("av") or not find_spec("faster_whisper"):
            self.skipTest("Needs PyAV and Faster Whisper")
        audio = io.BytesIO()
        with wave.open(audio, "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            stream.writeframes(bytes(32000))
        request = MediaEvidenceRequest(
            source={"source_id": "silent-window", "modality": "audio"},
            analysis={
                "capabilities": ["detect_speech_activity"],
                "inputs": {
                    "file_type": "wav",
                    "file_b64": base64.b64encode(audio.getvalue()).decode(),
                },
            },
        )
        out = observe_media(request)
        self.assertEqual(out["status"], "ok", out["errors"])
        self.assertEqual(out["items"], [])
        self.assertEqual(out["coverage"]["duration_seconds"], 1)
        self.assertTrue(out["provenance"]["revision"])

    def test_acoustic_media_uses_a_bounded_source_window(self):
        import math
        import struct
        import wave
        from importlib.util import find_spec

        if not find_spec("av") or not find_spec("numpy"):
            self.skipTest("Needs PyAV and NumPy")

        def signed_wave(seconds):
            output = io.BytesIO()
            with wave.open(output, "wb") as stream:
                stream.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
                stream.writeframes(
                    b"".join(
                        struct.pack(
                            "<h", int(12000 * math.sin(i * 2 * math.pi * 440 / 8000))
                        )
                        for i in range(8000 * seconds)
                    )
                )
            return base64.b64encode(output.getvalue()).decode()

        def examine(seconds, quality="experimental"):
            return observe_media(
                MediaEvidenceRequest(
                    source={
                        "source_id": "local-signal",
                        "modality": "audio",
                        "timestamp_start": 20,
                    },
                    analysis={
                        "capabilities": ["embed_acoustic"],
                        "inputs": {
                            "file_type": "wav",
                            "file_b64": signed_wave(seconds),
                        },
                        "policy": {"minimum_quality": quality},
                    },
                )
            )

        out = examine(1)
        self.assertEqual(out["status"], "ok", out["errors"])
        row = out["items"][0]
        candidate = row["candidate"]
        self.assertEqual(candidate["representation"]["dimension"], 58)
        self.assertEqual(candidate["representation"]["revision"], "1")
        self.assertEqual(candidate["source"]["timestamp_start"], 20)
        self.assertAlmostEqual(candidate["source"]["timestamp_end"], 21)
        self.assertAlmostEqual(sum(value * value for value in row["vector"]), 1)
        self.assertEqual(examine(6)["errors"][0]["code"], "invalid_input")
        self.assertEqual(
            examine(1, "qualified")["errors"][0]["code"], "quality_threshold"
        )

    def test_clip_text_encoder_is_compatible_with_image_encoder(self):
        from PIL import Image

        data = io.BytesIO()
        Image.new("RGB", (240, 240), "blue").save(data, format="PNG")
        query = "a blue rectangle"
        text = execute(
            Request(
                capabilities=["embed_visual_query"],
                language="en",
                inputs={"query": query},
            )
        )
        image = execute(
            Request(
                capabilities=["embed_image"],
                language="en",
                inputs={
                    "query": query,
                    "file_type": "png",
                    "file_b64": base64.b64encode(data.getvalue()).decode(),
                },
            )
        )
        self.assertEqual(text["status"], "ok", text.get("error"))
        self.assertEqual(image["status"], "ok", image.get("error"))
        textual, visual = text["result"], image["result"]
        self.assertEqual(textual["representation_id"], visual["representation_id"])
        self.assertAlmostEqual(
            sum(
                a * b for a, b in zip(textual["vector"], visual["vector"], strict=True)
            ),
            visual["similarity"],
            places=5,
        )

    def test_video_scene_projection_uses_real_frame_vector(self):
        import shutil
        import subprocess
        import tempfile
        from pathlib import Path

        from PIL import Image, ImageDraw, ImageFont

        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg required to create the local clip")
        with tempfile.TemporaryDirectory() as working:
            folder = Path(working)
            frame = Image.new("RGB", (880, 500), "white")
            ImageDraw.Draw(frame).text(
                (100, 160),
                "ENTRANCE",
                fill="black",
                font=ImageFont.load_default(size=60),
            )
            frame.save(folder / "frame.png")
            clip = folder / "video.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-loop",
                    "1",
                    "-framerate",
                    "12",
                    "-i",
                    folder / "frame.png",
                    "-t",
                    "3",
                    "-c:v",
                    "mpeg4",
                    clip,
                ],
                check=True,
            )
            payload = base64.b64encode(clip.read_bytes()).decode()
        out = observe_media(
            MediaEvidenceRequest(
                source={"source_id": "fixture-movie", "modality": "video"},
                analysis={
                    "capabilities": ["analyze_video"],
                    "language": "en",
                    "inputs": {
                        "file_type": "mp4",
                        "file_b64": payload,
                        "video_embeddings": True,
                        "video_sampling": "scene",
                        "video_cut_mode": "sensitive",
                        "video_ocr_region": [0.05, 0.2, 0.55, 0.75],
                    },
                },
                include_scene_evidence=True,
            )
        )
        self.assertEqual(out["status"], "ok", out["errors"])
        frame, scene = [row for row in out["items"] if "vector" in row]
        self.assertEqual(frame["vector"], scene["vector"])
        self.assertEqual(scene["candidate"]["related_ids"], [frame["candidate"]["id"]])
        self.assertGreater(scene["candidate"]["source"]["timestamp_end"], 2.8)
        self.assertEqual(out["coverage"]["sampling"]["cut_mode"], "sensitive")
        ocr = next(
            item["candidate"]
            for item in out["items"]
            if item["candidate"]["derivation"] == "ocr"
        )
        self.assertIn("ENTRANCE", ocr["text"].upper())
        self.assertEqual(ocr["source"]["region"]["xyxy"], (0.05, 0.2, 0.55, 0.75))
