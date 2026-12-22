"""Reproducible routing checks without downloaded weights."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, PoolError, Request
from model_pool_mcp.daily import dispatch
from model_pool_mcp.retrieval import ranks
from model_pool_mcp.service import execute, preview, resolve


def request(query="ferry", **policy):
    return Request(
        capabilities=["rerank"],
        inputs={
            "query": query,
            "passages": ["Ferry schedule", "Boat crossing times", "Meeting"],
            "retrieval_mode": "cooperative",
        },
        policy=policy,
    )


class Retrieval(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(
            os.environ, MODEL_POOL_HOME=tmp.name, MODEL_POOL_MINILM_RESEARCH="1"
        )
        env.start()
        self.addCleanup(env.stop)
        for mock in (
            patch("model_pool_mcp.service.available_mib", return_value=20000),
            patch(
                "model_pool_mcp.service.installed", return_value={"revision": "fixture"}
            ),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def test_default_and_research_do_not_compete(self):
        self.assertEqual(resolve("embed", "pt")[0]["id"], "e5-small")
        req = request()
        req.inputs.retrieval_mode = "rerank"
        self.assertEqual(
            preview(req)["planning"]["graph"][0]["provider"]["id"], "mmarco-minilm"
        )
        with patch("model_pool_mcp.service._run_step") as worker:
            plan = preview(request())["planning"]["graph"]
            self.assertEqual(
                [n["provider"]["id"] for n in plan[:-1]],
                ["e5-small", "paraphrase-minilm"],
            )
            worker.assert_not_called()

    def test_preview_reserves_native_step_and_accounts_for_fallback(self):
        for policy, order, skipped in (
            (
                {"max_steps": 1},
                [],
                {"e5-small": "step_budget", "paraphrase-minilm": "step_budget"},
            ),
            ({"max_steps": 2}, ["e5-small"], {"paraphrase-minilm": "step_budget"}),
            (
                {"max_steps": 2, "exclude_models": ["e5-small"]},
                ["paraphrase-minilm"],
                {"e5-small": "model_excluded"},
            ),
            (
                {"exclude": ["embed"]},
                [],
                {"e5-small": "excluded", "paraphrase-minilm": "excluded"},
            ),
        ):
            with (
                self.subTest(policy=policy),
                patch("model_pool_mcp.service._run_step") as worker,
            ):
                out = preview(request("private", **policy))
                selection = out["planning"]["retrieval_selection"]
                self.assertEqual(selection["encoder_order"], order)
                self.assertEqual(selection["skipped"], skipped)
                self.assertEqual(selection["insufficient_evidence"], not order)
                self.assertEqual(selection["native"], "none")
                self.assertNotIn("private", str(selection))
                self.assertEqual(out["execution"]["steps_used"], 0)
                worker.assert_not_called()

    def test_price_only_encoders_that_might_run(self):
        for req, count in (
            (request("Ferry schedule"), 0),
            (request(max_steps=1), 0),
            (request(exclude=["embed"]), 0),
            (request(max_steps=2), 1),
            (request(exclude_models=["e5-small"]), 1),
            (request(), 2),
        ):
            req.policy.max_seconds = 1
            with (
                self.subTest(count=count),
                patch(
                    "model_pool_mcp.service.profile",
                    return_value={
                        "status": "experimental",
                        "samples": 2,
                        "latency_ms": 600,
                    },
                ),
                patch("model_pool_mcp.service._run_step") as worker,
            ):
                plan = preview(req)["planning"]
                worker.assert_not_called()
                cost = plan["cost_review"]
                self.assertIsNone(cost["selected"]["profiled_ms"])
                self.assertIsNone(cost["measured_model_ms"])
                projected = cost["with_encoders"]
                self.assertEqual(projected["steps"], 1 + count)
                self.assertEqual(projected["profiled_ms"], count * 600 or None)
                self.assertEqual(projected["deadline_risk"], count == 2)
                self.assertEqual(
                    [p["provider"] for p in projected["participants"]],
                    plan["retrieval_selection"]["encoder_order"],
                )
                self.assertEqual(projected["unavailable"], {})

    def test_preview_distinguishes_lexical_and_pending_consensus(self):
        exact = preview(request(" Ferry schedule "))["planning"]["retrieval_selection"]
        self.assertEqual(exact["native"], "exact")
        self.assertEqual(exact["encoder_order"], [])
        self.assertEqual(set(exact["skipped"].values()), {"exact_match"})
        self.assertFalse(exact["insufficient_evidence"])
        lexical = preview(request())["planning"]["retrieval_selection"]
        self.assertTrue(lexical["may_stop_on_consensus"])
        self.assertEqual(lexical["native"], "bm25")
        self.assertEqual(lexical["encoder_order"], ["e5-small", "paraphrase-minilm"])
        tied = request()
        tied.inputs.passages = ["A ferry", "B ferry"]
        self.assertFalse(
            preview(tied)["planning"]["retrieval_selection"]["may_stop_on_consensus"]
        )

    def test_preview_defers_file_votes(self):
        path = self.root / "sample.txt"
        path.write_text("before\nferry\nferry\nafter")
        req = AskRequest(
            preview=True,
            instruction="Procura semântica",
            inputs={"query": "ferry", "retrieval_mode": "cooperative"},
        )
        with patch("model_pool_mcp.service._run_step") as worker:
            out = dispatch(req, path=path)
            worker.assert_not_called()
        selection = out["plan"]["retrieval_selection"]
        self.assertEqual(selection["native"], "pending")
        self.assertFalse(selection["insufficient_evidence"])
        self.assertEqual(selection["encoder_order"], ["e5-small", "paraphrase-minilm"])

    def test_limit_and_exclusion_protect_all_paths(self):
        with patch("model_pool_mcp.service._run_step") as worker:
            for policy, code in (
                ({"max_steps": 1}, "step_budget"),
                ({"max_mib": 10}, "resource_budget"),
                ({"exclude": ["embed"]}, "excluded"),
            ):
                out = execute(request(**policy))
                self.assertEqual(out["result"]["participants"], ["bm25"])
                self.assertEqual(set(out["result"]["skipped"].values()), {code})
                missing = execute(request("unseen", **policy))
                self.assertEqual(missing["status"], "abstain")
                self.assertEqual(missing["errors"][0]["code"], "insufficient_evidence")
                self.assertFalse(missing["result"])
            for policy, code in (
                ({"exclude": ["rerank"]}, "excluded"),
                ({"minimum_quality": "qualified"}, "quality_threshold"),
                ({"risk": "critical"}, "independent_verification_unavailable"),
            ):
                self.assertEqual(execute(request(**policy))["error"]["code"], code)
            with patch.dict(os.environ, MODEL_POOL_MIN_QUALITY="qualified"):
                self.assertEqual(
                    execute(request())["error"]["code"], "quality_threshold"
                )
            worker.assert_not_called()

    def test_file_origins_and_exact_tie(self):
        self.assertEqual(ranks([5, 3, 5]), {"000": 1.5, "002": 1.5, "001": 3})
        path = self.root / "sample.txt"
        path.write_text("before\nferry\nferry\nafter")
        req = AskRequest(
            instruction="Procura semântica",
            inputs={"query": "ferry", "retrieval_mode": "cooperative"},
        )
        out = dispatch(req, path=path)
        self.assertEqual(out["execution"]["models_loaded"], 0)
        self.assertEqual(out["result"]["tied_first"], [1, 2])
        self.assertEqual(out["result"]["ranking"][0]["line"], 2)
        self.assertIn("Empate", out["answer"])
        self.assertNotIn("before", out["answer"])

    def test_claim_verifier_never_uses_rank_as_logit(self):
        req = request()
        req.capabilities = ["verify_claim"]
        req.inputs.claim = "The ferry runs daily"
        self.assertEqual(preview(req)["error"]["code"], "unsupported_combination")

    def test_missing_encoder_runtime_preserves_lexical_result(self):
        with (
            patch("model_pool_mcp.service.find_spec", return_value=None),
            patch("model_pool_mcp.service._run_step") as worker,
        ):
            req = request()
            plan = preview(req)["planning"]["retrieval_selection"]
            out = execute(req)
            worker.assert_not_called()
        self.assertEqual(plan["encoder_order"], [])
        self.assertEqual(out["execution"]["models_loaded"], 0)
        self.assertEqual(out["result"]["participants"], ["bm25"])
        self.assertEqual(out["result"]["skipped"]["e5-small"], "dependency_missing")

    def test_lexical_stop_is_optional_and_auditable(self):
        inputs = {
            "retrieval_mode": "cooperative",
            "query": "barcos saem porto",
            "passages": ["ilha", "Os barcos saem do porto", "comboio", "mar"],
            "context_size": 3,
        }
        req = Request(
            capabilities=["rerank"],
            inputs={**inputs, "retrieval_stop": "lexical_margin"},
        )
        with patch("model_pool_mcp.service._run_step") as worker:
            plan = preview(req)["planning"]
            self.assertEqual(plan["retrieval_stop"]["minimum_score_ratio"], 1.75)
            self.assertEqual(plan["retrieval_selection"]["encoder_order"], [])
            self.assertEqual(
                set(plan["retrieval_selection"]["skipped"].values()), {"lexical_margin"}
            )
            self.assertEqual(plan["graph"][0]["condition"], "no_lexical_stop")
            out = execute(req)
            worker.assert_not_called()
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["execution"]["steps_used"], 1)
        self.assertEqual(out["execution"]["models_loaded"], 0)
        result = out["result"]
        self.assertEqual(result["context"]["anchors"], [1])
        self.assertEqual(result["lexical_review"]["rare_terms"], 3)
        self.assertEqual(result["participants"], ["bm25"])
        self.assertEqual(set(result["skipped"].values()), {"lexical_margin"})
        self.assertNotIn("porto", json.dumps(result["lexical_review"]))
        ordinary = Request(
            capabilities=["rerank"], inputs=inputs, policy={"exclude": ["embed"]}
        )
        baseline = execute(ordinary)
        self.assertNotIn("lexical_review", baseline["result"])
        self.assertNotIn("retrieval_stop", baseline["planning"])
        self.assertEqual(result["ranking"], baseline["result"]["ranking"])

    def test_lexical_stop_rejects_weak_and_tied_evidence(self):
        from model_pool_mcp.retrieval import lexical

        for q, docs in (
            ("red green blue", ["red green blue", "blue green red", "yellow", "white"]),
            ("red red red", ["red green", "blue", "black", "yellow"]),
            ("red green blue", ["red green blue", "white", "black"]),
            ("red green blue", ["red green blue", "red", "green", "blue"]),
            ("red green blue", ["orange", "pink", "yellow", "black"]),
            ("red green blue", []),
        ):
            review = {}
            self.assertEqual(lexical(q, docs, review=review), lexical(q, docs))
            self.assertFalse(review["stop"])

    def test_lexical_stop_preserves_escalation_and_quality_limits(self):
        req = request()
        req.inputs.retrieval_stop = "lexical_margin"

        def encode(cap, req, *, options, **kwargs):
            name = options["encoder"]
            return {
                "capability": cap,
                "provenance": {"model": name},
                "result": {"similarities": [0.2, 0.9, 0.1], "representation_id": name},
            }

        with patch("model_pool_mcp.service._run_step", side_effect=encode) as worker:
            out = execute(req)
            self.assertFalse(out["result"]["lexical_review"]["stop"])
            self.assertEqual(worker.call_count, 2)
            req.policy.minimum_quality = "qualified"
            self.assertEqual(execute(req)["error"]["code"], "quality_threshold")
            self.assertEqual(worker.call_count, 2)
        for extra in (
            {"retrieval_mode": "dual_cosine"},
            {"retrieval_mode": "rerank"},
            {"context_size": 2, "context_anchors": 2},
        ):
            with self.assertRaises(ValueError):
                Request(
                    capabilities=["rerank"], inputs={**req.inputs.model_dump(), **extra}
                )

    def supported(self, limit=2, **policy):
        req = request("ferry schedule", **policy)
        req.inputs.passages = ["ferry schedule west", "ferry east", "bus only"]
        req.inputs.retrieval_support_limit = limit
        return req

    def votes(self, primary, secondary=None):
        def encode(cap, req, *, options, **kwargs):
            name = options["encoder"]
            values = primary if name == "e5-small" else secondary
            self.assertIsNotNone(values)
            if isinstance(values, PoolError):
                raise values
            return {
                "capability": cap,
                "provenance": {"model": name},
                "result": {"similarities": values, "representation_id": name},
            }

        return patch("model_pool_mcp.service._run_step", side_effect=encode)

    def test_support_contract(self):
        req = self.supported()
        for changes in (
            {"retrieval_mode": "rerank"},
            {"retrieval_mode": "dual_cosine"},
            {"retrieval_stop": "lexical_margin"},
            {"context_size": 2, "context_anchors": 2},
            *({"retrieval_support_limit": k} for k in (0, -1, 17, 1.5, True, "2")),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                Request(
                    capabilities=["rerank"],
                    inputs={**req.inputs.model_dump(), **changes},
                )
        with patch("model_pool_mcp.service._run_step") as worker:
            for policy, code in (
                ({"minimum_quality": "qualified"}, "quality_threshold"),
                ({"risk": "critical"}, "independent_verification_unavailable"),
            ):
                self.assertEqual(
                    execute(self.supported(**policy))["error"]["code"], code
                )
            worker.assert_not_called()

    def test_support_exact_and_no_overlap(self):
        with patch("model_pool_mcp.service._run_step") as worker:
            req = self.supported()
            req.inputs.query = "bus only"
            out = execute(req)
            self.assertEqual(out["result"]["support"]["decision"], "exact")
            self.assertEqual(out["execution"]["models_loaded"], 0)
            for query, reason in (
                ("other", "no_lexical_support"),
                ("bus only", "ambiguous_exact"),
            ):
                req.inputs.query = query
                req.inputs.passages[0] = "bus only"
                plan = preview(req)["planning"]["retrieval_selection"]
                self.assertTrue(plan["insufficient_evidence"])
                self.assertEqual(plan["encoder_order"], [])
                out = execute(req)
                self.assertEqual(out["status"], "abstain")
                self.assertEqual(out["errors"][0]["support"]["decision"], reason)
            worker.assert_not_called()

    def test_literal_contract(self):
        values = self.supported().inputs.model_dump()
        for bad in (
            [],
            [""],
            [" leading"],
            ["x\nz"],
            ["x", "x"],
            ["x" * 161],
            [True],
            list("123456789"),
            "x",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Request(inputs={**values, "retrieval_literals": bad})
        with self.assertRaises(ValueError):
            Request(
                inputs={
                    **values,
                    "retrieval_support_limit": None,
                    "retrieval_literals": ["x"],
                }
            )

    def test_missing_literal_before_models_or_context(self):
        req = self.supported(include_intermediate=True)
        req.inputs.retrieval_literals = ["west", "east"]
        req.inputs.context_size = 3
        with patch("model_pool_mcp.service._run_step") as worker:
            plan = preview(req)["planning"]
            self.assertEqual(plan["retrieval_literal_count"], 2)
            self.assertEqual(plan["retrieval_selection"]["encoder_order"], [])
            self.assertTrue(plan["retrieval_selection"]["insufficient_evidence"])
            out = execute(req)
            self.assertEqual(out["status"], "abstain")
            self.assertEqual(out["errors"][0]["support"]["decision"], "missing_literal")
            self.assertEqual(out["execution"]["models_loaded"], 0)
            for value in ("west", "east"):
                self.assertNotIn(value, json.dumps([plan, out]))
            worker.assert_not_called()

    def test_literal_rejects_embedded_strings_and_does_not_break_exact_ties(self):
        req = self.supported()
        query = "ferry-west --help-extra 3.14 edição cafe\u0301 ID_20 1,25"
        req.inputs.passages[0] = req.inputs.query = query
        with patch("model_pool_mcp.service._run_step") as worker:
            for literal in ("west", "--help", "3", "14", "Edição", "cafe", "ID", "25"):
                req.inputs.retrieval_literals = [literal]
                self.assertTrue(
                    preview(req)["planning"]["retrieval_selection"][
                        "insufficient_evidence"
                    ]
                )
                self.assertEqual(
                    execute(req)["errors"][0]["support"]["decision"], "missing_literal"
                )
            req.inputs.retrieval_literals = ["edição", "3.14"]
            out = execute(req)
            support = out["result"]["support"]
            self.assertEqual(support["decision"], "exact")
            self.assertEqual(
                [query[s["start"] : s["end"]] for s in support["literal_spans"]],
                req.inputs.retrieval_literals,
            )
            req.inputs.passages[1] = query
            self.assertEqual(
                execute(req)["errors"][0]["support"]["decision"], "ambiguous_exact"
            )
            worker.assert_not_called()

    def test_missing_literal_on_winner_cannot_redirect_or_load_reviewer(self):
        req = self.supported(include_intermediate=True)
        req.inputs.retrieval_literals = ["west"]
        with self.votes([0, 1, 0]) as worker:
            out = execute(req)
            self.assertEqual(out["status"], "abstain")
            self.assertEqual(out["errors"][0]["support"]["decision"], "missing_literal")
            self.assertEqual(worker.call_count, 1)
            self.assertIsNone(worker.call_args.args[1].inputs.retrieval_literals)
            for field in ("evidence", "result", "result_evidence", "operations"):
                self.assertFalse(out.get(field))
            self.assertNotIn("west", json.dumps(out))

    def test_ineligible_leader_needs_review_budget(self):
        req = self.supported(max_steps=2)
        req.inputs.retrieval_literals = ["east"]
        with patch("model_pool_mcp.service._run_step") as worker:
            self.assertEqual(
                preview(req)["planning"]["retrieval_selection"]["encoder_order"], []
            )
            self.assertEqual(
                execute(req)["errors"][0]["support"]["decision"], "missing_reviewer"
            )
            worker.assert_not_called()
        req.policy.max_steps = 3
        with self.votes([0, 1, 0], [0, 1, 0]):
            out = execute(req)
            self.assertEqual(out["result"]["tied_first"], [1])
            self.assertEqual(
                out["result"]["support"]["literal_spans"], [{"start": 6, "end": 10}]
            )

    def test_literal_check_preserves_original_indices_and_scores(self):
        req = self.candidate_request()
        with self.votes([0, 1]):
            original = execute(req)["result"]
            req.inputs.retrieval_literals = ["west", "schedule"]
            checked = execute(req)["result"]
            self.assertEqual(checked["ranking"], original["ranking"])
            self.assertEqual(checked["tied_first"], [3])
            self.assertEqual(
                checked["support"]["literal_spans"],
                [{"start": 15, "end": 19}, {"start": 6, "end": 14}],
            )

    def test_literal_file_uses_offsets_within_selected_passage(self):
        path = self.root / "source.txt"
        path.write_text("primeiro\n  Íris --cor-fixa, --cor azul.\nfim")
        req = AskRequest(
            instruction="Procura semântica",
            inputs={
                "query": "Íris --cor-fixa, --cor azul.",
                "retrieval_mode": "cooperative",
                "retrieval_support_limit": 1,
                "retrieval_literals": ["--cor", "Íris"],
            },
        )
        with patch("model_pool_mcp.service._run_step") as worker:
            result = dispatch(req, path=path)["result"]
            hit = result["ranking"][0]
            self.assertEqual(hit["line"], 2)
            self.assertEqual(
                result["support"]["literal_spans"][0]["start"],
                hit["text"].rindex("--cor"),
            )
            worker.assert_not_called()

    def test_support_first_or_second(self):
        for limit in (1, 2):
            req = self.supported(limit)
            with self.votes([0.9, 0.2, 0.1]) as worker:
                plan = preview(req)["planning"]
                self.assertEqual(plan["retrieval_support_limit"], limit)
                self.assertEqual(
                    len(plan["retrieval_selection"]["encoder_order"]), limit
                )
                self.assertEqual(
                    plan["graph"][1]["condition"], "eligible_primary_needs_confirmation"
                )
                out = execute(req)
                worker.assert_called_once()
            self.assertEqual(out["result"]["support"]["decision"], "bm25")
            self.assertEqual(out["result"]["skipped"]["paraphrase-minilm"], "consensus")
        with self.votes([0.1, 0.9, 0.5], [0.4, 0.8, 0.2]) as worker:
            out = execute(self.supported())
            self.assertEqual(worker.call_count, 2)
        r = out["result"]
        self.assertEqual(r["method"], "corroborated_primary")
        self.assertEqual(r["tied_first"], [1])
        self.assertEqual([x["index"] for x in r["ranking"]], [1, 2, 0])
        self.assertEqual(r["support"]["decision"], "paraphrase-minilm")
        self.assertEqual(out["evidence"][-1]["provenance"]["support"], r["support"])
        self.assertEqual(out["evidence"][-1]["depends_on"], ["e0", "e1"])
        self.assertEqual(out["execution"]["steps_used"], 3)

    def test_support_withholds_all_intermediate_values(self):
        for a, b, reason in (
            ([0, 0, 1], None, "outside_limit"),
            ([1, 1, 0], None, "ambiguous_primary"),
            ([0, 1, 0], [1, 0, 0], "unconfirmed"),
            ([0, 1, 0], [1, 1, 0], "unconfirmed"),
        ):
            req = self.supported(include_intermediate=True)
            with self.subTest(reason=reason), self.votes(a, b) as worker:
                out = execute(req)
                self.assertEqual(worker.call_count, 1 + int(b is not None))
                self.assertEqual(out["status"], "abstain")
                self.assertEqual(out["errors"][0]["support"]["decision"], reason)
                self.assertEqual(out["execution"]["models_loaded"], worker.call_count)
                for field in ("evidence", "result", "result_evidence", "operations"):
                    self.assertFalse(out.get(field))
                self.assertNotIn("ferry east", json.dumps(out))

    def test_support_primary_is_required(self):
        with patch("model_pool_mcp.service._run_step") as worker:
            for policy in (
                {"exclude_models": ["e5-small"]},
                {"max_steps": 1},
                {"exclude": ["embed"]},
                {"max_mib": 10},
            ):
                req = self.supported(**policy)
                self.assertEqual(
                    preview(req)["planning"]["retrieval_selection"]["encoder_order"], []
                )
                out = execute(req)
                self.assertEqual(out["status"], "abstain")
                self.assertEqual(out["execution"]["models_loaded"], 0)
            worker.assert_not_called()
        with self.votes(PoolError("token_limit", "private")) as worker:
            out = execute(self.supported())
            worker.assert_called_once()
        self.assertEqual(out["errors"][0]["support"]["decision"], "missing_primary")
        self.assertIsNone(out["execution"]["models_loaded"])
        self.assertNotIn("private", json.dumps(out))

    def test_support_caps_tied_groups_and_admission(self):
        req = self.supported()
        req.inputs.passages = ["ferry west", "ferry east", "ferry north"]
        with patch("model_pool_mcp.service._run_step") as worker:
            self.assertEqual(
                execute(req)["errors"][0]["support"]["decision"], "no_lexical_support"
            )
            req.inputs.passages[2] = "bus north"
            for policy in ({"max_steps": 2}, {"exclude_models": ["paraphrase-minilm"]}):
                req.policy = self.supported(**policy).policy
                plan = preview(req)["planning"]["retrieval_selection"]
                self.assertTrue(plan["insufficient_evidence"])
                self.assertEqual(plan["encoder_order"], [])
                out = execute(req)
                self.assertEqual(
                    out["errors"][0]["support"]["decision"], "missing_reviewer"
                )
            worker.assert_not_called()
        req.policy = self.supported().policy
        with self.votes([0.7, 0.1, 0.2], [0.6, 0.2, 0.1]):
            self.assertEqual(execute(req)["result"]["tied_first"], [0])

    def test_support_keeps_one_anchor_and_file_location(self):
        path = self.root / "source.txt"
        path.write_text("ferry schedule west\nferry east\nbus only")
        req = AskRequest(
            instruction="Procura semântica",
            inputs={
                "query": "ferry schedule",
                "retrieval_mode": "cooperative",
                "retrieval_support_limit": 2,
            },
        )
        with self.votes([0.2, 0.9, 0.1], [0.3, 0.8, 0.2]):
            out = dispatch(req, path=path)
            self.assertIn("ferry east", out["answer"])
            self.assertNotIn("west", out["answer"])
            self.assertEqual(out["result"]["ranking"][0]["line"], 2)
            req.inputs.context_size = 2
            context = dispatch(req, path=path)["result"]["context"]
            self.assertEqual(context["anchors"], [1])

    def candidate_request(self, limit=1, **policy):
        req = self.supported(limit, **policy)
        req.inputs.passages = [
            "train",
            "ferry east",
            "bus only",
            "ferry schedule west",
            "ferry north on a different longer route",
        ]
        req.inputs.retrieval_candidate_limit = 2
        return req

    def test_candidate_contract(self):
        req = self.candidate_request()
        for changes in (
            {"retrieval_support_limit": None},
            {"retrieval_support_limit": 3},
            *({"retrieval_candidate_limit": k} for k in (0, 1, 17, 1.5, True, "2")),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                Request(
                    capabilities=["rerank"],
                    inputs={**req.inputs.model_dump(), **changes},
                )

    def test_shortlist_keeps_global_ballots_and_coordinates(self):
        req = self.candidate_request()
        plan = preview(req)["planning"]
        self.assertEqual(plan["retrieval_candidate_limit"], 2)
        self.assertEqual(plan["retrieval_selection"]["candidate_count"], 2)
        self.assertEqual(plan["retrieval_selection"]["encoder_order"], ["e5-small"])
        self.assertEqual(
            plan["graph"][0]["condition"], "at_least_two_lexical_candidates"
        )
        with self.votes([0.3, 0.9]) as worker:
            out = execute(req)
            worker.assert_called_once()
            call = worker.call_args
            self.assertEqual(call.args[1].inputs.passages, [])
            self.assertEqual(
                call.kwargs["options"]["candidates"],
                ["ferry east", "ferry schedule west"],
            )
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["evidence"][0]["location"]["candidate_indices"], [1, 3])
        result = out["result"]
        self.assertEqual(result["tied_first"], [3])
        self.assertEqual(result["support"]["candidate_count"], 2)
        self.assertEqual(result["support"]["decision"], "bm25")
        self.assertEqual(len(result["ranking"]), 5)
        last = result["ranking"][-1]
        self.assertEqual((last["score"], last["ranks"]), (0.0, {"bm25": 3.0}))
        self.assertEqual(req.inputs.passages[2], "bus only")

    def test_shortlist_preserves_both_models_in_source_order(self):
        req = self.candidate_request(2)
        with self.votes([0.9, 0.3], [0.8, 0.2]) as worker:
            out = execute(req)
            self.assertEqual(worker.call_count, 2)
        self.assertEqual(out["result"]["tied_first"], [1])
        self.assertEqual(out["result"]["support"]["decision"], "paraphrase-minilm")
        for step in out["evidence"][:2]:
            self.assertEqual(step["location"]["candidate_indices"], [1, 3])
        self.assertEqual(out["evidence"][-1]["depends_on"], ["e0", "e1"])
        with self.votes([0.9, 0.3], [0.2, 0.8]):
            req.policy.include_intermediate = True
            out = execute(req)
            self.assertEqual(out["status"], "abstain")
            self.assertEqual(out["errors"][0]["support"]["decision"], "unconfirmed")
            self.assertNotIn("ferry east", json.dumps(out))

    def test_shortlist_never_fabricates_consensus_from_one_candidate(self):
        req = self.candidate_request()
        with patch("model_pool_mcp.service._run_step") as worker:
            for samples, count in (
                (["ferry schedule west", "ferry east", "ferry north", "bus only"], 1),
                (["ferry schedule west", "bus only"], 1),
                (["ferry west", "ferry east", "ferry north"], 0),
            ):
                req.inputs.passages = samples
                plan = preview(req)["planning"]["retrieval_selection"]
                self.assertEqual(plan["encoder_order"], [])
                self.assertEqual(plan["candidate_count"], count)
                self.assertTrue(plan["insufficient_evidence"])
                out = execute(req)
                self.assertEqual(out["status"], "abstain")
                self.assertEqual(
                    out["errors"][0]["support"]["decision"], "insufficient_candidates"
                )
            req.inputs.query = "ferry east"
            out = execute(req)
            self.assertEqual(out["result"]["support"]["decision"], "exact")
            self.assertEqual(out["result"]["tied_first"], [1])
            worker.assert_not_called()

    def test_shortlist_respects_admission_and_step_limits(self):
        for policy in (
            {"exclude": ["embed"]},
            {"max_steps": 1},
            {"exclude_models": ["e5-small"]},
        ):
            with (
                self.subTest(policy=policy),
                patch("model_pool_mcp.service._run_step") as worker,
            ):
                req = self.candidate_request(**policy)
                self.assertEqual(
                    preview(req)["planning"]["retrieval_selection"]["encoder_order"], []
                )
                out = execute(req)
                self.assertEqual(out["status"], "abstain")
                self.assertEqual(out["execution"]["models_loaded"], 0)
                worker.assert_not_called()
        req = self.candidate_request(2, max_steps=2)
        with self.votes([0.9, 0.3]) as worker:
            out = execute(req)
            self.assertEqual(out["status"], "abstain")
            self.assertEqual(
                out["errors"][0]["support"]["decision"], "missing_reviewer"
            )
            self.assertEqual(out["execution"]["steps_used"], 2)
            worker.assert_called_once()

    def test_shortlist_file_source_context_and_refusal(self):
        path = self.root / "source.txt"
        lines = ["bus only"] * 21 + ["ferry east", "transfer", "ferry schedule west"]
        path.write_text("\n".join(lines))
        req = AskRequest(
            instruction="Procura semântica",
            inputs={
                "query": "ferry schedule",
                "retrieval_mode": "cooperative",
                "retrieval_support_limit": 1,
                "retrieval_candidate_limit": 2,
                "context_size": 2,
            },
        )
        with self.votes([0.2, 0.8]):
            out = dispatch(req, path=path)
            result = out["result"]
            self.assertEqual(result["candidates"], 24)
            self.assertEqual(result["ranking"][0]["line"], 24)
            self.assertEqual(result["context"]["anchors"], [23])
            self.assertEqual(
                [p["line"] for p in result["context"]["passages"]], [23, 24]
            )
        with self.votes([0.8, 0.2]):
            out = dispatch(req, path=path)
            self.assertEqual(out["status"], "abstain")
            self.assertEqual(out["issues"][0]["support"]["decision"], "outside_limit")
            self.assertNotIn("ferry east", json.dumps(out))

    def test_conditional_and_recovery(self):
        predictions = {}

        def encode(cap, req, *, options, **kwargs):
            name = options["encoder"]
            scores = predictions[name]
            if isinstance(scores, str):
                raise PoolError(scores, "failed")
            return {
                "capability": cap,
                "provenance": {"model": name},
                "result": {"similarities": scores, "representation_id": name},
            }

        with patch("model_pool_mcp.service._run_step", side_effect=encode):
            predictions["e5-small"] = [0.9, 0.2, 0.1]
            out = execute(request())
            self.assertEqual(out["result"]["skipped"]["paraphrase-minilm"], "consensus")
            self.assertEqual(out["execution"]["steps_used"], 2)
            predictions["e5-small"] = [0.1, 0.9, 0.2]
            predictions["paraphrase-minilm"] = [0.1, 0.9, 0.2]
            out = execute(request("times ferry schedule"))
            self.assertTrue(out["result"]["disagreement"])
            self.assertEqual(out["result"]["ranking"][0]["index"], 1)
            self.assertEqual(out["execution"]["models_loaded"], 2)
            self.assertEqual(out["evidence"][-1]["depends_on"], ["e0", "e1"])
            self.assertEqual(out["evidence"][1]["depends_on"], [])
            self.assertNotIn("result", out["operations"][0])
            self.assertEqual(
                execute(request(max_steps=2))["execution"]["steps_used"], 2
            )
            predictions["paraphrase-minilm"] = "token_limit"
            out = execute(request("Crossings"))
            self.assertIsNone(out["execution"]["models_loaded"])
            self.assertNotIn("rejected_encoders", out["execution"])
            self.assertEqual(out["result"]["participants"], ["e5-small"])
            self.assertEqual(
                out["result"]["skipped"]["paraphrase-minilm"], "token_limit"
            )
            predictions["paraphrase-minilm"] = "cancelled"
            self.assertEqual(
                execute(request("Crossings"))["error"]["code"], "cancelled"
            )

    def rejected(self, loaded=True, peak=345):
        response = {
            "error": {"code": "token_limit", "message": "raw worker text"},
            "encoder_loaded": loaded,
            "peak_worker_rss_kib": peak,
        }
        return json.dumps(response), "", 234

    def test_runtime_failure_never_substitutes_another_encoder(self):
        for code in (
            "resource_budget",
            "quality_threshold",
            "model_unavailable",
            "model_excluded",
        ):
            with (
                self.subTest(code=code),
                patch(
                    "model_pool_mcp.service._run_step",
                    side_effect=PoolError(code, "failed"),
                ) as worker,
            ):
                out = execute(request())
                self.assertEqual(out["error"]["code"], code)
                self.assertIsNone(out["execution"]["models_loaded"])
                self.assertNotIn("evidence", out)
                worker.assert_called_once()

    def test_refusal_after_recheck_keeps_lexical_fallback(self):
        from model_pool_mcp.service import ProviderRefusal

        with patch(
            "model_pool_mcp.service._run_step",
            side_effect=ProviderRefusal("resource_budget", "admission"),
        ):
            out = execute(request())
        self.assertEqual(out["result"]["participants"], ["bm25"])
        self.assertEqual(out["execution"]["models_loaded"], 0)
        self.assertEqual(set(out["result"]["skipped"].values()), {"resource_budget"})

    def test_memory_takes_priority_over_token_recovery(self):
        with (
            patch("model_pool_mcp.service.subprocess.Popen") as proc,
            patch(
                "model_pool_mcp.service.supervise",
                return_value=self.rejected(peak=3500 * 1024 + 1),
            ),
        ):
            proc.return_value.returncode = 0
            req = request(max_mib=3500)
            req.allow_partial = True
            out = execute(req)
        proc.assert_called_once()
        self.assertEqual(out["error"]["code"], "resource_budget")
        self.assertEqual(
            out["execution"]["memory_failure"],
            {
                "cause": "worker",
                "budget_mib": 3500,
                "peak_tree_rss_kib": 3500 * 1024 + 1,
            },
        )
        self.assertNotIn("rejected_encoders", out["execution"])
        self.assertNotIn("raw worker text", str(out))
        self.assertNotIn("result", out)

    def test_rejected_loads_are_costs_only(self):
        with (
            patch("model_pool_mcp.service.subprocess.Popen") as proc,
            patch("model_pool_mcp.service.supervise", return_value=self.rejected()),
        ):
            proc.return_value.returncode = 0
            out = execute(request())
        self.assertEqual(out["status"], "ok", out)
        self.assertEqual(out["result"]["participants"], ["bm25"])
        self.assertEqual(out["execution"]["models_loaded"], 2)
        self.assertEqual(out["execution"]["peak_tree_rss_kib"], 345)
        records = out["execution"]["rejected_encoders"]
        self.assertEqual(
            [r["model"] for r in records], ["e5-small", "paraphrase-minilm"]
        )
        self.assertTrue(all(r["revision"] == "fixture" for r in records))
        self.assertNotIn("raw worker text", str(out))
        self.assertFalse(any(e["capability"] == "embed" for e in out["evidence"]))

    def test_unknown_rejection_never_inferred_from_code(self):
        for marker, peak in ((False, 345), (1, 345), (True, 0), (True, True)):
            with (
                patch("model_pool_mcp.service.subprocess.Popen") as proc,
                patch(
                    "model_pool_mcp.service.supervise",
                    side_effect=[self.rejected(True, 10), self.rejected(marker, peak)],
                ),
            ):
                proc.return_value.returncode = 0
                out = execute(request())
            self.assertIsNone(out["execution"]["models_loaded"])
            known = out["execution"]["rejected_encoders"]
            self.assertEqual([r["model"] for r in known], ["e5-small"])
            self.assertEqual(known[0]["peak_tree_rss_kib"], 234)

    def test_measured_limit_on_ambiguous_context(self):
        req = request()
        req.inputs.context_size = 2
        req.inputs.passages = ["Ferry west", "Ferry east"]
        with (
            patch("model_pool_mcp.service.subprocess.Popen") as proc,
            patch("model_pool_mcp.service.supervise", return_value=self.rejected()),
        ):
            proc.return_value.returncode = 0
            out = execute(req)
        self.assertEqual(out["error"]["code"], "ambiguous_context")
        self.assertEqual(out["execution"]["models_loaded"], 2)
        self.assertEqual(len(out["execution"]["rejected_encoders"]), 2)
        self.assertEqual(out["execution"]["peak_tree_rss_kib"], 345)
        self.assertNotIn("Ferry", str(out))
        self.assertNotIn("raw worker text", str(out))
        self.assertNotIn("evidence", out)

    def test_absence_does_not_spend_model_steps(self):
        with patch("model_pool_mcp.service.installed", return_value=None):
            out = execute(request())
            self.assertEqual(out["execution"]["steps_used"], 1)
            self.assertEqual(
                set(out["result"]["skipped"].values()), {"model_unavailable"}
            )

    def test_symmetric_scores_keep_evidence_separate(self):
        req = request()
        req.inputs.retrieval_mode = "dual_cosine"
        scores = {
            "e5-small": [0.75, 0.25, -0.5],
            "paraphrase-minilm": [0.25, 0.75, -1.0],
        }

        def encode(cap, req, *, options, **kwargs):
            name = options["encoder"]
            self.assertEqual(options["candidate_role"], "query")
            return {
                "capability": cap,
                "provenance": {"model": name},
                "result": {"similarities": scores[name], "representation_id": name},
            }

        with patch("model_pool_mcp.service._run_step", side_effect=encode) as worker:
            plan = preview(req)["planning"]
            self.assertEqual(plan["retrieval_mode"], "dual_cosine")
            self.assertTrue(all(n["condition"] == "required" for n in plan["graph"]))
            self.assertEqual([x["depends_on"] for x in plan["graph"][:2]], [(), ()])
            worker.assert_not_called()
            out = execute(req)
            self.assertEqual(out["status"], "ok")
            result = out["result"]
            self.assertEqual([h["score"] for h in result["ranking"]], [0.5, 0.5, -0.75])
            self.assertEqual(result["tied_first"], [0, 1])
            self.assertTrue(result["disagreement"])
            self.assertEqual(out["execution"]["models_loaded"], 2)
            self.assertEqual(out["execution"]["steps_used"], 3)
            self.assertEqual(out["evidence"][1]["depends_on"], [])
            self.assertEqual(out["evidence"][-1]["depends_on"], ["e0", "e1"])
            self.assertEqual(worker.call_count, 2)

    def test_dual_cosine_admission_before_inference(self):
        with patch("model_pool_mcp.service._run_step") as worker:
            for policy, code in [
                ({"max_steps": 2}, "step_budget"),
                ({"max_mib": 10}, "resource_budget"),
                ({"exclude": ["embed"]}, "excluded"),
                ({"exclude": ["rerank"]}, "excluded"),
                ({"minimum_quality": "qualified"}, "quality_threshold"),
                ({"risk": "critical"}, "independent_verification_unavailable"),
            ]:
                req = request(**policy)
                req.inputs.retrieval_mode = "dual_cosine"
                self.assertEqual(execute(req)["error"]["code"], code)
            req = request()
            req.inputs.retrieval_mode = "dual_cosine"
            with patch.dict(os.environ, MODEL_POOL_MINILM_RESEARCH="0"):
                self.assertEqual(execute(req)["error"]["code"], "not_supported")
            with patch(
                "model_pool_mcp.service.installed",
                side_effect=lambda m: (
                    None if m["id"] == "paraphrase-minilm" else {"revision": "fixture"}
                ),
            ):
                self.assertEqual(execute(req)["error"]["code"], "model_unavailable")
            worker.assert_not_called()


class PassageRouting(unittest.TestCase):
    def test_explicit_relevance(self):
        from model_pool_mcp.decisions import decide

        data = request().inputs
        for prompt in (
            "Ordena as passagens por relevância",
            "Ordenar os trechos pela relevância",
            "Sort the excerpts by relevance",
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(decide(prompt, None, data).goals, ["rerank"])
                deny = decide("Não " + prompt, None, data)
                self.assertIn("rerank", deny.excluded)
                self.assertNotIn("rerank", deny.goals)
        for prompt in (
            "Ordena por preço",
            "Sort rows by relevance",
            "Ordena as passagens por data",
        ):
            self.assertEqual(decide(prompt, "csv", data).goals, ["rows"])


class ReadingContext(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                MODEL_POOL_HOME=str(self.home),
                MODEL_POOL_MINILM_RESEARCH="1",
                XDG_RUNTIME_DIR=str(self.home),
            )
        )
        self.mode = {
            "query": "ferry",
            "context_size": 3,
            "retrieval_mode": "cooperative",
        }

    def test_limit_and_scope(self):
        for extra in (
            {"context_size": True},
            {"context_size": 0},
            {"context_size": 17},
            {"context_anchors": 4},
            {"context_size": 2, "context_anchors": 3},
            {"context_anchors": 2, "context_size": None},
            {"retrieval_overflow": "pool", "retrieval_mode": "rerank"},
        ):
            with self.assertRaises(ValueError):
                Request(capabilities=["rerank"], inputs={**self.mode, **extra})
        for cap in ("classify", "verify_claim"):
            req = Request(
                capabilities=[cap],
                inputs={
                    "text": "test",
                    "claim": "test",
                    "evidence": "x",
                    "context_size": 3,
                    "labels": ["one", "two"],
                },
            )
            self.assertEqual(preview(req)["error"]["code"], "unsupported_combination")
        req = Request(
            capabilities=["rerank"],
            inputs={**self.mode, "passages": ["ferry"]},
            policy={"risk": "critical"},
        )
        self.assertEqual(
            execute(req)["error"]["code"], "independent_verification_unavailable"
        )

    def test_zero_load_context_keeps_locations(self):
        path = self.home / "corpus.txt"
        path.write_text("before\nlead\n\nferry\nafter\nfooter")
        with patch("model_pool_mcp.service._run_step") as worker:
            for prompt in (
                "Ordena as passagens por relevância",
                "Rank passages by relevance",
            ):
                out = dispatch(
                    AskRequest(
                        instruction=prompt, inputs=self.mode, presentation="diagnostic"
                    ),
                    path=path,
                )
                self.assertEqual(out["status"], "ok")
                self.assertEqual(out["execution"]["models_loaded"], 0)
                self.assertEqual(out["execution"]["steps_used"], 1)
                ctx = out["result"]["context"]
                self.assertEqual(ctx["anchors"], [2])
                self.assertEqual([p["line"] for p in ctx["passages"]], [2, 4, 5])
                self.assertIn("lead", out["answer"])
                self.assertNotIn("footer", out["answer"])
                record = out["evidence"][-1]
                self.assertEqual(record["capability"], "retrieval_context")
                self.assertIn(record["id"], out["result_evidence"]["rerank"])
                self.assertIn(out["evidence"][-2]["id"], record["depends_on"])
            worker.assert_not_called()

    def test_source_edges_and_overlap(self):
        from model_pool_mcp.retrieval import reading_context

        texts = [str(i) for i in range(7)]
        for starts, size, indices in [
            ([0], 4, [0, 1, 2, 3]),
            ([6], 3, [4, 5, 6]),
            ([3], 2, [2, 3]),
            ([4, 2], 5, [1, 2, 3, 4, 5]),
            ([4, 3, 2], 16, list(range(7))),
        ]:
            hits = [{"index": i, "score": -float(n)} for n, i in enumerate(starts)]
            out = reading_context(hits, texts, [], size, len(starts))
            self.assertEqual([r["index"] for r in out["passages"]], indices)
            self.assertEqual(out["anchors"], starts)
            for p in out["passages"]:
                self.assertIn(p["anchor"], starts)
                self.assertEqual(p["text"], texts[p["index"]])

    def test_ambiguity_and_missing_votes(self):
        data = {**self.mode, "passages": ["ferry", "not evidence", "ferry"]}
        for k in (1, 2):
            req = Request(
                capabilities=["rerank"], inputs={**data, "context_anchors": k}
            )
            out = execute(req)
            if k == 1:
                self.assertEqual(out["status"], "abstain")
                self.assertEqual(out["error"]["code"], "ambiguous_context")
                self.assertNotIn("result", out)
                self.assertNotIn("evidence", out)
            else:
                self.assertEqual(out["result"]["context"]["anchors"], [0, 2])
        data["passages"] = ["ferry", "rail", "bus"]
        req = Request(capabilities=["rerank"], inputs={**data, "context_anchors": 3})
        self.assertEqual(execute(req)["result"]["context"]["anchors"], [0])

    def test_tied_model_has_cost_no_content(self):
        op = {
            "capability": "rerank",
            "peak_tree_rss_kib": 500,
            "provenance": {"model": "mmarco-minilm"},
            "result": {"ranking": [{"index": i, "score": 1} for i in range(2)]},
        }
        with patch("model_pool_mcp.service._run_step", return_value=op):
            req = Request(
                capabilities=["rerank"],
                inputs={
                    "context_size": 2,
                    "query": "a",
                    "passages": ["private1", "private2"],
                },
                policy={"include_intermediate": True},
            )
            out = execute(req)
        self.assertEqual(out["status"], "abstain")
        self.assertNotIn("private", str(out))
        self.assertEqual(out["execution"]["models_loaded"], 1)
        self.assertEqual(out["execution"]["peak_tree_rss_kib"], 500)

    def test_reject_cross_file(self):
        from model_pool_mcp.references import grant

        files = []
        for i in range(2):
            p = self.home / f"{i}.txt"
            p.write_text("ferry")
            files.append(grant(p)["file_ref"])
        req = Request(capabilities=["rerank"], inputs=self.mode, file_refs=files)
        self.assertEqual(preview(req)["error"]["code"], "unsupported_combination")

    def test_pooling_and_rank_evidence(self):
        req = Request(
            capabilities=["rerank"],
            inputs={
                **self.mode,
                "retrieval_overflow": "pool",
                "passages": ["boat journey", "rail", "bus"],
            },
            policy={"exclude_models": ["e5-small"]},
        )
        op = {
            "capability": "embed",
            "provenance": {"model": "paraphrase-minilm", "split_passages": 1},
            "result": {
                "similarities": [0.9, 0.2, 0.3],
                "representation_id": "example",
                "fragment_counts": [3, 1, 1],
            },
        }
        with (
            patch("model_pool_mcp.service.resolve"),
            patch("model_pool_mcp.service._run_step", return_value=op) as worker,
        ):
            # Let the encoder expected by the policy run, with E5 skipped at admission.
            from model_pool_mcp import service

            service.resolve.side_effect = [
                PoolError("model_excluded", "excluded"),
                None,
            ]
            out = execute(req)
        self.assertEqual(out["status"], "ok", out.get("error"))
        self.assertTrue(worker.call_args.kwargs["options"]["pool_fragments"])
        self.assertEqual(out["evidence"][0]["location"]["fragment_counts"], [3, 1, 1])
        self.assertEqual(out["planning"]["retrieval_overflow"], "pool")
        self.assertEqual(out["result"]["context"]["anchors"], [0])
