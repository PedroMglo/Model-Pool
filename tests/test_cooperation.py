"""Safety boundaries and decision rules for experimental families."""

import os
import tempfile
import unittest
from importlib.util import find_spec
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, PoolError, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.native import latest_anomaly
from model_pool_mcp.search import reconcile
from model_pool_mcp.service import execute, preview
from model_pool_mcp.statistics import forecast


class Cooperation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, MODEL_POOL_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def test_target_never_changes_reference(self):
        series = [1, 2, 3] * 10 + [7, 7]

        def examine(value):
            return latest_anomaly(series + [value], list(range(100, 133)))

        spike, normal, shift = examine(100), examine(2), examine(7)
        self.assertEqual(normal["bounds"], spike["bounds"])
        self.assertEqual(normal["scales"], spike["scales"])
        self.assertFalse(normal["anomalies"])
        self.assertEqual(spike["anomalies"][0]["record"], 132)
        self.assertTrue(spike["signals"]["spike"])
        self.assertTrue(shift["signals"]["persistent_shift"])
        self.assertFalse(shift["signals"]["spike"])

    def test_latest_intent_and_default(self):
        values = [1] * 32 + [4]
        for instruction in (
            "Deteta anomalias no último valor",
            "Detect anomalies in the latest sample",
        ):
            r = ask(AskRequest(instruction=instruction, inputs={"values": values}))
            self.assertEqual(r["result"]["method"], "robust_online_v1")
            self.assertEqual(r["execution"]["models_loaded"], 0)
        q = Request(capabilities=["anomalies"], inputs={"values": values})
        self.assertEqual(execute(q)["result"]["method"], "Tukey 1.5 IQR")
        q.inputs.anomaly_mode = "latest"
        self.assertEqual(preview(q)["planning"]["anomaly_mode"], "latest")
        q.inputs.values = values[:-1]
        self.assertEqual(preview(q)["status"], "error")

    @unittest.skipUnless(find_spec("numpy"), "optional numeric backend")
    def test_matching_phase_bounds_and_no_cross_row_leak(self):
        import numpy as np

        from model_pool_mcp.seasonal import phase_batch

        series = np.array([[2, 3, 9, 7] * 6, [9, 8, 7, 6] * 6], dtype=float)
        for peak in (False, True):
            together = phase_batch(series, 4, 4, peak=peak)
            self.assertEqual(together["origins"], 3)
            np.testing.assert_allclose(together["forecast"], series[:, :4])
            np.testing.assert_allclose(together["widths"], 0)
            np.testing.assert_allclose(together["weights"].sum(axis=1), 1)
            for i, row in enumerate(series):
                solo = phase_batch(row[None, :], 4, 4, peak=peak)
                np.testing.assert_array_equal(
                    solo["forecast"][0], together["forecast"][i]
                )
        with self.assertRaises(PoolError):
            phase_batch(series, 4, 5)
        with self.assertRaises(PoolError):
            phase_batch(series[:, 1:], 4, 2)

    @unittest.skipUnless(find_spec("numpy"), "optional numeric backend")
    def test_phase_peak_reuses_one_projection(self):
        inputs = {
            "period": 4,
            "horizon": 3,
            "forecast_mode": "phase_peak",
            "values": [5, 8, 9, 3] * 7,
            "capacity": 8,
        }
        req = Request(capabilities=["forecast", "capacity_plan"], inputs=inputs)
        r = execute(req)
        self.assertEqual(r["execution"]["steps"], ["forecast", "capacity_plan"])
        self.assertEqual(r["result"]["capacity_plan"]["exceeded_steps"], [3])
        self.assertEqual(r["operations"][0]["provenance"]["engine"], "peak_analog_v1")
        self.assertEqual(
            r["result"]["forecast"]["weights"], {"level_transfer": 0.5, "analog": 0.5}
        )
        inputs["forecast_mode"] = "phase"
        f = forecast(inputs)
        self.assertEqual(len(f["weights"]), 1)
        self.assertEqual(f["forecast"], [5, 8, 9])

    def test_peer_disagreement_and_no_support(self):
        loc = [{"index": 3}, {"index": 1}]
        passages = ["yes", "no"]

        def vote(relation, v=0.9):
            return {"relation": relation, "scores": {relation: v, "other": 1 - v}}

        yes, no, other = vote("entailment"), vote("contradiction"), vote("neutral")
        for a, b in [(yes, no), (no, yes)]:
            self.assertEqual(reconcile([a, b], loc, passages)["abstention"], "conflict")
        self.assertEqual(reconcile([other, yes], loc, passages)["passage_index"], 1)
        self.assertEqual(
            reconcile([vote("entailment", 0.51), other], loc, passages)["abstention"],
            "insufficient_evidence",
        )

    def test_review_budget_and_duplicates(self):
        q = Request(
            capabilities=["verify_claim"],
            inputs={
                "claim": "C",
                "query": "Q",
                "passages": ["same  words", "same words"],
                "evidence_mode": "contrast",
            },
        )
        self.assertEqual(preview(q)["planning"]["steps"], ["rerank"])
        with patch(
            "model_pool_mcp.service._run_step",
            return_value={
                "capability": "rerank",
                "result": {"ranking": [{"index": 1}, {"index": 0}]},
            },
        ) as step:
            out = execute(q)
            self.assertEqual(out["status"], "abstain")
            self.assertEqual(out["error"]["code"], "insufficient_evidence")
            self.assertEqual(step.call_count, 1)
        for prompt in ("Verifica a afirmação", "Verify the claim"):
            with patch(
                "model_pool_mcp.service._run_step",
                return_value={
                    "capability": "rerank",
                    "result": {"ranking": [{"index": 1}, {"index": 0}]},
                },
            ):
                diagnostic = ask(
                    AskRequest(
                        instruction=prompt, inputs=q.inputs, presentation="diagnostic"
                    )
                )
            self.assertEqual(diagnostic["status"], "abstain")
            self.assertEqual(diagnostic["error"]["code"], "insufficient_evidence")
            self.assertEqual(
                diagnostic["failure_trace"]["code"], diagnostic["error"]["code"]
            )
        q.policy.exclude = ["rerank"]
        self.assertEqual(preview(q)["error"]["code"], "excluded")
        q.policy.exclude = []
        q.policy.risk = "critical"
        self.assertEqual(preview(q)["status"], "abstain")

    @unittest.skipUnless(find_spec("numpy"), "optional numeric backend")
    def test_large_critical_selection_and_cancellation(self):
        from model_pool_mcp.contracts import Inputs
        from model_pool_mcp.graph import independently_verify, selection_optimum

        data = Inputs(
            weights=[0, 100000, 180000, 1000000],
            values=[7, 10, 4, 500],
            capacity=250000,
        )
        # Reusing the 100000 item twice would falsely produce 27.
        self.assertEqual(selection_optimum(data), 17)
        proposal = {"selected": [0, 1], "total_value": 17}
        self.assertEqual(
            independently_verify("optimize", proposal, data), "knapsack_dp"
        )
        for choice in ([0, 1, 1], [0, True], [0, 2], [3]):
            with self.assertRaises(PoolError):
                independently_verify("optimize", {**proposal, "selected": choice}, data)

        def cancel():
            raise PoolError("cancelled", "Stop")

        with self.assertRaisesRegex(PoolError, "Stop"):
            selection_optimum(data, check=cancel)

    @unittest.skipUnless(find_spec("numpy"), "optional numeric backend")
    def test_vector_solver_against_brute_force(self):
        import itertools
        import random

        from model_pool_mcp.contracts import Inputs
        from model_pool_mcp.graph import selection_optimum

        rng = random.Random(3107)
        for _ in range(10):
            weights = [rng.randrange(0, 100001) for _ in range(10)]
            values = [rng.randrange(0, 1000001) for _ in weights]
            optimum = max(
                sum(v for v, x in zip(values, bits, strict=True) if x)
                for bits in itertools.product((0, 1), repeat=10)
                if sum(w for w, x in zip(weights, bits, strict=True) if x) <= 125000
            )
            self.assertEqual(
                selection_optimum(
                    Inputs(weights=weights, values=values, capacity=125000)
                ),
                optimum,
            )

    def test_relevance_budget_and_conflict_trace(self):
        claim = "Electricity is measured in Portugal"
        request = Request(
            capabilities=["verify_claim"],
            inputs={
                "claim": claim,
                "query": claim,
                "passages": [
                    claim,
                    "Electricity is not measured in Portugal",
                    "The train is late",
                ],
                "evidence_mode": "contrast",
            },
        )

        def fake_step(cap, req, **kwargs):
            if cap == "rerank":
                return {
                    "capability": cap,
                    "result": {"ranking": [{"index": i} for i in range(3)]},
                }
            self.assertEqual(req.inputs.passages, request.inputs.passages[:2])
            self.assertEqual(kwargs["options"]["no_anchor"], [2])
            return {
                "capability": cap,
                "result": {
                    "abstention": "conflict",
                    "reviews": [{"passage_index": 0}, {"passage_index": 1}],
                },
                "provenance": {"passage_indices": [0, 1]},
            }

        with patch("model_pool_mcp.service._run_step", side_effect=fake_step) as step:
            out = execute(request)
            self.assertEqual(step.call_count, 2)
            self.assertEqual(out["status"], "abstain")
            self.assertEqual(out["execution"]["steps"], ["rerank", "verify_claim"])
            self.assertEqual(out["error"]["code"], "conflict")
            self.assertEqual(out["result"], {})
            self.assertEqual(out["evidence"][-1]["depends_on"], ["e0"])
            self.assertEqual(out["evidence"][-1]["location"]["passage_indices"], [0, 1])
            request.policy.max_steps = 1
            limited = execute(request)
            self.assertEqual(limited["error"]["code"], "step_budget")
            self.assertEqual(step.call_count, 3)

    def test_contrast_cannot_use_one_source_for_two(self):
        strong = {
            "relation": "entailment",
            "scores": {"entailment": 0.99, "neutral": 0.01},
        }
        weak = {
            "relation": "entailment",
            "scores": {"entailment": 0.55, "neutral": 0.45},
        }
        first = {"index": 0, "page": {"source": 0, "page": 1}}
        second = {"index": 1, "page": {"source": 1, "page": {"start": 0, "end": 2}}}
        for loc, votes in [
            ([first], [strong]),
            ([first, first], [strong, strong]),
            ([first, second], [strong, weak]),
            ([first, {**second, "review_only": True}], [strong, strong]),
        ]:
            answer = reconcile(votes, loc, ["evidence"] * len(loc), sources=2)
            self.assertEqual(answer["abstention"], "insufficient_evidence")
            self.assertEqual(answer["unconfirmed_sources"], [1])
        self.assertEqual(
            reconcile([strong, strong], [first, second], ["A", "B"], sources=2)[
                "relation"
            ],
            "entailment",
        )
        disputed = reconcile(
            [strong],
            [first],
            ["O mercado central está fechado"],
            claim="O mercado central está aberto",
        )
        self.assertEqual(disputed["abstention"], "conflict")
        self.assertEqual(disputed["claim_conflicts"], [0])

    def test_unanchored_challenger_can_only_veto(self):
        locations = [{"index": 2, "review_only": True}, {"index": 0}]
        yes = {
            "relation": "entailment",
            "scores": {"entailment": 0.97, "neutral": 0.03},
        }
        neutral = {
            "relation": "neutral",
            "scores": {"entailment": 0.03, "neutral": 0.97},
        }
        no = {
            "relation": "contradiction",
            "scores": {"contradiction": 0.9, "neutral": 0.1},
        }
        self.assertEqual(
            reconcile([yes, neutral], locations, ["A", "B"])["abstention"],
            "insufficient_evidence",
        )
        self.assertEqual(
            reconcile([yes, no], locations, ["A", "B"])["abstention"], "conflict"
        )
        pair = reconcile([yes, yes], locations, ["A", "B"], [[2, 0]])
        self.assertEqual(pair["abstention"], "conflict")
        self.assertEqual(pair["conflicting_pairs"], [[2, 0]])
        self.assertEqual(
            reconcile([yes, yes], locations, ["A", "B"])["passage_index"], 0
        )

    def test_symbolic_veto_only_with_shared_context(self):
        from model_pool_mcp.search import opposing_states

        self.assertTrue(
            opposing_states(
                "O pedido de transporte foi aprovado.",
                "O pedido de transporte foi rejeitado.",
            )
        )
        self.assertTrue(
            opposing_states(
                "The access token is active.", "The access token is inactive."
            )
        )
        self.assertFalse(
            opposing_states(
                "The access token is active.", "The access token is not inactive."
            )
        )
        self.assertFalse(
            opposing_states(
                "The access token is active.", "The customer card is inactive."
            )
        )
        self.assertFalse(
            opposing_states(
                "The access token was active in 2024.",
                "The access token was inactive in 2025.",
            )
        )
        self.assertFalse(
            opposing_states("An open or closed gate", "The gate is closed.")
        )
