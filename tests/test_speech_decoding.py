"""Speech decoding policy is visible and independent of the model default."""

import os
import tempfile
import unittest
import wave
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from model_pool_mcp.contracts import Policy, PoolError, Request
from model_pool_mcp.graph import contracts, validate
from model_pool_mcp.policy import fingerprint, limits
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import RepeatedSpeech, execute, preview
from model_pool_mcp.speech_quality import rapid_repetition


class SpeechDecoding(unittest.TestCase):
    def test_preview_modes(self):
        for cap in ("transcribe", "analyze_video"):
            self.assertIn("fixed", contracts()[cap]["speech_decoding"])
            self.assertIn("speech_repetition_guard", contracts()[cap])
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            for mode in ("adaptive", "fixed"):
                req = Request(
                    capabilities=["transcribe"],
                    language="en",
                    inputs={
                        "file_type": "wav",
                        "file_b64": "AAAA",
                        "speech_decoding": mode,
                    },
                )
                out = preview(req)
                self.assertEqual(out["status"], "preview")
                self.assertFalse(out["execution"]["steps"])
                self.assertEqual(out["planning"]["graph"][-1]["speech_decoding"], mode)
                self.assertNotIn(
                    "speech_repetition_guard", out["planning"]["graph"][-1]
                )
                protected = req.model_copy(
                    update={
                        "inputs": req.inputs.model_copy(
                            update={"speech_repetition_guard": True}
                        )
                    }
                )
                self.assertTrue(
                    preview(protected)["planning"]["graph"][-1][
                        "speech_repetition_guard"
                    ]
                )

    def test_loops_across_segments(self):
        first = {"start": 0, "end": 1, "text": "Blue sail! " * 8}
        second = {"start": 1, "end": 2, "text": "blue SAIL. " * 8}
        self.assertTrue(rapid_repetition([first, second]))
        self.assertFalse(rapid_repetition([first]))
        self.assertFalse(rapid_repetition([first, dict(second, start=3, end=4)]))
        self.assertFalse(rapid_repetition([]))

    def test_punctuation_is_not_a_transcript(self):
        def segment(text):
            return {"text": text, "start": 0.1, "end": 0.8}

        for text in (")" * 250, "...", "♫ 🎵", " \u200b "):
            with self.assertRaises(PoolError) as error:
                validate("transcribe", {"segments": [segment(text)]})
            self.assertEqual(error.exception.code, "empty_result")
        for text in ("Já!", "三", "17", "مرحبا"):
            validate("transcribe", {"segments": [segment(text), segment("!")]})

    def test_external_thread_ceiling(self):
        with patch.dict(os.environ, MODEL_POOL_THREADS="4", OMP_THREAD_LIMIT="1"):
            self.assertEqual(limits(Policy())["threads"], 1)
            pinned = fingerprint()
            os.environ["OMP_THREAD_LIMIT"] = "128"
            self.assertNotEqual(pinned, fingerprint())
            self.assertEqual(limits(Policy())["threads"], 4)
            self.assertEqual(limits(Policy(max_threads=2))["threads"], 2)
            os.environ["OMP_THREAD_LIMIT"] = "0"
            with self.assertRaises(PoolError):
                limits(Policy())

    def test_density_alone_is_insufficient(self):
        words = " ".join(str(i) for i in range(100))
        self.assertFalse(rapid_repetition([{"start": 0, "end": 2, "text": words}]))
        phrase = " ".join(str(i) for i in range(11)) + " "
        self.assertFalse(rapid_repetition([{"start": 0, "end": 2, "text": phrase * 3}]))
        self.assertTrue(rapid_repetition([{"start": 0, "end": 2, "text": phrase * 4}]))

    @unittest.skipUnless(
        all(find_spec(k) for k in ("av", "numpy", "faster_whisper")),
        "requires speech dependencies",
    )
    def test_fixed_temperature_preserves_regional_options(self):
        from model_pool_mcp.media import speech

        with (
            tempfile.TemporaryDirectory() as folder,
            patch("faster_whisper.WhisperModel") as factory,
        ):
            model = factory.return_value
            model.transcribe.return_value = ([], SimpleNamespace(language="en"))
            audio = Path(folder) / "silence.wav"
            with wave.open(str(audio), "wb") as stream:
                stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                stream.writeframes(bytes(32000))
            for fixed, provider in [
                (False, "whisper-base"),
                (True, "whisper-base"),
                (False, "whisper-ep-x"),
            ]:
                speech(audio, Path(folder), "en", 1, 1, provider=provider, fixed=fixed)
                args = model.transcribe.call_args.kwargs
                if fixed or provider == "whisper-ep-x":
                    self.assertEqual(args["temperature"], 0)
                else:
                    self.assertNotIn("temperature", args)
                self.assertEqual(
                    args.get("beam_size"), 1 if provider == "whisper-ep-x" else None
                )
                self.assertTrue(factory.call_args.kwargs["local_files_only"])
            segment = SimpleNamespace(start=0, end=1, text="word " * 45)
            model.transcribe.return_value = ([segment], SimpleNamespace(language="en"))
            self.assertEqual(
                speech(audio, Path(folder), "en", 1, 1)[0][0]["text"], segment.text
            )
            with self.assertRaises(PoolError) as refusal:
                speech(audio, Path(folder), "en", 1, 1, guard=True)
            self.assertEqual(refusal.exception.code, "speech_repetition")


