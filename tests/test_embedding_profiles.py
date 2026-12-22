import os
import unittest
from importlib.util import find_spec
from types import SimpleNamespace
from unittest.mock import Mock, patch

from model_pool_mcp.catalog import candidate, catalog
from model_pool_mcp.contracts import PoolError
from model_pool_mcp.onnx_adapter import Engine
from model_pool_mcp.provision import expand, metadata


class EmbeddingProfiles(unittest.TestCase):
    def test_isolated_and_pinned(self):
        for enabled in ("0", "1"):
            with patch.dict(os.environ, MODEL_POOL_MINILM_RESEARCH=enabled):
                self.assertEqual(
                    "paraphrase-minilm" in {m["id"] for m in catalog()}, enabled == "1"
                )
                self.assertNotIn("paraphrase-minilm", expand(["full"]))
        with patch.dict(os.environ, MODEL_POOL_MINILM_RESEARCH="1"):
            model = candidate("paraphrase-minilm")
            pin = metadata(model, model["pinned_revision"])
            self.assertEqual(sum(pin["sizes"].values()), 479383773)
            self.assertEqual(set(pin["sizes"]), set(model["pinned_files"]))

    def test_input_limit(self):
        engine = object.__new__(Engine)
        engine.symmetric = True
        engine.tokenizer = Mock()
        engine.tokenizer.encode.return_value = SimpleNamespace(ids=[0] * 129)
        with self.assertRaises(PoolError) as err:
            engine.infer("large")
        self.assertEqual(err.exception.code, "token_limit")

    @unittest.skipUnless(find_spec("numpy"), "requires optional NumPy extra")
    def test_fragment_pool_preserves_offsets_and_token_weights(self):
        import numpy as np

        engine = object.__new__(Engine)
        parts = []

        def infer(text, output):
            self.assertEqual(output, "last_hidden_state")
            self.assertTrue(text.startswith("passage: "))
            part = text.removeprefix("passage: ")
            if len(part) > 5:
                raise PoolError("token_limit", "Too long")
            parts.append(part)
            n = len(part)
            return np.full((1, n, 2), len(parts)), np.ones(n)

        engine.infer = infer
        text = "abc defg"
        with self.assertRaises(PoolError):
            engine._passage(text, "passage: ", 2, False)
        vector, count = engine._passage(text, "passage: ", 2, True)
        self.assertEqual(count, 2)
        self.assertEqual("".join(parts), text)
        self.assertEqual(vector.tolist(), [13 / 8, 13 / 8])
        engine.infer = Mock(side_effect=PoolError("inference_failure", "Stop"))
        with self.assertRaises(PoolError):
            engine._passage(text, "", 2, True)
        engine.infer.assert_called_once()

    @unittest.skipUnless(find_spec("numpy"), "requires optional NumPy extra")
    def test_role_does_not_change_symmetric_input(self):
        import numpy as np

        engine = object.__new__(Engine)
        engine.symmetric = True
        engine.np = np
        engine.infer = Mock(return_value=(np.ones((1, 2, 384)), np.array([1, 1])))
        vectors = []
        for role in ("query", "passage"):
            result = engine.run(
                "embed", {"texts": ["porto"], "embedding_role": role}, "pt"
            )
            engine.infer.assert_called_with("porto", output="last_hidden_state")
            vectors.append(result["vectors"][0])
        self.assertEqual(*vectors)
        self.assertAlmostEqual(np.linalg.norm(vectors[0]), 1)
