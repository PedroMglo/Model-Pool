import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from model_pool_mcp.catalog import candidate, installed
from model_pool_mcp.contracts import PoolError
from model_pool_mcp.provision import install, verify_artifacts

REVISION = "a" * 40

class ProvisionTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        env = patch.dict(os.environ, {"MODEL_POOL_HOME": self.home.name})
        env.start()
        self.addCleanup(env.stop)
        self.model = candidate("mmarco-minilm")
        self.api = Mock()
        self.api.model_info.return_value = SimpleNamespace(sha=REVISION)
        self.api.list_repo_files.return_value = self.model["files"]
        def download(**kwargs):
            for name in kwargs["allow_patterns"]:
                path = Path(kwargs["local_dir"]) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
        self.download = Mock(side_effect=download)
        self.hf = SimpleNamespace(HfApi=Mock(return_value=self.api), snapshot_download=self.download,
                                  get_token=Mock(return_value="test-credential-not-real"))
        modules = patch.dict(sys.modules, {"huggingface_hub": self.hf})
        modules.start()
        self.addCleanup(modules.stop)

    def test_reranker_layout_and_authenticated_install(self):
        self.assertEqual(self.model["files"], ["onnx/model.onnx", "config.json", "tokenizer.json"])
        record = install("mmarco-minilm")
        self.assertEqual(record["revision"], REVISION)
        self.assertEqual(self.download.call_args.kwargs["token"], "test-credential-not-real")
        self.assertEqual(self.api.model_info.call_args.kwargs["token"], "test-credential-not-real")
        self.assertEqual(self.api.list_repo_files.call_args.kwargs["revision"], REVISION)
        self.assertTrue(installed(self.model))
        self.assertEqual(verify_artifacts("mmarco-minilm")["status"], "ok")
        self.assertEqual(install("mmarco-minilm"), record)
        self.download.assert_called_once()

    def test_missing_paths_abort_before_download(self):
        self.api.list_repo_files.return_value = ["onnx/model.onnx"]
        with self.assertRaises(PoolError) as ctx:
            install("mmarco-minilm")
        self.assertEqual(ctx.exception.code, "missing_artifact")
        self.assertIn("config.json", str(ctx.exception))
        self.assertIn("tokenizer.json", str(ctx.exception))
        self.download.assert_not_called()

    def test_anonymous_download_if_logged_out(self):
        self.hf.get_token.return_value = None
        install("mmarco-minilm")
        self.assertIs(self.download.call_args.kwargs["token"], False)
