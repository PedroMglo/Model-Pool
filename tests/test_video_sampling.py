"""Video sampling and local clock alignment."""

import unittest
from importlib.util import find_spec

from model_pool_mcp.contracts import Inputs, PoolError, Request
from model_pool_mcp.decisions import decide
from model_pool_mcp.graph import contracts, validate
from model_pool_mcp.presentation import render
from model_pool_mcp.service import preview


class VideoSampling(unittest.TestCase):
    def test_instruction_language_is_separate_from_speech(self):
        for prompt, expected in (
            ("Transcreva a gravação.", "pt"),
            ("Transcrever o áudio em inglês.", "pt"),
            ("Transcrição", "pt"),
            ("Transcribe this Portuguese audio.", "en"),
            ("English transcript", "en"),
        ):
            with self.subTest(prompt=prompt):
                decision = decide(prompt, "wav", Inputs())
                self.assertEqual(decision.language, expected)
                self.assertEqual(decision.goals, ["transcribe"])

    def test_speech_between_samples_and_multiple_visual_sources(self):
        r = {
            "events": [
                {"at": 0, "ocr": "Start", "classified": [{"label": "car"}]},
                {"at": 4, "speech_indices": [1]},
                {"at": 5, "speech_indices": [1]},
                {"at": 6, "ocr": "End"},
            ],
            "transcribed": [
                {"start": 1, "end": 2, "text": "first"},
                {"start": 3, "end": 6, "text": "second"},
            ],
            "speech_language": "pt",
        }
        for i, label, warning in (
            (0, "Fala", "Confirma"),
            (1, "Speech", "Check Portuguese"),
        ):
            answer = render(
                "analyze_video",
                r,
                lambda *args, index=i: args[index],
                None,
                rank_fusion=False,
            )
            self.assertEqual(answer.count(label + " · "), 2)
            self.assertIn(warning, answer)
            self.assertNotIn("JPEG", answer)
            self.assertRegex(
                answer, r"(?s)Start.*car.*1\.00s .*first.*3\.00s .*second.*End"
            )

    def test_single_track_order_and_frame_privacy(self):
        def display(goal, events):
            return render(
                goal, {"events": events}, lambda pt, en: en, None, rank_fusion=False
            )

        self.assertEqual(
            display("visual", [{"at": 4, "cosine": 0.8}, {"at": 2, "cosine": 0}]),
            "4s 0.8\n2s 0",
        )
        self.assertEqual(
            display("frames", [{"at": 1, "jpeg_b64": "private"}]), "1s JPEG"
        )
        self.assertIn(
            "no recognised content", display("analyze_video", [{"at": 1, "ocr": ""}])
        )

    def test_preview_and_contract(self):
        self.assertIn("uniform", contracts()["analyze_video"]["video_sampling"])
        self.assertEqual(Inputs().video_sampling, "adaptive")
        with self.assertRaises(ValueError):
            Inputs(video_sampling="random")
        out = preview(
            Request(
                capabilities=["analyze_video"],
                inputs={
                    "file_type": "mp4",
                    "file_b64": "AAAA",
                    "video_sampling": "uniform",
                },
                policy={"exclude": ["detect_objects"]},
            )
        )
        self.assertEqual(out["status"], "preview")
        graph = out["planning"]["graph"]
        self.assertEqual(graph[0]["video_sampling"], "uniform")
        self.assertNotIn("detect_objects", [node["capability"] for node in graph])
        self.assertEqual(out["execution"]["steps"], [])

    @unittest.skipUnless(find_spec("numpy"), "optional video")
    def test_uniform_retains_late_samples(self):
        from model_pool_mcp.media import MAX_EVENTS, sample_frame

        def sample(mode):
            events = []
            for at in range(120):
                if len(events) < MAX_EVENTS and sample_frame(
                    events, at, True, 120, mode
                ):
                    events.append({"at": at})
            return [e["at"] for e in events]

        self.assertEqual(sample("adaptive"), list(range(24)))
        self.assertEqual(sample("uniform"), list(range(0, 120, 5)))
        self.assertFalse(sample_frame([{"at": 1}], 1.9, False, 120, "adaptive"))

    def test_misaligned_speech_is_rejected(self):
        data = Inputs(video_seconds=10)
        value = {
            "sampling": {"mode": "adaptive", "span_seconds": 10, "limit": 24},
            "transcribed": [{"start": 1, "end": 2, "text": "example"}],
            "events": [
                {"at": 1, "speech_indices": [0]},
                {"at": 2, "speech_indices": []},
            ],
        }
        validate("analyze_video", value, data)
        for event in (
            {"at": 2, "speech_indices": [0]},
            {"at": 1, "speech_indices": [0]},
            {"at": 10, "speech_indices": []},
        ):
            value["events"][-1] = event
            with self.assertRaises(PoolError):
                validate("analyze_video", value, data)