class SpeechRecovery(unittest.TestCase):
    def setUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                MODEL_POOL_HOME=self.home,
                XDG_RUNTIME_DIR=self.home,
                MODEL_POOL_PT_UPGRADE="1",
                MODEL_POOL_RESERVE_MIB="0",
            )
        )
        self.enterContext(
            patch("model_pool_mcp.service.available_mib", return_value=8000)
        )
        self.installed = self.enterContext(
            patch(
                "model_pool_mcp.service.installed", return_value={"revision": "e" * 40}
            )
        )
        self.step = self.enterContext(patch("model_pool_mcp.service._run_step"))
        self.enterContext(
            patch("model_pool_mcp.service.find_spec", return_value=object())
        )
        self.inputs = {
            "query": "que",
            "speech_decoding": "fixed",
            "speech_repetition_guard": True,
            "speech_recovery": "pt_small",
        }
        self.audio = {"file_type": "wav", "file_b64": "AAAA"}

    def request(self, caps=None, *, language="pt", token=None, **policy):
        return Request(
            capabilities=caps or ["transcribe", "literal"],
            language=language,
            file_ref=token,
            inputs={**self.inputs, **({} if token else self.audio)},
            policy=policy,
            allow_partial=True,
        )

    @staticmethod
    def refusal(model="whisper-base"):
        return RepeatedSpeech(model, "e" * 40, 100, 10)

    @staticmethod
    def accepted(model="whisper-small"):
        return {
            "capability": "transcribe",
            "provenance": {
                "model": model,
                "revision": "e" * 40,
                "engine": "ctranslate2-cpu",
                "speech_decoding": "fixed",
                "speech_repetition_guard": True,
            },
            "peak_tree_rss_kib": 200,
            "elapsed_ms": 20,
            "result": {
                "language": "pt",
                "segments": [{"text": "O que foi", "start": 0, "end": 1}],
                "limitations": [],
            },
        }

    def test_graph(self):
        plan = preview(self.request(max_steps=2))["planning"]
        self.assertFalse(plan["speech_recovery"]["review_fits_steps"])
        primary, review, literal = plan["graph"]
        self.assertEqual(primary["provider"]["id"], "whisper-base")
        self.assertEqual(review["provider"]["id"], "whisper-small")
        self.assertEqual(review["condition"], "speech_repetition")
        self.assertIn(review["id"], literal["depends_on"])
        self.assertIn(review["id"], plan["cost_review"]["conditional"])
        self.step.assert_not_called()

    def test_optional_cost_reserves_shared_literal_step(self):
        card = {"status": "experimental", "latency_ms": 700, "samples": 3}
        with patch("model_pool_mcp.service.profile", return_value=card):
            for caps in (["literal"], ["literal", "transcribe"], ["transcribe"]):
                req = self.request(caps, max_steps=2, max_seconds=1)
                plan = preview(req)["planning"]
                cost = plan["cost_review"]
                team = cost["with_review"]
                self.assertEqual(team["condition"], "speech_repetition")
                self.assertEqual(team["steps"], 2 + int("literal" in caps))
                self.assertEqual(team["additional_steps"], 1)
                self.assertEqual(
                    team["fits_steps"], plan["speech_recovery"]["review_fits_steps"]
                )
                self.assertEqual(cost["selected"]["profiled_ms"], 700)
                self.assertEqual(team["profiled_ms"], 1400)
                self.assertTrue(team["deadline_risk"])
            req = self.request(max_steps=2, exclude_models=["whisper-small"])
            team = preview(req)["planning"]["cost_review"]["with_review"]
            self.assertEqual(team["blockers"], ["step_budget", "model_excluded"])
            self.assertEqual(team["profiled_ms"], 700)
            self.assertFalse(team["deadline_risk"])
        self.step.assert_not_called()

    def test_accepted_shared_once(self):
        for caps in (
            ["transcribe", "literal"],
            ["literal", "transcribe"],
            ["literal"],
            ["transcribe"],
        ):
            self.step.reset_mock()
            self.step.side_effect = [self.refusal(), self.accepted()]
            out = execute(
                self.request(
                    caps,
                    max_steps=2 + int("literal" in caps),
                    include_intermediate=True,
                )
            )
            self.assertEqual(out["status"], "ok", out.get("error"))
            self.assertEqual(
                [
                    c.kwargs["options"]["speech_provider"]
                    for c in self.step.call_args_list
                ],
                ["whisper-base", "whisper-small"],
            )
            self.assertEqual(out["execution"]["models_loaded"], 2)
            self.assertEqual(
                out["execution"]["speech_recovery"]["decision"], "recovered"
            )
            self.assertEqual(out["execution"]["steps_used"], 2 + int("literal" in caps))
            self.assertEqual(
                out["operations"][0]["provenance"]["model"], "whisper-small"
            )
            self.assertEqual(
                sum(r["capability"] == "transcribe" for r in out["evidence"]), 1
            )
            if "literal" in caps:
                self.assertEqual(
                    out["result"].get("literal", out["result"])["count"], 1
                )

    def test_skip(self):
        for args, reason in [
            ({"max_steps": 2}, "step_budget"),
            ({"exclude_models": ["whisper-small"]}, "model_excluded"),
            ({}, "model_unavailable"),
        ]:
            if not args:
                self.installed.return_value = None
            self.step.reset_mock()
            self.step.side_effect = self.refusal()
            out = execute(self.request(**args))
            self.assertEqual(out["status"], "abstain", out.get("error"))
            self.assertEqual(out["execution"]["speech_recovery"]["reason"], reason)
            self.assertEqual(out["execution"]["models_loaded"], 1)
            self.assertNotIn("result", out)
            self.step.assert_called_once()

    def test_no_retry_unless_repeated(self):
        self.step.side_effect = [
            self.accepted("whisper-base"),
            PoolError("timeout", "timeout"),
        ]
        out = execute(self.request())
        self.assertEqual(out["execution"]["speech_recovery"]["decision"], "not_needed")
        self.step.assert_called_once()
        self.assertEqual(execute(self.request())["error"]["code"], "timeout")
        self.assertEqual(self.step.call_count, 2)

    def test_double_refusal(self):
        self.step.side_effect = [self.refusal(), self.refusal("whisper-small")]
        out = execute(self.request())
        self.assertEqual(out["status"], "abstain")
        self.assertEqual(out["execution"]["speech_recovery"]["decision"], "refused")
        self.assertEqual(out["execution"]["models_loaded"], 2)
        self.assertEqual(self.step.call_count, 2)
        self.assertNotIn("result", out)
        self.assertNotIn("evidence", out)

    def test_scope(self):
        for flag, value in (
            ("speech_decoding", "adaptive"),
            ("speech_repetition_guard", False),
        ):
            with self.assertRaises(ValueError), patch.dict(self.inputs, {flag: value}):
                self.request()
        for req in (
            self.request(language="en"),
            self.request(risk="critical"),
            self.request(["media_info"]),
        ):
            self.assertIn(
                execute(req)["error"]["code"],
                ("unsupported_combination", "independent_verification_unavailable"),
            )
        with patch.dict(self.audio, file_type="mp4"):
            self.assertEqual(
                execute(self.request())["error"]["code"], "unsupported_combination"
            )
        self.step.assert_not_called()

    def test_revocation(self):
        path = Path(self.home) / "clip.wav"
        path.write_bytes(b"private")
        token = grant(path)["file_ref"]

        def deny(*args, **kwargs):
            revoke(token)
            raise self.refusal()

        self.step.side_effect = deny
        out = execute(self.request(token=token))
        self.assertEqual(out["error"]["code"], "invalid_reference")
        self.assertNotIn("speech_recovery", out["execution"])
        self.assertNotIn("private", str(out))
        self.step.assert_called_once()

    def test_cancellation_between_decodes(self):
        from threading import Event

        stop = Event()

        def cancel(*args, **kwargs):
            stop.set()
            raise self.refusal()

        self.step.side_effect = cancel
        out = execute(self.request(), cancelled=stop)
        self.assertEqual(out["error"]["code"], "cancelled")
        self.assertNotIn("result", out)
        self.step.assert_called_once()

    def test_local_policy(self):
        self.step.side_effect = self.refusal()
        with patch.dict(os.environ, MODEL_POOL_PT_UPGRADE="0"):
            out = execute(self.request())
            self.assertEqual(
                out["execution"]["speech_recovery"]["reason"], "not_supported"
            )
        with patch.dict(os.environ, MODEL_POOL_MAX_STEPS="2"):
            out = execute(self.request(max_steps=3))
            self.assertEqual(
                out["execution"]["speech_recovery"]["reason"], "step_budget"
            )
        self.assertEqual(self.step.call_count, 2)


