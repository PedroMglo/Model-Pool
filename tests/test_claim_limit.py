"""An oversized direct pair invalidates the batch before session creation."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from model_pool_mcp.contracts import AskRequest, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.errors import ClaimTokenLimit, PoolError
from model_pool_mcp.onnx_adapter import Engine
from model_pool_mcp.service import execute

PAIRS = [
    {"claim": f"claim-private-{i}", "evidence": f"evidence-private-{i}"}
    for i in range(4)
]
MESSAGE = {
    "error": {"code": "token_limit", "message": "worker-private"},
    "claim_preflight": [1, 3],
    "peak_worker_rss_kib": 349,
}


class ClaimLimitTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for mock in (
            patch.dict(os.environ, MODEL_POOL_HOME=tmp.name, XDG_RUNTIME_DIR=tmp.name),
            patch("model_pool_mcp.service.available_mib", return_value=20000),
            patch(
                "model_pool_mcp.service.installed", return_value={"revision": "fixture"}
            ),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def test_check_whole_batch_before_session(self):
        tokenizer = Mock()
        tokenizer.encode.side_effect = [
            SimpleNamespace(ids=[0] * n) for n in (511, 513, 512, 514)
        ]
        ort = Mock()
        with (
            patch.dict(
                sys.modules,
                {
                    "tokenizers": SimpleNamespace(
                        Tokenizer=Mock(from_file=Mock(return_value=tokenizer))
                    ),
                    "onnxruntime": ort,
                },
            ),
            self.assertRaises(ClaimTokenLimit) as caught,
        ):
            Engine(self.root, 1, {"tokenizer.json": "tokens"}, claim_pairs=PAIRS)
        self.assertEqual(caught.exception.indices, [1, 3])
        self.assertEqual(
            tokenizer.encode.call_args_list,
            [call(p["evidence"], p["claim"]) for p in PAIRS],
        )
        tokenizer.no_truncation.assert_called_once()
        tokenizer.no_padding.assert_called_once()
        ort.InferenceSession.assert_not_called()
        self.assertNotIn("private", str(caught.exception))

    def test_cached_encoding_preserves_pair_order(self):
        engine = object.__new__(Engine)
        engine._pairs = {
            ("premise", "hypothesis"): SimpleNamespace(
                ids=[1] * 512, attention_mask=[1] * 512, type_ids=[0] * 512
            )
        }
        engine.tokenizer = Mock()
        engine.tokenizer.encode.return_value = SimpleNamespace(ids=[1] * 513)
        engine.np = Mock()
        engine.session = Mock()
        engine.session.get_inputs.return_value = []
        engine.session.get_outputs.return_value = [SimpleNamespace(name="logits")]
        engine.session.run.return_value = [[1]]

        with self.assertRaises(PoolError):
            engine.infer("hypothesis", "premise")
        engine.tokenizer.encode.assert_called_once_with("hypothesis", "premise")
        engine.tokenizer.reset_mock()
        engine.infer("premise", "hypothesis")
        engine.tokenizer.encode.assert_not_called()
        engine.session.run.assert_called_once()

    def submit(self, payload, *, partial=False, diagnostic=False, other=False):
        data = {"claim_pairs": PAIRS} if not other else PAIRS[0]
        with (
            patch("model_pool_mcp.service.subprocess.Popen") as proc,
            patch(
                "model_pool_mcp.service.supervise",
                return_value=(json.dumps(payload), "", 215),
            ),
        ):
            proc.return_value.returncode = 0
            if diagnostic:
                out = ask(
                    AskRequest(
                        instruction="Verify these claims",
                        presentation="diagnostic",
                        inputs=data,
                    )
                )
            else:
                out = execute(
                    Request(
                        capabilities=["verify_claim"],
                        inputs=data,
                        allow_partial=partial,
                        policy={"include_intermediate": True},
                    )
                )
            proc.assert_called_once()
        self.assertFalse(
            any(
                out.get(k)
                for k in ("result", "operations", "evidence", "result_evidence")
            )
        )
        self.assertNotIn("private", str(out))
        return out

    def test_cost_and_positions_across_presentations(self):
        for kwargs in ({}, {"partial": True}, {"diagnostic": True}):
            out = self.submit(MESSAGE, **kwargs)
            self.assertEqual(
                out["status"], "abstain" if kwargs.get("diagnostic") else "error"
            )
            self.assertEqual(out["error"]["code"], "token_limit")
            self.assertEqual(out["failure_trace"]["worker_attempts"], 1)
            ex = out["execution"]
            self.assertEqual(ex["claim_preflight"]["rejected_indices"], [1, 3])
            self.assertEqual(ex["claim_preflight"]["provider"], "nli-minilm")
            self.assertEqual(ex["peak_tree_rss_kib"], 349)
            self.assertEqual(ex["models_loaded"], 0)
            self.assertEqual(ex["steps_used"], 4)
            self.assertEqual(ex["steps"], ["verify_claim"])

    def test_unknown_stays_unknown(self):
        payload = {k: v for k, v in MESSAGE.items() if k != "claim_preflight"}
        for partial in (True, False):
            out = self.submit(payload, partial=partial)
            self.assertEqual(out["error"]["code"], "token_limit")
            self.assertNotIn("claim_preflight", out["execution"])
            self.assertIsNone(out["execution"]["models_loaded"])

    def test_malformed_preflight_never_certifies_zero(self):
        for change in [
            *(
                {"claim_preflight": v}
                for v in (None, [], ["1"], [True], [0.0], [-1], [4], [2, 1], [1, 1])
            ),
            {"peak_worker_rss_kib": 0},
            {"peak_worker_rss_kib": True},
            {"encoder_loaded": True},
            {"error": {"code": "invalid_input", "message": "worker-private"}},
        ]:
            out = self.submit(MESSAGE | change)
            self.assertEqual(out["error"]["code"], "worker_failure")
            self.assertIsNone(out["execution"]["models_loaded"])
            self.assertNotIn("claim_preflight", out["execution"])
        self.assertEqual(
            self.submit(MESSAGE, other=True)["error"]["code"], "worker_failure"
        )

    def test_memory_has_priority(self):
        out = self.submit(MESSAGE | {"peak_worker_rss_kib": 65537 * 1024})
        self.assertEqual(out["error"]["code"], "resource_budget")
        self.assertNotIn("claim_preflight", out["execution"])
