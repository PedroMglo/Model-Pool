import os
import subprocess
import sys
import tempfile
import unittest
from importlib.util import find_spec
from unittest.mock import patch

from model_pool_mcp.auxiliary import assist, select
from model_pool_mcp.contracts import PoolError, Request
from model_pool_mcp.planner import plan
from model_pool_mcp.resources import supervise
from model_pool_mcp.service import execute
from model_pool_mcp.statistics import forecast, posterior


class Expansion(unittest.TestCase):
    def setUp(self):
        self.original_home = os.environ.get(
            "MODEL_POOL_HOME", os.path.expanduser("~/.local/share/model-pool-mcp")
        )
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, {"MODEL_POOL_HOME": tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def test_planner_specificity(self):
        for prompt, inputs, step in [
            ("vídeo com OCR e áudio", dict(file_type="mp4", file_b64="AAAA"), "analyze_video"),
            ("OCR PDF", dict(file_type="pdf", file_b64="AAAA"), "analyze_document"),
            ("classificação de intenção", dict(text="foo"), "classify_intent"),
            ("code embedding", dict(texts=["x"], embedding_role="query"), "embed_code"),
        ]:
            self.assertEqual(plan(Request(prompt=prompt, inputs=inputs)), [step])

    def test_partial_opt_in(self):
        req = Request(
            capabilities=["inspect_python", "classify"], inputs=dict(code="pass", text="x", labels=["cat"])
        )
        self.assertEqual(execute(req)["status"], "error")
        req.allow_partial = True
        out = execute(req)
        self.assertEqual(out["status"], "partial")
        self.assertEqual(out["errors"][0]["code"], "model_unavailable")
        self.assertEqual(out["operations"][0]["capability"], "inspect_python")

    def test_no_paths_or_model_selection(self):
        for field in ("path", "local_file", "local_video", "ollama_port", "model"):
            with self.assertRaises(ValueError):
                Request(inputs={field: "abc"})

    @unittest.skipUnless(find_spec("numpy"), "numpy extra")
    def test_rolling_seasonality(self):
        r = forecast(dict(values=[2, 10, 4] * 5, horizon=4, period=3))
        self.assertEqual(r["method"], "seasonal_naive")
        self.assertEqual(r["forecast"], [2, 10, 4, 2])
        with self.assertRaises(PoolError):
            forecast(dict(values=[1] * 5, horizon=1, period=5))

    @unittest.skipUnless(find_spec("scipy"), "math extra")
    def test_posterior(self):
        r = posterior([1, 0, 1, 1])
        self.assertAlmostEqual(r["mean"], 2 / 3)
        self.assertLess(r["interval_95"][0], r["mean"])
        with self.assertRaises(PoolError):
            posterior([1, 2])

    def test_reserve_breach_terminates_process(self):
        from model_pool_mcp.resources import WorkerBudget

        with patch("model_pool_mcp.resources.available_mib", return_value=5):
            worker = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(20)"],
                start_new_session=True,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            with self.assertRaises(WorkerBudget) as err:
                supervise(worker, "", 5, 512, 6)
            self.assertIsNotNone(worker.poll())
            self.assertEqual(err.exception.details["cause"], "reserve")
            self.assertEqual(err.exception.details["budget_mib"], 512)

    def test_monitor_large_stdin_and_deadline(self):
        def proc(code):
            return subprocess.Popen(
                [sys.executable, "-c", code],
                start_new_session=True,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )

        worker = proc("import sys,time; time.sleep(.2); print(len(sys.stdin.read()))")
        self.assertEqual(supervise(worker, "x" * 2000000, 5, 512, 0)[0].strip(), "2000000")
        for timeout, budget, reason in [(0.15, 512, "timeout"), (3, 0, "resource_budget")]:
            worker = proc("import time; time.sleep(20)")
            with self.assertRaises(PoolError) as err:
                supervise(worker, "", timeout, budget, 0)
            self.assertEqual(err.exception.code, reason)
            self.assertIsNotNone(worker.poll())

    @patch("model_pool_mcp.auxiliary.gpu", return_value={"free_mib": 6000})
    @patch("model_pool_mcp.auxiliary.available_mib", return_value=8192)
    def test_selection(self, *_):
        tags = [dict(name=n, size=500000000) for n in ("qwen3:0.6b", "qwen2.5-coder:0.5b", "unsafe:cloud")]
        self.assertEqual(select(tags, True, "en", 6000, 2048), tags[1])
        self.assertIsNone(select(tags, False, "pt", 512, 2048))
        self.assertIsNone(select([dict(tags[0], remote_host="remote")], False, "en", 6000, 2048))

    @patch.dict(os.environ, {"MODEL_POOL_OLLAMA_PORT": "11547"})
    @patch("model_pool_mcp.auxiliary.api")
    def test_assist_requires_need_and_references(self, api):
        op = [dict(capability="forecast", result={"forecast": [123]})]
        req = Request(inputs={}, assistance="auto")
        self.assertEqual(assist(req, op, 6000, 2048)["reason"], "specialist_sufficient")
        req.assistance = "synthesize"
        req.inputs.file_type = "pdf"
        self.assertEqual(assist(req, op, 6000, 2048)["status"], "skipped")
        api.assert_not_called()
        req.inputs.file_type = None
        api.return_value = {"models": []}
        with (
            patch("model_pool_mcp.auxiliary.select", return_value={"name": "qwen3:0.6b", "digest": "test"}),
            patch("model_pool_mcp.auxiliary.generate", return_value=({"answer": "x", "evidence": [1]}, {})),
        ):
            self.assertEqual(assist(req, op, 6000, 2048)["status"], "skipped")

    @patch.dict(os.environ, {"MODEL_POOL_OLLAMA_PORT": "11547"})
    @patch("model_pool_mcp.auxiliary.api", return_value={"models": []})
    @patch("model_pool_mcp.auxiliary.select", return_value={"name": "qwen3:0.6b", "digest": "test"})
    @patch("model_pool_mcp.auxiliary.generate", return_value=({"answer": "supported", "evidence": [0]}, {}))
    def test_ranking_alone_cannot_support_a_claim(self, *_):
        req = Request(inputs={}, assistance="auto")
        ops = [
            {"capability": "rerank", "result": {}},
            {"capability": "verify_claim", "result": {"relation": "neutral"}},
        ]
        self.assertEqual(assist(req, ops, 6000, 2048)["reason"], "missing_verification_reference")

    def test_rank_then_check(self):
        req = Request(
            capabilities=["verify_claim"], inputs={"claim": "C", "query": "Q", "passages": ["x", "y"]}
        )
        self.assertEqual(plan(req), ["rerank", "verify_claim"])
        with patch("model_pool_mcp.service.resolve"), patch("model_pool_mcp.service._run_step") as run:
            run.side_effect = [
                {"capability": "rerank", "result": {"ranking": [{"index": 1}]}},
                {"capability": "verify_claim", "result": {"limitations": []}, "provenance": {}},
            ]
            response = execute(req)
            self.assertEqual(response["operations"][1]["provenance"]["passage_index"], 1)
            self.assertEqual(run.call_args.args[1].inputs.evidence, "y")
            self.assertIsNone(req.inputs.evidence)

    @unittest.skipUnless(os.getenv("MODEL_POOL_LIVE") == "1", "requires full profile")
    def test_video_grid_and_vision(self):
        import base64
        from pathlib import Path

        from PIL import Image

        from model_pool_mcp.service import video_file
        from scripts.qualify import invoice_fixture

        with patch.dict(os.environ, {"MODEL_POOL_HOME": self.original_home}):
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                invoice_fixture(folder)
                req = Request(
                    capabilities=["analyze_document"],
                    language="en",
                    inputs={
                        "file_type": "pdf",
                        "file_b64": base64.b64encode((folder / "invoice.pdf").read_bytes()).decode(),
                    },
                )
                doc = execute(req)["operations"][0]["result"]
                self.assertEqual(doc["cell_evidence"][0]["rows"][1], ["Adapter", "3", "12.50", "37.50"])
                for i, color in enumerate(("white", "navy", "yellow")):
                    Image.new("RGB", (640, 360), color).save(folder / f"{i}.png")
                path = folder / "slides.mp4"
                subprocess.run(
                    [
                        "ffmpeg",
                        "-v",
                        "error",
                        "-framerate",
                        "1/2",
                        "-i",
                        folder / "%d.png",
                        "-r",
                        "8",
                        "-t",
                        "6",
                        "-c:v",
                        "mpeg4",
                        path,
                    ],
                    check=True,
                )
                video = video_file(path, query="yellow background")["operations"][0]["result"]
                self.assertEqual(video["errors"], [])
                self.assertEqual(video["cuts"], [2, 4])
                self.assertEqual(video["ranking"][0], 2)
