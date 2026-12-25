import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from scripts import e5_colab_bootstrap, e5_pilot_fixture
from scripts import e5_pilot_workload as workload


class ReleaseRuntimeTest(TestCase):
    def test_colab_bootstrap_reports_only_a_bounded_failure(self):
        with patch.object(e5_colab_bootstrap.platform, "system", return_value="other"):
            result = e5_colab_bootstrap.bootstrap_result(
                "private output", {}, workload.FIXTURE_ID
            )
        self.assertEqual(
            result, {"fixture": workload.FIXTURE_ID, "failure": "e5-t4-python-platform"}
        )
        with self.assertRaisesRegex(
            e5_pilot_fixture.E5ProbeFailure, "e5-t4-python-platform"
        ):
            e5_pilot_fixture.measure_fixture(json.dumps(result), {})

    def test_release_lock_includes_the_pinned_e5_cpu_reference(self):
        lock = Path(__file__).resolve().parents[1] / "deploy/hpc/requirements-vps.lock"
        pins = set(lock.read_text().splitlines())
        self.assertIn(f"onnxruntime=={workload.RUNTIME_VERSION}", pins)
        self.assertIn(f"numpy=={workload.NUMPY_VERSION}", pins)
        self.assertIn(f"tokenizers=={workload.TOKENIZERS_VERSION}", pins)

    def test_native_loader_reports_unavailable_libraries_without_leaking_paths(self):
        runtime = SimpleNamespace(__file__="/fixture/onnxruntime/__init__.py")
        with patch.object(
            workload, "CDLL", side_effect=[None, OSError("/private/path")]
        ):
            with self.assertRaisesRegex(ValueError, "CUDA libraries cannot load"):
                workload.check_cuda_libraries(runtime)

    def test_colab_bootstrap_pins_only_reviewed_binary_sources(self):
        for minor in (12, 13):
            with self.subTest(python=minor):
                rows = e5_colab_bootstrap.build_requirements((3, minor)).splitlines()
                self.assertEqual(len(rows), 6)
                self.assertIn(f"cp3{minor}-cp3{minor}-manylinux", rows[0])
                for row in rows:
                    self.assertRegex(
                        row,
                        r"^https://files\.pythonhosted\.org/packages/\S+\.whl --hash=sha256:[a-f0-9]{64}$",
                    )
        with self.assertRaises(ValueError):
            e5_colab_bootstrap.build_requirements((3, 11))
        recipe = e5_pilot_fixture.fixture_source(bootstrap=True)
        compile(recipe, "<reviewed-t4-bootstrap>", "exec")
        self.assertIn("--require-hashes", recipe)

    def test_bootstrap_uses_private_overlay_and_accounts_for_elapsed_time(self):
        installed = SimpleNamespace(returncode=0)
        computed = SimpleNamespace(returncode=0, stdout='{"pipeline_ms":100}')
        with (
            patch.object(e5_colab_bootstrap, "runtime_ready", return_value=False),
            patch.object(e5_colab_bootstrap.platform, "system", return_value="Linux"),
            patch.object(e5_colab_bootstrap.platform, "machine", return_value="x86_64"),
            patch.object(e5_colab_bootstrap.sys, "version_info", (3, 12, 13)),
            patch.object(
                e5_colab_bootstrap.subprocess, "run", side_effect=[installed, computed]
            ) as run,
        ):
            result = e5_colab_bootstrap.bootstrap_probe("print('{}')", {"unused": "1"})
        install, worker = run.call_args_list
        command = install.args[0]
        self.assertIn("--no-index", command)
        self.assertIn("--require-hashes", command)
        overlay = command[command.index("--target") + 1]
        self.assertEqual(worker.kwargs["env"]["PYTHONPATH"], overlay)
        self.assertFalse(Path(overlay).parent.exists())
        self.assertAlmostEqual(result["pipeline_ms"], 100 + result["bootstrap_ms"])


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
