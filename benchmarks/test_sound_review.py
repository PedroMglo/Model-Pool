"""Consumer guards, no media reader or model required."""

import asyncio
import os
import unittest
from unittest.mock import patch

from check import HERE, digest
from sound_schedule_score import audit
from squad_context import read

from examples.bounded_client import LocalPool, SessionFailure
from examples.sound_review import inspect_metadata


class Evidence(unittest.TestCase):
    def test_schedule_receipts(self):
        plan = HERE / "sound-schedule-plan.json"
        report = read(HERE / "results/sound-schedule.json")
        self.assertEqual(report["plan"], digest(plan))
        for name, value in read(plan)["helpers"].items():
            self.assertEqual(digest(HERE.parent / name), value)
        groups = list(report["groups"].values())
        self.assertEqual(sum(g["n"] for g in groups), 44)
        rows = [r for g in groups for r in g["cases"]]
        self.assertEqual(len(rows), report["schedules"])
        self.assertEqual(sum(r["points"] for r in rows), report["points"])
        self.assertEqual(sum(bool(r["selected"]) for r in rows), report["nonempty"])
        for name, control in report["controls"].items():
            self.assertEqual(sum(r["controls"][name] for r in rows), control["points"])
            self.assertTrue(all(r["controls"][name] <= r["points"] for r in rows))

    def test_exact_choice_and_nonempty_guard(self):
        job = {
            "status": "ok",
            "capacity": 6,
            "selected": [1, 2],
            "used": 6,
            "total_value": 10,
        }
        args = ([4, 3, 3], [6, 5, 5], 60, 2)
        optimum, controls = audit(job, *args)
        self.assertEqual(optimum, 10)
        self.assertEqual(controls["priority"], 6)
        for changes in (
            {"selected": []},
            {"selected": [1, 1]},
            {"selected": [0], "used": 4, "total_value": 6},
        ):
            with self.assertRaises(ValueError):
                audit({**job, **changes}, *args)

    def test_media_rejects_bad_evidence(self):
        stream = {
            "type": "audio",
            "codec": "example",
            "sample_rate_hz": 16000,
            "channels": 1,
        }
        out = {
            "status": "ok",
            "result": {"duration_seconds": 0.41, "streams": [stream]},
            "operations": [{"capability": "media_info", "evidence_id": "x"}],
            "evidence": [
                {"id": "x", "capability": "media_info", "source": 0, "depends_on": []}
            ],
            "result_evidence": {"metadata": ["x"]},
        }
        self.assertEqual(inspect_metadata(out)["ticks"], 6)
        for change in (
            {"result_evidence": {}},
            {"status": "partial"},
            {"result": {"duration_seconds": 1.0, "streams": [stream, stream]}},
            {"result": {"duration_seconds": float("nan"), "streams": [stream]}},
        ):
            with self.assertRaises(ValueError):
                inspect_metadata({**out, **change})


class ClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(os.environ, MODEL_POOL_CONSUMER="test-bounded-client")
        )

    async def test_no_retry_or_echo_on_start_failure(self):
        async with LocalPool(timeout=1) as pool:
            with patch.object(pool, "_spawn", side_effect=OSError("private")) as spawn:
                with self.assertRaises(SessionFailure) as failure:
                    await pool.call("analyze", request={"private": True})
                self.assertEqual(failure.exception.outcome, "not_sent")
                self.assertNotIn("private", str(failure.exception))
                self.assertEqual(spawn.await_count, 1)

    async def test_timeout_and_cancellation_revoke_once(self):
        for error in (TimeoutError, asyncio.CancelledError):
            seen = []
            async with LocalPool(timeout=1) as pool:
                with (
                    pool.lease("private", seen.append),
                    patch.object(pool, "_start", side_effect=error),
                ):
                    with self.assertRaises(
                        SessionFailure if error is TimeoutError else error
                    ):
                        await pool.call("capabilities")
                    self.assertEqual(seen, ["private"])
                self.assertEqual(seen, ["private"])

    async def test_invalid_budget(self):
        for timeout in (0, -1, None, True, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                LocalPool(timeout=timeout)
