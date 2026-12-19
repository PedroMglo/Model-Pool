import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from model_pool_mcp import service
from model_pool_mcp.compute import local, shadow
from model_pool_mcp.compute.contracts import (
    Alternative,
    RoutingDecision,
    Workload,
    utcnow,
)
from model_pool_mcp.compute.ledger import Attempt, Ledger
from model_pool_mcp.compute.local_cuda import CudaDevice, cuda_runtime_status
from model_pool_mcp.contracts import PoolError, Request
from scripts.e5_cuda_study import shadow_snapshot


class CudaRuntimeStatusTest(TestCase):
    def test_only_single_nvidia_display_or_compute_device_identifies_state(self):
        root = Path(self.enterContext(TemporaryDirectory()))

        def device(slot, vendor, pci_class, state):
            path = root / slot
            (path / "power").mkdir(parents=True)
            (path / "vendor").write_text(vendor)
            (path / "class").write_text(pci_class)
            (path / "power/runtime_status").write_text(state)

        self.assertEqual(cuda_runtime_status(root), "unknown")
        device("0000:c4:00.1", "0x10de", "0x040300", "active")
        device("0000:c5:00.0", "0x1002", "0x030000", "active")
        self.assertEqual(cuda_runtime_status(root), "unknown")
        device("0000:c4:00.0", "0x10de", "0x030200", "suspended\n")
        self.assertEqual(cuda_runtime_status(root), "suspended")
        device("0000:c6:00.0", "0x10de", "0x030000", "active")
        self.assertEqual(cuda_runtime_status(root), "unknown")


