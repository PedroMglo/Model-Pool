"""Launcher restrictions apply to model selection, previews and execution."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp.contracts import Policy, PoolError, Request
from model_pool_mcp.policy import check_profile, freeze
from model_pool_mcp.service import discover, execute, preview, resolve


class LauncherModels(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(
            os.environ,
            MODEL_POOL_HOME=folder.name,
            XDG_RUNTIME_DIR=folder.name,
            MODEL_POOL_MINILM_RESEARCH="0",
            MODEL_POOL_RESERVE_MIB="0",
            MODEL_POOL_EXCLUDE_MODELS="e5-small",
        )
        env.start()
        self.addCleanup(env.stop)

    def test_denial_applies_to_preview_and_execution(self):
        for caller in ([], [f"pending-{i}" for i in range(64)]):
            req = Request(
                capabilities=["embed"],
                inputs={"texts": ["hello"], "embedding_role": "query"},
                policy={"exclude_models": caller},
            )
            with patch("model_pool_mcp.service.supervise") as worker:
                self.assertEqual(
                    preview(req)["planning"]["graph"][0]["unavailable"],
                    "model_excluded",
                )
                out = execute(req)
                self.assertEqual(out["error"]["code"], "model_excluded")
                self.assertEqual(out["execution"]["models_loaded"], 0)
                self.assertEqual(req.policy.exclude_models, caller)
                worker.assert_not_called()

    def test_discovery_and_dependency(self):
        os.environ["MODEL_POOL_EXCLUDE_MODELS"] = (
            "gliner-backbone, paraphrase-minilm,gliner-backbone"
        )
        with patch(
            "model_pool_mcp.catalog.installed", return_value={"revision": "e" * 40}
        ):
            info = discover()
        self.assertEqual(
            info["admission"]["exclude_models"],
            ["gliner-backbone", "paraphrase-minilm"],
        )
        self.assertNotIn(
            "paraphrase-minilm", info["families"]["retrieval"]["embed"]["providers"]
        )
        entities = info["families"]["language"]["extract_entities"]
        self.assertIn("gliner-multi", entities["providers"])
        self.assertEqual(entities["ready"], [])
        why = []
        with (
            patch("model_pool_mcp.service.installed") as installed,
            self.assertRaises(PoolError) as err,
        ):
            resolve("extract_entities", "pt", rejected=why)
        installed.assert_not_called()
        self.assertEqual(err.exception.code, "model_excluded")
        self.assertEqual(why, [{"id": "gliner-multi", "reason": "excluded_dependency"}])

    def test_cumulative_denial(self):
        os.environ["MODEL_POOL_MINILM_RESEARCH"] = "1"
        with (
            patch(
                "model_pool_mcp.service.installed", return_value={"revision": "e" * 40}
            ),
            patch("model_pool_mcp.service.available_mib", return_value=8000),
        ):
            self.assertEqual(
                resolve("embed", "multilingual")[0]["id"], "paraphrase-minilm"
            )
            with self.assertRaises(PoolError) as err:
                resolve(
                    "embed",
                    "multilingual",
                    policy=Policy(exclude_models=["paraphrase-minilm"]),
                )
            self.assertEqual(err.exception.code, "model_excluded")

    def test_invalid_configuration_prevents_freeze(self):
        for name in ("e5-smal", "e5-small,", " "):
            os.environ["MODEL_POOL_EXCLUDE_MODELS"] = name
            for action in (discover, freeze):
                with self.assertRaises(PoolError) as err:
                    action()
                self.assertEqual(err.exception.code, "invalid_config")
        self.assertFalse((self.root / "profiles").exists())

    def test_approval_is_scoped(self):
        approved = Policy(**freeze())
        check_profile(approved)
        os.environ["MODEL_POOL_EXCLUDE_MODELS"] = "gliner-backbone"
        with self.assertRaises(PoolError) as err:
            check_profile(approved)
        self.assertEqual(err.exception.code, "profile_mismatch")

    def test_strictest_model_floor(self):
        os.environ.pop("MODEL_POOL_EXCLUDE_MODELS")
        for floor, specific, caller in (
            ("qualified", "experimental", "experimental"),
            ("experimental", "qualified", "experimental"),
            ("experimental", "experimental", "qualified"),
        ):
            with (
                patch.dict(
                    os.environ,
                    MODEL_POOL_MIN_QUALITY=floor,
                    MODEL_POOL_MIN_EMBED_MULTILINGUAL=specific,
                ),
                patch(
                    "model_pool_mcp.service.installed",
                    return_value={"revision": "e" * 40},
                ),
                patch("model_pool_mcp.service.available_mib", return_value=8000),
                self.assertRaises(PoolError) as err,
            ):
                resolve(
                    "embed",
                    "multilingual",
                    minimum="experimental",
                    policy=Policy(minimum_quality=caller),
                )
            self.assertEqual(err.exception.code, "quality_threshold")

    def test_native_fusion_cannot_lower_floor(self):
        os.environ.update(
            MODEL_POOL_MIN_QUALITY="qualified",
            MODEL_POOL_MIN_RERANK_MULTILINGUAL="experimental",
        )
        self.assertEqual(discover()["admission"]["minimum_quality"], "qualified")
        req = Request(
            capabilities=["rerank"],
            inputs={
                "retrieval_mode": "rank_fusion",
                "rank_fusion": {
                    "size": 15,
                    "limit": 3,
                    "reserve": True,
                    "lists": [
                        {"scope": "1" * 64, "positions": [1, 3]},
                        {"scope": "1" * 64, "positions": [1, 4]},
                    ],
                },
            },
        )
        for action in (preview, execute):
            self.assertEqual(action(req)["error"]["code"], "quality_threshold")