class AudioMetadata(unittest.TestCase):
    def setUp(self):
        from model_pool_mcp.contracts import AskRequest
        from model_pool_mcp.daily import ask

        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(os.environ, MODEL_POOL_HOME=home, XDG_RUNTIME_DIR=home)
        )
        self.enterContext(
            patch("model_pool_mcp.service.find_spec", return_value=object())
        )
        self.worker = self.enterContext(patch("model_pool_mcp.service._run_step"))
        self.info = {
            "duration_seconds": 1.5,
            "streams": [
                {
                    "type": "audio",
                    "codec": "vorbis",
                    "sample_rate_hz": 44100,
                    "channels": 2,
                }
            ],
        }
        self.worker.side_effect = lambda *a, **kw: {
            "capability": "media_info",
            "result": self.info,
            "provenance": {"engine": "pyav", "revision": "test"},
            "elapsed_ms": 10,
            "peak_tree_rss_kib": 100,
        }

        def query(text, fmt="oga"):
            return ask(
                AskRequest(
                    instruction=text,
                    inputs={"file_type": fmt, "file_b64": "AAAA"},
                    policy={"exclude": ["transcribe"], "max_steps": 1},
                    presentation="diagnostic",
                )
            )

        self.query = query

    def test_header_goals_share_evidence(self):
        out = self.query(
            "Quanto tempo dura? Indica a frequência de amostragem e o número de canais. Sem transcrever."
        )
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["execution"]["steps"], ["media_info"])
        self.assertEqual(out["execution"]["models_loaded"], 0)
        self.assertEqual(
            out["result_evidence"], {"duration": ["e0"], "metadata": ["e0"]}
        )
        self.assertIn("44100 Hz", out["answer"])
        self.assertIn("2 canais", out["answer"])
        self.worker.assert_called_once()

    def test_english_and_filename(self):
        out = self.query(
            "How many audio channels and what sampling frequency does transcribe.oga have?"
        )
        self.assertEqual(out["plan"]["steps"], ["metadata"])
        self.assertEqual(
            out["answer"], "1.500 s\nAudio · vorbis · 44100 Hz · 2 channels"
        )
        self.assertIn("oga", contracts()["media_info"]["formats"])
        self.assertIn("oga", contracts()["transcribe"]["formats"])

    def test_unknown_audio_never_fabricated(self):
        for stream in (
            {"type": "video", "codec": "h264"},
            {"type": "audio", "codec": "abc", "channels": None, "sample_rate_hz": None},
        ):
            self.info["streams"] = [stream]
            for prompt in ("What is the sample rate?", "Quantos canais de áudio?"):
                out = self.query(prompt, "mp4")
                self.assertNotEqual(out["status"], "ok")
                self.assertFalse(out.get("result"))
        self.assertEqual(self.query("List the streams.", "mp4")["status"], "ok")

    def test_malformed_stream_or_duration(self):
        validate("media_info", self.info)
        for field in ("channels", "sample_rate_hz"):
            for value in (0, -1, True, 1.5, "1"):
                broken = {**self.info["streams"][0], field: value}
                with self.assertRaises(PoolError):
                    validate("media_info", {"streams": [broken]})
        for duration in (-2, True, float("inf"), float("nan")):
            with self.assertRaises(PoolError):
                validate("media_info", {**self.info, "duration_seconds": duration})

    def test_decoder_alias_keeps_original_and_displays_format(self):
        stream = self.info["streams"][0]
        stream.update(codec="mp3float", canonical_codec="mp3")
        for prompt in ("Qual é o codec?", "What is the codec?"):
            out = self.query(prompt, "mp3")
            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["result"]["streams"], [stream])
            self.assertIn(" · mp3 · ", out["answer"])
            self.assertNotIn("mp3float", out["answer"])

    def test_canonical_codec_must_be_nonempty_when_supplied(self):
        for value in (None, False, 3, "", "  "):
            stream = {**self.info["streams"][0], "canonical_codec": value}
            with self.assertRaises(PoolError):
                validate("media_info", {"streams": [stream]})

    def test_canonical_name_comes_from_descriptor(self):
        from types import SimpleNamespace

        from model_pool_mcp.media import stream_info

        context = SimpleNamespace(
            name="decoder", codec=SimpleNamespace(canonical_name="format")
        )
        stream = SimpleNamespace(type="video", codec_context=context)
        self.assertEqual(
            stream_info(stream),
            {"type": "video", "codec": "decoder", "canonical_codec": "format"},
        )
        for name in ("decoder", None, ""):
            context.codec.canonical_name = name
            self.assertEqual(stream_info(stream), {"type": "video", "codec": "decoder"})

    def test_quoted_fields_do_not_request_metadata(self):
        out = self.query('Report duration for "sample rate".')
        self.assertEqual(out["plan"]["steps"], ["duration"])
        self.assertEqual(out["result"], {"duration_seconds": 1.5})
        self.assertNotIn("vorbis", out["answer"])

    def test_denied_metadata_blocks_shared_worker(self):
        out = self.query("Report duration without metadata.")
        self.assertEqual(out["error"]["code"], "excluded")
        self.worker.assert_not_called()