class CudaShadowTest(TestCase):
    def setUp(self):
        self.ledger = Ledger(Path(self.enterContext(TemporaryDirectory())))
        self.device = CudaDevice(
            hardware="nvidia-geforce-rtx-4060-laptop-gpu",
            driver_version="620.85.02",
            free_mib=7856,
            busy=False,
        )
        self.impl = local.implementation(
            "embed", "onnx-cpu", model="e5-small", revision="a" * 40
        )
        now = utcnow().isoformat()
        parity = {"max_absolute_error": 1e-8, "min_cosine": 0.99999999}
        study = {
            "model": "e5-small",
            "revision": self.impl.revision,
            "runtime_version": "1.32.0",
            "threads": 2,
            "padded_batch": True,
            "cpu_padded_batch": False,
            "cpu_target": local.target().model_dump(),
            "device": self.device.model_dump(),
            "observed_from": now,
            "observed_until": now,
            "query_parity": parity,
            "passages": [
                {
                    "size": 16,
                    "tokens_per_passage": [477, 499] * 8,
                    "samples": [
                        {
                            **parity,
                            "cuda_free_mib": 7856,
                            "cpu": {"end_to_end_ms": 6000},
                            "cuda": {"end_to_end_ms": 3600},
                        }
                        for _ in range(20)
                    ],
                }
            ],
        }
        self.snapshot = shadow_snapshot(study)
        self.ledger.directory.mkdir(mode=0o700)
        self.evidence = self.ledger.directory / "shadow-v1.json"
        self.write_snapshot(self.snapshot)

    def write_snapshot(self, snapshot):
        self.evidence.write_text(json.dumps([snapshot.model_dump(mode="json")]))
        self.evidence.chmod(0o600)

    def project(self, shape, behavior, *, enabled="1", runtime_status="active"):
        workload = Workload(
            capability="embed", workload_class="texts", size=16, unit="items"
        )
        trace = Attempt(self.ledger, "a" * 32, 0, workload)
        decision = local.place(workload, [(self.impl, ())])
        trace.update(persist=False, decision=decision)
        with (
            patch.dict(os.environ, {"MODEL_POOL_SHADOW_ROUTING": enabled}),
            patch.object(shadow, "cuda_runtime_status", return_value=runtime_status),
            patch.object(shadow, "probe_cuda", **behavior) as probe,
        ):
            shadow.project(trace, "multilingual", embedding_shape=shape)
        self.assertEqual(trace.receipt.decision, decision)
        self.assertEqual(decision.selection.target.device_kind, "cpu")
        return trace.receipt, probe

    def test_exact_shape_recommends_cuda_only_in_shadow(self):
        row, probe = self.project(
            self.snapshot.embedding_shape, {"return_value": self.device}
        )
        probe.assert_called_once_with()
        self.assertEqual(
            row.shadow_decision.rationale, "measured-local-accelerator-gain"
        )
        self.assertEqual(row.shadow_decision.selection.target, self.device.target)
        self.assertEqual(row.shadow_decision.selection.estimate.samples, 20)
        self.assertGreaterEqual(row.shadow_device_check_ms, 0)

    def test_short_batch_changed_runtime_and_disabled_mode_never_probe_cuda(self):
        shape = self.snapshot.embedding_shape
        for update, enabled in (
            ({"token_counts": (50,) * 16}, "1"),
            ({"runtime_version": "1.33.0"}, "1"),
            ({}, "0"),
        ):
            with self.subTest(update=update, enabled=enabled):
                row, probe = self.project(
                    shape.model_copy(update=update), {}, enabled=enabled
                )
                probe.assert_not_called()
                if enabled == "1":
                    self.assertEqual(
                        row.shadow_decision.selection.target.device_kind, "cpu"
                    )
                else:
                    self.assertIsNone(row.embedding_shape)
                    self.assertIsNone(row.shadow_decision)

    def test_unavailable_or_different_device_keeps_cpu_selection(self):
        for update, expected in (
            ({"busy": True}, "device-in-use"),
            ({"free_mib": 7000}, "device-headroom-below-qualification"),
            ({"driver_version": "620.85.03"}, "device-identity-changed"),
        ):
            with self.subTest(update=update):
                row, probe = self.project(
                    self.snapshot.embedding_shape,
                    {"return_value": self.device.model_copy(update=update)},
                )
                probe.assert_called_once_with()
                self.assertEqual(
                    row.shadow_decision.selection.target.device_kind, "cpu"
                )
                option = next(
                    x
                    for x in row.shadow_decision.alternatives
                    if x.target == self.device.target
                )
                self.assertIn(expected, option.reasons)

    def test_timing_below_gate_keeps_cpu(self):
        (entry,) = self.snapshot.alternatives
        slower = entry.candidate.model_copy(
            update={
                "estimate": entry.candidate.estimate.model_copy(update={"p95_ms": 5000})
            }
        )
        self.write_snapshot(
            self.snapshot.model_copy(
                update={
                    "alternatives": (entry.model_copy(update={"candidate": slower}),)
                }
            )
        )
        row, _ = self.project(
            self.snapshot.embedding_shape, {"return_value": self.device}
        )
        self.assertEqual(row.shadow_decision.selection.target.device_kind, "cpu")

    def test_suspended_or_transitioning_gpu_is_not_probed_in_shadow(self):
        for state in ("suspended", "suspending", "resuming", "error"):
            with self.subTest(state=state):
                row, probe = self.project(
                    self.snapshot.embedding_shape, {}, runtime_status=state
                )
                probe.assert_not_called()
                self.assertEqual(
                    row.shadow_decision.selection.target.device_kind, "cpu"
                )
                option = next(
                    x
                    for x in row.shadow_decision.alternatives
                    if x.target == self.device.target
                )
                self.assertIn(f"device-runtime-{state}", option.reasons)

    def test_suspended_gpu_is_skipped_before_tokenization_in_active_routing(self):
        trace = Attempt(self.ledger, "a" * 32, 0, self.snapshot.workload)
        decision = local.place(trace.receipt.workload, [(self.impl, ())])
        trace.update(persist=False, decision=decision)
        with (
            patch.dict(
                os.environ, {"MODEL_POOL_LOCAL_CUDA": "1", "CUDA_VISIBLE_DEVICES": "0"}
            ),
            patch.object(
                shadow,
                "version",
                return_value=self.snapshot.embedding_shape.runtime_version,
            ),
            patch.object(shadow, "cuda_runtime_status", return_value="suspended"),
            patch.object(shadow, "probe_cuda") as probe,
            patch("model_pool_mcp.onnx_adapter.load_tokenizer") as tokenizer,
        ):
            result = shadow.admit_local_cuda(
                trace,
                {
                    "language": "multilingual",
                    "inputs": {"embedding_role": "passage"},
                    "threads": 2,
                },
            )
        self.assertIsNone(result)
        self.assertEqual(trace.receipt.local_cuda_runtime_status, "suspended")
        self.assertEqual(trace.receipt.decision, decision)
        probe.assert_not_called()
        tokenizer.assert_not_called()

    def test_failed_cuda_worker_can_retry_cpu_only_after_confirmed_release(self):
        request = Request(
            capabilities=["embed"],
            inputs={"texts": ["passage"], "embedding_role": "passage"},
        )
        for release_status in ("confirmed", "unknown"):
            with self.subTest(release_status=release_status):
                attempts = []

                def worker(
                    capability,
                    req,
                    trace,
                    *,
                    diagnostics,
                    deadline,
                    allow_cuda=True,
                    observed_attempts=attempts,
                    gpu_release_status=release_status,
                ):
                    observed_attempts.append(trace)
                    if allow_cuda:
                        candidate = self.snapshot.alternatives[0].candidate
                        trace.update(
                            persist=False,
                            decision=RoutingDecision(
                                alternatives=(
                                    Alternative(
                                        implementation=candidate.implementation,
                                        target=self.device.target,
                                    ),
                                ),
                                selected_index=0,
                                rationale="measured-local-accelerator-gain",
                            ),
                        )
                        trace.update(
                            state="running",
                            target=self.device.target,
                            assignment_id="b" * 32,
                            assigned_at=trace.stamp(),
                            owned=True,
                            release_status=gpu_release_status,
                            released_at=trace.stamp()
                            if gpu_release_status == "confirmed"
                            else None,
                        )
                        raise PoolError(
                            "cuda_unavailable", "CUDA execution provider is unavailable"
                        )
                    decision = local.place(trace.receipt.workload, [(self.impl, ())])
                    trace.update(
                        persist=False,
                        decision=decision,
                        state="running",
                        target=decision.selection.target,
                        assignment_id="c" * 32,
                        assigned_at=trace.stamp(),
                        owned=True,
                        release_status="confirmed",
                        released_at=trace.stamp(),
                    )
                    return {
                        "capability": capability,
                        "provenance": {"engine": "onnx-cpu"},
                    }

                with (
                    patch.dict(
                        os.environ,
                        {
                            "MODEL_POOL_HOME": str(self.ledger.directory.parent),
                            "MODEL_POOL_LOCAL_CUDA": "1",
                        },
                    ),
                    patch.object(service, "_run_worker", side_effect=worker),
                ):
                    response = service.execute(request)

                self.assertEqual(attempts[0].receipt.outcome, "failed")
                if release_status == "confirmed":
                    self.assertEqual(response["status"], "ok")
                    self.assertEqual(len(attempts), 2)
                    first, retry = (attempt.receipt for attempt in attempts)
                    self.assertEqual(first.job_id, retry.job_id)
                    self.assertEqual(retry.target.device_kind, "cpu")
                    self.assertEqual(retry.outcome, "completed")
                    self.assertNotEqual(first.attempt_id, retry.attempt_id)
                else:
                    self.assertEqual(response["error"]["code"], "cuda_unavailable")
                    self.assertEqual(len(attempts), 1)
