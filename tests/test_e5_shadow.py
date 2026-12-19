import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from model_pool_mcp.compute import local, shadow
from model_pool_mcp.compute.contracts import Workload, utcnow
from model_pool_mcp.compute.ledger import Attempt, Ledger
from model_pool_mcp.compute.local_cuda import CudaDevice
from scripts.e5_cuda_study import shadow_snapshot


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

    def project(self, shape, behavior, *, enabled="1"):
        workload = Workload(
            capability="embed", workload_class="texts", size=16, unit="items"
        )
        trace = Attempt(self.ledger, "a" * 32, 0, workload)
        decision = local.place(workload, [(self.impl, ())])
        trace.update(persist=False, decision=decision)
        with (
            patch.dict(os.environ, {"MODEL_POOL_SHADOW_ROUTING": enabled}),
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
