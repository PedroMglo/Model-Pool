import unittest
try:
    import numpy as np
except ImportError:
    np = None
from model_pool_mcp.onnx_adapter import Engine
from model_pool_mcp.contracts import PoolError

@unittest.skipIf(np is None, "optional numpy extra not installed")
class NumericalContracts(unittest.TestCase):
    def setUp(self):
        self.engine = object.__new__(Engine)
        self.engine.np = np
        self.engine.config = {"id2label": {"0": "entailment", "1": "neutral", "2": "contradiction"}}

    def test_nli_label_mapping(self):
        self.engine.infer = lambda *a, **k: (np.array([[2., 0., -1.]]), np.array([1]))
        scores = self.engine.nli("evidence", "claim")
        self.assertAlmostEqual(sum(scores.values()), 1)
        self.assertEqual(max(scores, key=scores.get), "entailment")
        self.engine.config = {"id2label": {"0": "LABEL_0"}}
        with self.assertRaises(PoolError):
            self.engine.nli("evidence", "claim")

    def test_rerank_order(self):
        self.engine.infer = lambda q, p: (np.array([[float(p)]]), None)
        result = self.engine.run("rerank", {"query": "q", "passages": ["1", "3", "2"]}, "en")
        self.assertEqual([x["index"] for x in result["ranking"]], [1, 2, 0])

    def test_e5_pooling_and_prefix(self):
        expected = np.arange(384, dtype=float) + 1
        def fake(text, output):
            self.assertEqual(text, "query: find")
            self.assertEqual(output, "last_hidden_state")
            return np.array([[expected, expected * 1000]]), np.array([1, 0])
        self.engine.infer = fake
        result = self.engine.run("embed", {"embedding_role": "query", "texts": ["find"]}, "en")
        self.assertEqual(result["dimension"], 384)
        np.testing.assert_allclose(result["vectors"][0], expected / np.linalg.norm(expected))

class ArtifactPaths(unittest.TestCase):
    def test_split_layout_engine_loads_exact_paths(self):
        import json
        import sys
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "config.json").write_text(json.dumps({"id2label": {"0": "LABEL_0"}}))
            tok = Mock()
            tok.from_file.return_value = Mock()
            ort = SimpleNamespace(SessionOptions=Mock(), InferenceSession=Mock())
            with patch.dict(sys.modules, {"tokenizers": SimpleNamespace(Tokenizer=tok),
                                          "onnxruntime": ort, "numpy": Mock()}):
                Engine(root, 2, {"model.onnx": "onnx/model.onnx", "config.json": "config.json",
                                 "tokenizer.json": "tokenizer.json"})
            tok.from_file.assert_called_once_with(str(root / "tokenizer.json"))
            self.assertEqual(ort.InferenceSession.call_args.args[0], str(root / "onnx/model.onnx"))
    def test_nested_layout_still_works(self):
        import sys
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "onnx").mkdir()
            (root / "onnx/config.json").write_text("{}")
            tok = Mock()
            ort = SimpleNamespace(SessionOptions=Mock(), InferenceSession=Mock())
            with patch.dict(sys.modules, {"tokenizers": SimpleNamespace(Tokenizer=tok),
                                          "onnxruntime": ort, "numpy": Mock()}):
                Engine(root, 2, {name: "onnx/" + name for name in ["model.onnx", "config.json", "tokenizer.json"]})
            tok.from_file.assert_called_once_with(str(root / "onnx/tokenizer.json"))
