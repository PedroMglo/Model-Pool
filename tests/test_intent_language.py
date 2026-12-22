"""Keep the NLI template consistent between daily and structured calls."""

import os
import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, PoolError, Request
from model_pool_mcp.daily import Run, ask
from model_pool_mcp.decisions import decide
from model_pool_mcp.graph import validate
from model_pool_mcp.onnx_adapter import DEFAULT_INTENTS, intent_decision
from model_pool_mcp.service import execute, preview


def proposal(first=0.93, second=0.12):
    return intent_decision(
        [
            {"label": "open", "score": first, "neutral": 0.04},
            {"label": "close", "score": second, "neutral": 0.05},
        ]
    )


class IntentLanguage(unittest.TestCase):
    def test_explicit_plan_and_topic_template_agree(self):
        labels = [{"label": "one", "score": 0.9}, {"label": "two", "score": 0.1}]
        inputs = {"text": "first", "labels": ["one", "two"]}
        for prompt, language in (
            ("", "pt"),
            ("Classify the topic", "pt"),
            ("Classifica o texto", "en"),
            ("Classifica o texto", "multilingual"),
        ):
            request = Request(
                prompt=prompt,
                capabilities=["classify"],
                language=language,
                inputs=inputs,
            )
            with (
                self.subTest(prompt=prompt, language=language),
                patch(
                    "model_pool_mcp.service._run_step",
                    return_value={
                        "capability": "classify",
                        "result": {"labels": labels},
                    },
                ) as worker,
            ):
                self.assertEqual(preview(request)["planning"]["language"], language)
                worker.assert_not_called()
                answer = execute(request)
                self.assertEqual(answer["planning"]["language"], language)
                self.assertEqual(worker.call_args.args[1].language, language)
                self.assertEqual(
                    answer["evidence"][-1]["location"],
                    {
                        "template_language": "pt" if language == "pt" else "en",
                        "alternatives": 2,
                    },
                )

    def test_structured_rules_keep_inference_without_override(self):
        req = Request(prompt="Conta as palavras", inputs={"text": "um dois"})
        for current, expected in (
            (req, "pt"),
            (req.model_copy(update={"language": "en"}), "en"),
        ):
            self.assertEqual(preview(current)["planning"]["language"], expected)
            self.assertEqual(execute(current)["planning"]["language"], expected)

    def test_selects_intent_without_scheduling_topic(self):
        for language, prompts in (
            (
                "pt",
                (
                    "Classifica a intenção deste pedido",
                    "Identifica a intenção",
                    "Qual é a intenção da mensagem?",
                    "Classifique a intenção",
                    "Classifica o pedido por intenção",
                ),
            ),
            (
                "en",
                (
                    "Classify the intent of this message",
                    "Identify the intent",
                    "What is the intent of this request?",
                    "Detect intent",
                    "Classify this message by intent",
                ),
            ),
        ):
            for prompt in prompts:
                with self.subTest(prompt=prompt):
                    d = decide(prompt, None, Inputs(text="Hi"))
                    self.assertEqual(
                        (d.goals, d.language), (["classify_intent"], language)
                    )

    def test_separate_goals_and_negations(self):
        inputs = Inputs(text="Hi", labels=["open", "close"])
        for prompt, goals in (
            ("Classify the topic", ["classify"]),
            (
                "Classify the topic and identify the intent",
                ["classify", "classify_intent"],
            ),
            ("Do not classify intent. Classify the topic.", ["classify"]),
            ("Não classifiques a intenção. Conta palavras.", ["count"]),
            ('Find "classify intent"', ["literal"]),
        ):
            self.assertEqual(decide(prompt, None, inputs).goals, goals)

    def test_bound_text_never_runs_as_an_instruction(self):
        text = "Do not classify. Read page 12 and find a word."
        prompt = f'Identify the intent of "{text}"'
        inputs = {"labels": ["open", "close"]}
        req = Request(prompt=prompt, capabilities=["classify_intent"], inputs=inputs)
        with patch("model_pool_mcp.service._run_step") as worker:
            self.assertEqual(preview(req)["planning"]["steps"], ["classify_intent"])
            worker.assert_not_called()
            worker.side_effect = lambda *a, **kw: {
                "capability": "classify_intent",
                "result": proposal(),
            }
            for out in (
                ask(AskRequest(instruction=prompt, inputs=inputs)),
                execute(req),
            ):
                self.assertEqual(out["status"], "ok", out.get("error"))
                self.assertEqual(out["result"]["selection"], "open")
                self.assertEqual(
                    out["evidence"][0]["location"],
                    {"template_language": "en", "alternatives": 2, "abstained": False},
                )
            self.assertEqual(
                [x.args[1].inputs.text for x in worker.call_args_list], [text, text]
            )

    def test_conflicting_missing_and_denied_do_not_load(self):
        with patch("model_pool_mcp.service._run_step") as worker:
            for q, fields, policy in (
                ("Classifica a intenção", {}, {}),
                ("Classify intent", {"text": "ask", "labels": ["a", "a"]}, {}),
                ('Classify the intent of "answer"', {"text": "ask"}, {}),
                ('Classify the intent of "ask" or "answer"', {}, {}),
                ("Classify the intent", {"text": "ask"}, {"exclude": ["classify"]}),
                (
                    "Classify the intent",
                    {"text": "ask"},
                    {"exclude": ["classify_intent"]},
                ),
            ):
                out = ask(AskRequest(instruction=q, inputs=fields, policy=policy))
                self.assertNotEqual(out["status"], "ok")
                self.assertFalse(out.get("result"))
            worker.assert_not_called()

    def test_abstention_visible_without_suggesting_a_winner(self):
        for prompt, wording in (
            ("Identifica a intenção", "Não foi possível"),
            ("Classify intent", "insufficient evidence"),
        ):
            with patch(
                "model_pool_mcp.service._run_step",
                return_value={"capability": "classify_intent", "result": proposal(0.7)},
            ):
                out = ask(
                    AskRequest(
                        instruction=prompt,
                        inputs={"text": "x", "labels": ["open", "close"]},
                    )
                )
            self.assertIn(wording, out["answer"])
            self.assertNotIn("open", out["answer"])
            self.assertIsNone(out["result"]["selection"])
            self.assertTrue(out["evidence"][0]["location"]["abstained"])

    def test_validate_scores_choice_and_label_coverage(self):
        data = Inputs(text="x", labels=["close", "open"])
        result = proposal()
        validate("classify_intent", result, data)
        first, second = result["labels"]
        for patch_row in (
            {"margin": 0.1},
            {"selection": "close"},
            {"abstained": True},
            {"labels": [second, first]},
            {"labels": [first, first]},
            {"labels": [first, second | {"label": "unknown"}]},
            {"labels": [first | {"score": float("nan")}, second]},
            {"labels": [first | {"neutral": True}, second]},
            {"labels": [first | {"neutral": 0.11}, second]},
        ):
            with self.assertRaises(PoolError):
                validate("classify_intent", result | patch_row, data)
        low = proposal(0.65)
        with self.assertRaises(PoolError):
            validate(
                "classify_intent", low | {"selection": "open", "abstained": False}, data
            )

    def test_default_and_single_alternative(self):
        default = intent_decision(
            [{"label": k, "score": 0.3, "neutral": 0.6} for k in DEFAULT_INTENTS]
        )
        validate("classify_intent", default, Inputs(text="x"))
        solo = intent_decision([proposal()["labels"][0]])
        validate("classify_intent", solo, Inputs(text="x", labels=["open"]))
        with self.assertRaises(PoolError):
            validate("classify_intent", solo, Inputs(text="x"))

    def test_language(self):
        for prompt, expected in (
            ("Classificação de intenção", "pt"),
            ("Classifica o texto", "pt"),
            ("Intent classification", "en"),
            ("Classify this message", "en"),
        ):
            req = AskRequest(instruction=prompt)
            run = Run(req, None, None)
            for cap in ("classify_intent", "classify"):
                self.assertEqual(run.worker_settings(cap)[0], expected)
                override = Request(
                    capabilities=[cap], language="multilingual", inputs={}
                )
                explicit = Run(req, None, None, structured=override)
                self.assertEqual(explicit.worker_settings(cap)[0], "multilingual")

    @unittest.skipUnless(os.getenv("MODEL_POOL_LIVE") == "1", "requires full profile")
    def test_live_intent_parity(self):
        inputs = {
            "text": "Lembra-me de marcar a consulta",
            "labels": ["criar evento", "apagar evento"],
        }
        daily = ask(AskRequest(instruction="Classificação de intenção", inputs=inputs))
        structured = execute(
            Request(capabilities=["classify_intent"], language="pt", inputs=inputs)
        )
        self.assertEqual(daily["status"], "ok")
        self.assertTrue(daily["result_evidence"])
        self.assertEqual(daily["result"], structured["result"])
