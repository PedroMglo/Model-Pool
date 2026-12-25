import hashlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import e5_pilot_workload as workload


class ReleaseRuntimeTest(TestCase):
    def test_release_lock_includes_the_pinned_e5_cpu_reference(self):
        lock = Path(__file__).resolve().parents[1] / "deploy/hpc/requirements-vps.lock"
        pins = set(lock.read_text().splitlines())
        self.assertIn(f"onnxruntime=={workload.RUNTIME_VERSION}", pins)
        self.assertIn(f"numpy=={workload.NUMPY_VERSION}", pins)
        self.assertIn(f"tokenizers=={workload.TOKENIZERS_VERSION}", pins)


class PublicArtifactTest(TestCase):
    def test_artifact_download_checks_the_exact_allowlisted_bytes(self):
        body = b"reviewed artifact"
        manifest = {"onnx/config.json": (len(body), hashlib.sha256(body).hexdigest())}
        for reply, accepted in (
            (body, True),
            (b"x" * len(body), False),
            (body + b"x", False),
        ):
            with (
                self.subTest(reply=reply),
                TemporaryDirectory() as name,
                patch.object(workload, "ARTIFACTS", manifest),
                patch.object(workload.urllib.request, "build_opener") as opener,
            ):
                opener.return_value.open.return_value = io.BytesIO(reply)
                folder = Path(name)
                if accepted:
                    self.assertEqual(workload.download_snapshot(folder), folder)
                    self.assertEqual((folder / "onnx/config.json").read_bytes(), body)
                else:
                    with self.assertRaises(ValueError):
                        workload.download_snapshot(folder)
                opener.return_value.open.assert_called_once_with(
                    f"https://huggingface.co/{workload.MODEL_SOURCE}/resolve/"
                    f"{workload.MODEL_REVISION}/onnx/config.json",
                    timeout=20,
                )
