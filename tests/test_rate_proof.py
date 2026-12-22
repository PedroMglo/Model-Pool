"""Independent bounds on critical Bernoulli estimates."""

import math
import os
import tempfile
import unittest
from importlib.util import find_spec
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, PoolError, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.graph import verify_posterior
from model_pool_mcp.service import execute
from model_pool_mcp.statistics import posterior

VALUES = [1, 0, 1, 1]
POLICY = {"risk": "critical", "include_intermediate": True, "max_steps": 2}


def request(values=VALUES, policy=POLICY, **kw):
    return Request(
        capabilities=["estimate_rate"], inputs={"values": values}, policy=policy, **kw
    )


@unittest.skipUnless(find_spec("scipy"), "math extra")
class RateProofs(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, MODEL_POOL_HOME=home))

    def test_short_series_replay(self):
        for size in range(1, 10):
            for ones in range(size + 1):
                values = [1.0] * ones + [0.0] * (size - ones)
                result = posterior(values)
                proof = {}
                self.assertEqual(
                    verify_posterior(result, values, details=proof),
                    "integer_binomial_tails",
                )
                self.assertEqual(proof["mean_ratio"], [ones + 1, size + 2])
                d = proof["interval_scale"]
                n = size + 1
                for target, (lo, hi), x in zip(
                    (1, 39),
                    proof["interval_brackets"],
                    result["interval_95"],
                    strict=True,
                ):
                    for point, sign in ((lo, -1), (hi, 1)):
                        count = sum(
                            math.comb(n, k) * point**k * (d - point) ** (n - k)
                            for k in range(ones + 1, n + 1)
                        )
                        self.assertGreaterEqual(sign * (40 * count - target * d**n), 0)
                        self.assertLessEqual(abs(point / d - x), 1e-12)

    def test_maximum_series(self):
        for ones in (0, 1, 511, 512, 513, 1023, 1024):
            values = [1] * ones + [0] * (1024 - ones)
            self.assertEqual(
                verify_posterior(posterior(values), values), "integer_binomial_tails"
            )

    def test_invalid_inputs(self):
        for values in ([], [1, 2], [0.2], [1] * 1025, [True], ["0"]):
            with self.assertRaises(PoolError):
                verify_posterior({}, values)
        with self.assertRaises(ValueError):
            Inputs(values=[True])

    def test_corrupt_posterior(self):
        r = posterior(VALUES)
        lo, hi = r["interval_95"]
        for change in (
            {"alpha": 3},
            {"beta": 1},
            {"mean": r["mean"] + 1e-14},
            {"column": "x"},
            *(
                {"interval_95": v}
                for v in (
                    [lo, hi - 2e-12],
                    [lo + 2e-12, hi],
                    [hi, lo],
                    [0.0, hi],
                    [lo, 1.0],
                    [math.nan, hi],
                    [lo],
                    None,
                )
            ),
        ):
            details = {}
            with self.assertRaises(PoolError) as ctx:
                verify_posterior(r | change, VALUES, details=details)
            self.assertEqual(ctx.exception.code, "verification_conflict")
            self.assertFalse(details)

    def test_cancellation_inside_tail(self):
        calls = []

        def stop():
            calls.append(1)
            if len(calls) == 6:
                raise TimeoutError

        values = [0, 1] * 512
        with self.assertRaises(TimeoutError):
            verify_posterior(posterior(values), values, check=stop)

    def test_no_partial_on_conflict(self):
        with patch(
            "model_pool_mcp.daily.Run.worker", return_value=posterior([1, 0, 0, 0])
        ):
            out = execute(request(allow_partial=True))
        self.assertEqual(out["status"], "abstain")
        self.assertEqual(out["error"]["code"], "verification_conflict")
        self.assertFalse({"result", "evidence", "operations"} & out.keys())

    def test_budget_and_preview(self):
        with patch("model_pool_mcp.daily.Run.worker") as worker:
            self.assertEqual(
                execute(request(preview=True))["execution"]["steps_used"], 0
            )
            out = execute(request(policy=POLICY | {"max_steps": 1}))
            self.assertEqual(out["error"]["code"], "verification_budget")
            self.assertEqual(out["execution"]["steps_used"], 0)
            worker.assert_not_called()

    def test_input_scope(self):
        with patch("model_pool_mcp.daily.Run.worker") as worker:
            for q in (
                request([0.1]),
                request(prompt="posterior [1,1]"),
            ):
                out = execute(q)
                self.assertEqual(out["status"], "abstain")
                self.assertNotIn("result", out)
            inline = ask(
                AskRequest(
                    instruction="Estima a taxa posterior de excessos. [0,1]",
                    policy=POLICY,
                )
            )
            self.assertEqual(
                inline["error"]["code"], "independent_verification_unavailable"
            )
            worker.assert_not_called()

    def test_evidence_and_standard_parity(self):
        out = execute(request())
        self.assertEqual(out["status"], "ok")
        ex = out["execution"]
        self.assertEqual(
            (ex["steps_used"], ex["models_loaded"], ex["generative_calls"]), (2, 0, 0)
        )
        self.assertEqual(ex["critical_checks"][0]["method"], "integer_binomial_tails")
        self.assertEqual(out["result_evidence"], {"posterior": ["e0", "e1"]})
        self.assertEqual(out["evidence"][1]["depends_on"], ["e0"])
        self.assertEqual(out["result"].pop("verification"), out["evidence"][1]["value"])
        self.assertEqual(out["result"], execute(request(policy={}))["result"])
