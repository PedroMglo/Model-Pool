"""An unresolved part must remain visible even if other parts succeeded."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, Request
from model_pool_mcp.daily import dispatch
from model_pool_mcp.decisions import decide
from model_pool_mcp.native import Table

TEXT = "red blue red"


class Compound(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        env = patch.dict(os.environ, MODEL_POOL_HOME=home.name)
        env.start()
        self.addCleanup(env.stop)

    def ask(self, prompt, **args):
        return dispatch(
            AskRequest(
                instruction=prompt,
                inputs={"text": TEXT},
                presentation="diagnostic",
                **args,
            )
        )

    def test_statistical_events_are_not_separate_searches(self):
        for prompt, language in (
            ("Análise bayesiana destas ocorrências", "pt"),
            ("Estima a taxa posterior de excessos", "pt"),
            ("Bayesian analysis of these occurrences", "en"),
        ):
            decision = decide(prompt, "", Inputs(values=[1, 0]))
            self.assertEqual(decision.goals, ["posterior"])
            self.assertEqual(decision.pending, {})
            self.assertEqual(decision.language, language)

    def test_occurrence_search_survives_statistical_clause(self):
        for prompt in (
            "Estima a taxa posterior e procura ocorrências",
            "Bayesian estimate, occurrences",
            "Find occurrences in the posterior",
            "Literal occurrences in the Bayesian analysis",
        ):
            decision = decide(prompt, "", Inputs(values=[1, 0]))
            self.assertEqual(decision.goals, ["posterior"])
            self.assertEqual(decision.pending, {"literal": "query"})
        for query in ("occurrences", "anomalias"):
            decision = decide(
                f'Bayesian analysis of occurrences of "{query}"',
                "",
                Inputs(values=[1, 0]),
            )
            self.assertIn("literal", decision.goals)
            self.assertEqual(decision.query, query)
            self.assertEqual(decision.language, "en")

    def test_unqualified_occurrences_still_need_a_target(self):
        self.assertEqual(
            decide("Bayesian analysis of occurrences", "", Inputs()).pending,
            {"literal": "query"},
        )

    def test_short_anomaly_questions(self):
        for prompt, language in (
            ("Há anomalias nos dados?", "pt"),
            ("Valores atípicos?", "pt"),
            ("Any anomalies?", "en"),
        ):
            decision = decide(prompt, "", Inputs(values=[1, 2, 3, 4, 5]))
            self.assertEqual(decision.language, language)
            self.assertEqual(decision.goals, ["anomalies"])

    def test_unbound_search(self):
        for prompt in (
            "Count words and find the literal expression.",
            "Procura a expressão literal e conta as palavras.",
        ):
            out = self.ask(prompt)
            self.assertEqual(out["status"], "partial")
            self.assertEqual(out["issues"], [{"component": "literal", "code": "query"}])
            self.assertEqual(out["plan"]["pending"], {"literal": "query"})
            self.assertEqual(out["result"]["words"], 3)
            self.assertEqual(set(out["result_evidence"]), {"count"})
            self.assertEqual(out["execution"]["models_loaded"], 0)

    def test_do_not_guess_target(self):
        for prompt in ("Search for 'blue' and 'red'", "Procura “blue” e «red»"):
            out = self.ask(prompt)
            self.assertEqual(out["status"], "clarify")
            self.assertEqual(
                out["issues"], [{"component": "literal", "code": "one_query"}]
            )
            self.assertEqual(out["execution"]["steps_used"], 0)
            self.assertNotIn("blue", json.dumps(out))
            self.assertNotIn("red", out["answer"])
        self.assertEqual(
            self.ask("Find 'red' and search for 'red'")["result"]["count"], 2
        )

    def test_negated_operands(self):
        for prompt in (
            "Without classifying 'green', count words and search for 'red'.",
            "Sem classificar 'green', conta as palavras e procura 'red'.",
            "Do not extract entities from 'green'. Find 'red' and count words.",
        ):
            out = self.ask(prompt)
            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["result"]["literal"]["count"], 2)
            self.assertEqual(out["result"]["count"]["words"], 3)
            self.assertNotIn("green", json.dumps(out))
            self.assertEqual(out["execution"]["models_loaded"], 0)
        self.assertEqual(
            self.ask("Do not classify 'blue'. Find the literal value.")["status"],
            "clarify",
        )

    def test_search_after_introductory_exclusion(self):
        for prompt in (
            "Sem classificar 'green', procura 'red'.",
            "Sem classificar ‘green’, pesquisa ‘red’.",
            "Without classifying 'green', search for 'red'.",
            "Without classifying ‘green’, look for ‘red’.",
        ):
            out = self.ask(prompt)
            self.assertEqual(out["status"], "ok", prompt)
            self.assertEqual(out["result"]["count"], 2)
            self.assertEqual(out["execution"]["steps"], ["literal"])
            self.assertEqual(out["execution"]["models_loaded"], 0)
            self.assertNotIn("green", json.dumps(out))

    def test_search_first_or_count_first(self):
        for prompt in (
            "Sem classificar 'green', procura 'red' e conta as palavras.",
            "Without classifying 'green', search for 'red' and show the word count.",
        ):
            out = self.ask(prompt)
            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["result"]["count"]["words"], 3)
            self.assertEqual(out["result"]["literal"]["count"], 2)
            self.assertEqual(out["execution"]["models_loaded"], 0)

    def test_exclusion_lists_are_not_instructions(self):
        for prompt in (
            "Without OCR, search, or classification, count words.",
            "Without OCR, search for 'red' or classification, count words.",
            "Sem OCR, pesquisa ou classificação, conta as palavras.",
            "Count words without OCR, search for 'red' or classification.",
            "Do not classify, search for 'red' or transcribe. Count words.",
            "Sem classificar nem procurar 'red', conta as palavras.",
        ):
            out = self.ask(prompt)
            self.assertEqual(out["status"], "ok", prompt)
            self.assertEqual(out["execution"]["steps"], ["count"])
            self.assertEqual(out["execution"]["models_loaded"], 0)

    def test_typographic_quotes_keep_actions_inert(self):
        for prompt in (
            "Find ‘do not classify’.",
            "Find ‘don’t classify’.",
            "Procura ‘não classifiques’.",
        ):
            out = self.ask(prompt)
            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["execution"]["steps"], ["literal"])
            self.assertEqual(out["result"]["count"], 0)
        self.assertEqual(self.ask("Find ‘red’ and ‘blue’.")["status"], "clarify")

    def test_marker_identity(self):
        d = decide(
            "Do not classify 'blue'. Filter rows where name = 'red'", "csv", Inputs()
        )
        self.assertEqual(d.arguments, ["red"])
        t = Table("name,n\nblue,1\nred,2", d.positive, "csv", d.arguments)
        self.assertEqual([r["name"] for _, r in t.rows], ["red"])
        d = decide(
            "Do not classify 'blue'. Verify the claim 'a' against 'b'.", None, Inputs()
        )
        self.assertEqual(d.arguments, ["a", "b"])
        self.assertEqual(d.goals, ["verify"])
        d = decide("Do not classify 'red'. Find literal __arg0__.", None, Inputs())
        self.assertIsNone(d.query)
        self.assertEqual(d.pending, {"literal": "query"})

    def test_two_search_modes(self):
        for q in (
            "Find the literal 'red' and do a semantic search for 'red'.",
            "Pesquisa literal e pesquisa semântica por 'red'.",
            "Literal search for 'red'. Semantic search for 'red'.",
        ):
            out = self.ask(q, preview=True)
            self.assertEqual(out["plan"]["steps"], ["literal", "semantic"])
            self.assertEqual(out["execution"]["steps_used"], 0)
        for q in (
            "Find anomalies and count words",
            "Conta as palavras e procura anomalias",
        ):
            self.assertEqual(
                self.ask(q, preview=True)["plan"]["steps"], ["count", "anomalies"]
            )
        self.assertEqual(
            self.ask("Search for semantic passages about 'red'", preview=True)["plan"][
                "steps"
            ],
            ["semantic"],
        )

    def test_strict_request(self):
        req = Request(
            prompt="Count words, classify and extract entities", inputs={"text": TEXT}
        )
        out = dispatch(req)
        self.assertEqual(out["status"], "error")
        self.assertEqual(out["execution"]["steps_used"], 0)
        self.assertEqual(
            out["planning"]["pending"], {"classify": "labels", "entities": "labels"}
        )
        self.assertEqual(
            out["errors"][-1],
            {"component": "count", "code": "not_run", "reason": "labels"},
        )
        partial = dispatch(req.model_copy(update={"allow_partial": True}))
        self.assertEqual(partial["status"], "partial")
        self.assertEqual(partial["result"]["words"], 3)
        self.assertEqual(len(partial["errors"]), 2)
        explicit = dispatch(req.model_copy(update={"capabilities": ["count"]}))
        self.assertEqual(explicit["status"], "ok")
        self.assertNotIn("pending", explicit["planning"])

    def test_budget_accounts_for_tail(self):
        req = Request(
            capabilities=["count", "literal", "fields"],
            inputs={"text": TEXT, "query": "red"},
            allow_partial=True,
            policy={"max_steps": 1},
        )
        r = dispatch(req)
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["execution"]["steps_used"], 1)
        self.assertEqual(set(r["result_evidence"]), {"count"})
        self.assertEqual(
            r["errors"],
            [
                {"component": "literal", "code": "step_budget"},
                {"component": "fields", "code": "not_run", "reason": "step_budget"},
            ],
        )
        self.assertEqual(r["failure_trace"]["charged_steps"], ["count"])

    def responses(self, prompt, **data):
        from model_pool_mcp.service import execute

        yield dispatch(
            AskRequest(instruction=prompt, inputs=data, presentation="diagnostic")
        )
        yield execute(
            Request(prompt=prompt, inputs=data, capabilities=["verify_claim"])
        )

    def test_role_order_and_partial_fields(self):
        def fake(cap, req, **kwargs):
            self.assertEqual(cap, "verify_claim")
            self.assertEqual((req.inputs.claim, req.inputs.evidence), ("C", "E"))
            return {
                "capability": cap,
                "provenance": {},
                "result": {
                    "relation": "neutral",
                    "scores": {"entailment": 0.1, "contradiction": 0.1, "neutral": 0.8},
                },
            }

        with patch("model_pool_mcp.service._run_step", side_effect=fake) as step:
            for prompt, data in (
                ('Given the evidence "E", verify the claim "C"', {}),
                ("Com base em «E», verifica a afirmação «C»", {"claim": "C"}),
                ('Verify the claim: "C" against "E"', {"evidence": "E"}),
                ("Verifica a afirmação «C»", {"evidence": "E"}),
                ('Verify the claim using "E"', {"claim": "C"}),
                (
                    'Do not classify "X". Verify the claim "C" using "E"',
                    {"claim": "C", "evidence": "E"},
                ),
            ):
                for out in self.responses(prompt, **data):
                    self.assertEqual(out["status"], "ok")
                    self.assertEqual(out["result"]["evidence"], "E")
            self.assertEqual(step.call_count, 12)

    def test_contradictory_operands_do_not_invoke_provider(self):
        with patch("model_pool_mcp.service._run_step") as step:
            for data in (
                {"claim": "X"},
                {"claim": "C", "evidence": "Z"},
                {"passages": ["x", "y"], "query": "Q"},
            ):
                for out in self.responses('Verify the claim "C" using "E"', **data):
                    self.assertEqual(out["error"]["code"], "conflict")
                    self.assertFalse(out.get("result"))
            for prompt in (
                'Entailment "C" "E"',
                'Verify the claim "C" against "E" using "F"',
                'Verify the claim __arg0__ against "E"',
                'Verify the claim " " using "E"',
            ):
                for out in self.responses(prompt):
                    self.assertIn(out["status"], ("clarify", "error", "abstain"))
                    self.assertFalse(out.get("result"))
            step.assert_not_called()

    def test_claim_never_becomes_a_search_term(self):
        d = decide(
            'Verify the claim "C" using "E". Find "red".', None, Inputs(text=TEXT)
        )
        self.assertEqual(d.goals, ["literal", "verify"])
        self.assertEqual(d.query, "red")
        self.assertNotIn("red", json.dumps(d.describe(None)))
        q = 'Verify the claim "C"'
        d = decide(q, None, Inputs(claim="C", passages=["A", "B"]))
        self.assertIsNone(d.query)
        self.assertEqual(d.pending, {"verify": "evidence"})
        out = dispatch(
            AskRequest(
                instruction=q,
                inputs={"query": "Q", "passages": ["A", "B"]},
                preview=True,
            )
        )
        self.assertEqual(
            [x["capability"] for x in out["plan"]["graph"]][:2],
            ["rerank", "verify_claim"],
        )

    def test_validate_all_relation_scores(self):
        from model_pool_mcp.contracts import PoolError
        from model_pool_mcp.graph import validate

        scores = {"entailment": 0.2, "contradiction": 0.1, "neutral": 0.7}
        validate("verify_claim", {"relation": "neutral", "scores": scores})
        for bad in (
            None,
            {},
            {"neutral": 1},
            dict(scores, neutral=float("nan")),
            dict(scores, neutral=True),
            dict(scores, neutral=0.1),
            dict(scores, neutral=0.2, contradiction=0.6),
        ):
            with self.assertRaises(PoolError):
                validate("verify_claim", {"relation": "neutral", "scores": bad})
