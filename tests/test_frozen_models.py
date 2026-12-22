"""Execution profiles recheck local bytes, including transitive dependencies."""

import hashlib
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp.catalog import candidate
from model_pool_mcp.contracts import PoolError, Request
from model_pool_mcp.policy import freeze, verify_models
from model_pool_mcp.service import execute, preview


class FrozenModels(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, MODEL_POOL_HOME=tmp.name, XDG_RUNTIME_DIR=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def store(self, name):
        m = candidate(name)
        base = self.root / "models" / name
        hashes = {}
        for file in m["files"]:
            path = base / "snapshot" / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
            hashes[file] = hashlib.sha256(b"fixture").hexdigest()
        manifest = base / "manifest.json"
        manifest.write_text(json.dumps({**m, "revision": "b" * 40, "sha256": hashes}))
        return manifest, path

    def test_changed_bytes_fail_before_worker(self):
        _, data = self.store("e5-small")
        req = Request(
            capabilities=["embed"],
            inputs={"texts": ["ola"], "embedding_role": "query"},
            policy=freeze(),
            allow_partial=True,
        )
        data.write_bytes(b"changed")
        approved = {"status": "qualified", "latency_ms": 1, "samples": 1}
        with (
            patch("model_pool_mcp.service.profile", return_value=approved),
            patch("model_pool_mcp.service.available_mib", return_value=32768),
            patch("model_pool_mcp.service.subprocess.Popen") as worker,
        ):
            self.assertEqual(preview(req)["status"], "preview")
            out = execute(req)
            self.assertEqual(out["status"], "error", out)
            self.assertEqual(out["error"]["code"], "profile_mismatch")
            worker.assert_not_called()
        with self.assertRaises(PoolError) as err:
            freeze()
        self.assertEqual(err.exception.code, "profile_mismatch")

    def test_same_revision_different_manifest(self):
        manifest, data = self.store("e5-small")
        req = Request(capabilities=["count"], inputs={"text": "demo"}, policy=freeze())
        before = req.policy.fingerprint
        data.write_bytes(b"changed")
        changes = json.loads(manifest.read_text())
        changes["sha256"][changes["files"][-1]] = hashlib.sha256(
            data.read_bytes()
        ).hexdigest()
        manifest.write_text(json.dumps(changes))
        self.assertEqual(preview(req)["error"]["code"], "profile_mismatch")
        self.assertNotEqual(before, freeze()["fingerprint"])

    def test_dependencies_and_interruption(self):
        self.store("docling-heron")
        deps = candidate("docling-heron").get("requires", [])
        self.assertTrue(deps)
        for dep in deps:
            _, data = self.store(dep)
        self.assertEqual(
            verify_models(["docling-heron"] * 2), sorted(["docling-heron", *deps])
        )
        data.write_bytes(b"changed")
        with self.assertRaises(PoolError) as err:
            verify_models(["docling-heron"])
        self.assertEqual(err.exception.code, "profile_mismatch")
        event = threading.Event()
        event.set()
        for opts, code in (
            ({"deadline": 0}, "timeout"),
            ({"cancelled": event}, "cancelled"),
        ):
            with self.assertRaises(PoolError) as err:
                verify_models(["docling-heron"], **opts)
            self.assertEqual(err.exception.code, code)

    def test_corrupt_local_approval(self):
        profile = freeze()
        path = self.root / "profiles" / profile["fingerprint"]
        path.write_text("invalid")
        with self.assertRaises(PoolError) as err:
            freeze()
        self.assertEqual(err.exception.code, "profile_mismatch")
        self.assertEqual(path.read_text(), "invalid")
