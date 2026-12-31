import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from model_pool_mcp.catalog import candidate, catalog_ids, installed
from model_pool_mcp.contracts import PoolError, Request
from model_pool_mcp.knowledge_contracts import Representation
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.registry import embedding_representation, pin_registry
from model_pool_mcp.service import execute, resolve


class SpecialistRegistryTest(TestCase):
    def setUp(self):
        self.store = Path(self.enterContext(TemporaryDirectory()))
        self.manifest = self.store / "registry.json"
        self.manifest.touch(mode=0o600)
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "MODEL_POOL_HOME": str(self.store),
                    "MODEL_POOL_SPECIALIST_REGISTRY": str(self.manifest),
                },
            )
        )
        self.entry = {
            "id": "local-reviewed-e5",
            "source": "intfloat/multilingual-e5-small",
            "revision": "a" * 40,
            "license": "MIT",
            "adapter": "onnx-cpu",
            "capability": "embed",
            "representation": "e5-mean-l2-v1",
            "languages": ["pt", "en", "multilingual"],
            "estimated_peak_mib": 1900,
            "enabled": True,
            "artifacts": {
                name: (3, hashlib.sha256(b"abc").hexdigest())
                for name in ("config.json", "tokenizer.json", "onnx/model.onnx")
            },
        }

    def write(self, entry=None, *, default=None):
        self.manifest.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "default_embedding": default,
                    "models": [entry or self.entry],
                }
            )
        )

    def install_fixture(self):
        model = candidate(self.entry["id"])
        base = self.store / "models" / model["id"]
        for name in model["files"]:
            artifact = base / "snapshot" / name
            artifact.parent.mkdir(parents=True, exist_ok=True)
            artifact.write_bytes(b"abc")
        (base / "manifest.json").write_text(
            json.dumps(
                {
                    "source": model["source"],
                    "revision": self.entry["revision"],
                    "engine": model["engine"],
                    "files": model["files"],
                    "sha256": {
                        name: pin[1] for name, pin in model["pinned_files"].items()
                    },
                }
            )
        )
        return base

    def test_select_switch_and_pin_are_fail_closed(self):
        name = self.entry["id"]
        self.write(default=name)
        self.install_fixture()
        with (
            patch("model_pool_mcp.service.available_mib", return_value=16384),
            patch("model_pool_mcp.service.missing_runtime", return_value=[]),
        ):
            with pin_registry():
                self.write()
                selected, _ = resolve("embed", "pt")
                self.assertEqual(selected["id"], name)
            with self.assertRaises(PoolError) as error:
                resolve("embed", "pt")
            self.assertEqual(error.exception.code, "model_unavailable")
            self.assertEqual(resolve("embed", "pt", provider_id=name)[0]["id"], name)
            self.write(default=name)
            with self.assertRaises(PoolError) as error:
                resolve("embed", "pt", minimum="qualified")
            self.assertEqual(error.exception.code, "quality_threshold")

    def test_bad_manifest_and_artifacts(self):
        for invalid in (
            {"id": "e5-small"},
            {"revision": "main"},
            {"license": "unknown"},
            {"adapter": "python-plugin"},
            {"representation": "anything"},
            {"source": "https://example.com/weights"},
            {"artifacts": {"../file": (1, "b" * 64)}},
        ):
            with self.subTest(invalid=invalid):
                self.write({**self.entry, **invalid})
                with self.assertRaises(PoolError):
                    catalog_ids()
        self.write()
        base = self.install_fixture()
        self.assertEqual(verify_artifacts(self.entry["id"])["status"], "ok")
        (base / "snapshot" / "config.json").write_bytes(b"bad")
        self.assertEqual(verify_artifacts(self.entry["id"])["status"], "error")
        (base / "snapshot" / "other.json").write_bytes(b"abc")
        (base / "snapshot" / "config.json").rename(base / "original-config.json")
        (base / "snapshot" / "config.json").symlink_to(base / "snapshot" / "other.json")
        self.assertIsNone(installed(candidate(self.entry["id"])))

    def test_equal_dimensions_do_not_share_representations(self):
        self.write()
        name = self.entry["id"]
        external = embedding_representation(
            candidate(name), self.entry["revision"], pooled=True
        )
        packaged = embedding_representation(
            candidate("e5-small"), self.entry["revision"], pooled=True
        )
        self.assertNotEqual(external, packaged)
        self.assertEqual(
            Representation(
                representation_id=external,
                revision=self.entry["revision"],
                dimension=384,
            ).representation_id,
            external,
        )

    def test_explicit_mismatch_stops_before_loading_weights(self):
        self.write(default=self.entry["id"])
        self.install_fixture()
        request = Request(
            capabilities=["embed"],
            language="pt",
            inputs={
                "texts": ["O cais abre às oito."],
                "embedding_role": "passage",
                "expected_embedding_representation": "other-space",
            },
        )
        with (
            patch("model_pool_mcp.service.available_mib", return_value=16384),
            patch("model_pool_mcp.service.missing_runtime", return_value=[]),
            patch("model_pool_mcp.service.subprocess.Popen") as launch,
        ):
            result = execute(request)
        launch.assert_not_called()
        self.assertEqual(result["error"]["code"], "representation_mismatch")
