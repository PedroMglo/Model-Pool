import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from model_pool_mcp.catalog import candidate, installed
from model_pool_mcp.contracts import PoolError
from model_pool_mcp.provision import (
    expand,
    install,
    install_many,
    plan_install,
    verify_artifacts,
)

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
        self.api.model_info.return_value = SimpleNamespace(sha=REVISION, siblings=[SimpleNamespace(rfilename=f,size=7) for f in self.model["files"]])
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
        self.assertTrue(self.api.model_info.call_args.kwargs["files_metadata"])
        self.assertTrue(installed(self.model))
        self.assertEqual(verify_artifacts("mmarco-minilm")["status"], "ok")
        self.assertEqual(install("mmarco-minilm"), record)
        self.download.assert_called_once()

    def test_missing_paths_abort_before_download(self):
        self.api.model_info.return_value.siblings = [SimpleNamespace(rfilename="onnx/model.onnx",size=7)]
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

    def test_space_rejection_before_download(self):
        with patch("model_pool_mcp.provision.shutil.disk_usage",return_value=SimpleNamespace(free=0)):
            with self.assertRaises(PoolError) as ctx:
                install("mmarco-minilm")
            self.assertEqual(ctx.exception.code,"insufficient_disk")
            self.download.assert_not_called()

    def test_plan_and_profiles(self):
        p = plan_install(["mmarco-minilm"])
        self.assertEqual(p["storage"]["download_bytes"],21)
        self.download.assert_not_called()
        self.assertEqual(expand(["core"]),["nli-minilm","e5-small","mmarco-minilm"])
        self.assertEqual(len(expand(["full"])),12)
        self.assertLess(expand(["full"]).index("gliner-backbone"),expand(["full"]).index("gliner-multi"))

    def test_existing_install_not_redownloaded(self):
        install("mmarco-minilm")
        self.api.model_info.side_effect = AssertionError("unexpected network request")
        self.assertEqual(plan_install(["mmarco-minilm"])["storage"]["download_bytes"],0)
        install("mmarco-minilm")
        self.download.assert_called_once()

    def test_existing_corrupt_artifact_refuses_before_other_downloads(self):
        install("mmarco-minilm")
        artifact = Path(self.home.name) / "models/mmarco-minilm/snapshot/config.json"
        artifact.write_bytes(b"corrupt")
        self.api.model_info.return_value.siblings = [
            SimpleNamespace(rfilename=f, size=7)
            for f in candidate("e5-small")["files"]
        ]
        with self.assertRaises(PoolError) as ctx:
            install_many(["e5-small", "mmarco-minilm"])
        self.assertEqual(ctx.exception.code, "artifact_digest_mismatch")
        self.download.assert_called_once()
        self.assertEqual(artifact.read_bytes(), b"corrupt")

    def test_store_redirects_refused_before_creating_external_directories(self):
        for directory in ("cache", "models"):
            with self.subTest(directory=directory), tempfile.TemporaryDirectory() as home:
                root = Path(home)
                target = Path(self.home.name) / directory
                (root / directory).symlink_to(target, target_is_directory=True)
                with (
                    patch.dict(os.environ, MODEL_POOL_HOME=home),
                    self.assertRaises(PoolError) as ctx,
                ):
                    plan_install(["mmarco-minilm"])
                self.assertEqual(ctx.exception.code, "storage_mismatch")
                self.assertFalse(target.exists())
        self.api.model_info.assert_not_called()
        self.download.assert_not_called()

    def test_external_store_cannot_resolve_to_internal_storage(self):
        with tempfile.TemporaryDirectory() as external:
            mount_root = Path(external)
            configured = mount_root / "chosen-ssd"
            configured.symlink_to(self.home.name, target_is_directory=True)
            with (
                patch("model_pool_mcp.catalog.EXTERNAL_ROOTS", (mount_root,)),
                patch.dict(os.environ, MODEL_POOL_HOME=str(configured)),
                self.assertRaises(PoolError) as ctx,
            ):
                plan_install(["mmarco-minilm"])
            self.assertEqual(ctx.exception.code, "invalid_storage")
            self.assertFalse((Path(self.home.name) / "models").exists())
        self.api.model_info.assert_not_called()
        self.download.assert_not_called()

    def test_whole_profile_rejected_before_first_download(self):
        def fake_metadata(model, revision):
            return {"revision":REVISION,"sizes":{name:200_000_000 for name in model["files"]}}
        with patch("model_pool_mcp.provision.metadata",side_effect=fake_metadata), patch(
            "model_pool_mcp.provision.shutil.disk_usage",return_value=SimpleNamespace(free=2_500_000_000)):
            with self.assertRaises(PoolError) as ctx:
                install_many(["core"])
            self.assertEqual(ctx.exception.code,"insufficient_disk")
            self.download.assert_not_called()
