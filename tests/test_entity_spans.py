"""One load per request with bounded independent segments and checked provenance."""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from model_pool_mcp.contracts import Inputs, PoolError, Request
from model_pool_mcp.decisions import decide
from model_pool_mcp.entity_spans import extract
from model_pool_mcp.graph import validate
from model_pool_mcp.planner import eligible_intents
from model_pool_mcp.presentation import render
from model_pool_mcp.service import execute, preview


def fake_model():
    model = Mock()
    model.data_processor.words_splitter.side_effect = str.split

    def predict(text, labels, threshold):
        if "Ana" not in text:
            return []
        at = text.index("Ana")
        return [
            {
                "text": "Ana",
                "start": at,
                "end": at + 3,
                "label": "person",
                "score": 0.93,
            }
        ]

    model.predict_entities.side_effect = predict
    return model


class Entities(unittest.TestCase):
    def test_instruction_language_independent_of_labels(self):
        for prompt, lang in (
            ("Entidades no texto.", "pt"),
            ("Identificar entidades.", "pt"),
            ("Extração de entidades.", "pt"),
            ("List the entities.", "en"),
            ("Extract entities.", "en"),
        ):
            decision = decide(prompt, "", Inputs(text="Ana", labels=["pessoa"]))
            self.assertEqual((decision.language, decision.goals), (lang, ["entities"]))

    def test_offsets_in_text_with_empty_rows(self):
        data = Inputs(entity_batches=[["é Ana", "nobody"], ["Ana"]], labels=["person"])
        result = extract(fake_model(), data.model_dump(), 384)
        answer = render("entities", result, lambda pt, en: pt, None, rank_fusion=False)
        self.assertIn("2 de 3 textos", answer)
        self.assertIn("Textos sem deteções — 2", answer)
        self.assertIn('Texto 1 [2, 5) · "person" — "Ana"', answer)
        self.assertIn("Texto 3 [0, 3)", answer)
        self.assertNotIn("nobody", answer)

    def test_single_text_quotes_control_characters(self):
        item = {"start": 0, "end": 3, "label": "a\tb", "text": "a\nb"}
        answer = render(
            "entities", {"entities": [item]}, lambda pt, en: en, None, rank_fusion=False
        )
        self.assertEqual(len(answer.splitlines()), 2)
        self.assertIn(r'[0, 3) · "a\tb" — "a\nb"', answer)
        self.assertNotIn("Text 1", answer)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, MODEL_POOL_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.req = Request(
            capabilities=["extract_entities"],
            inputs={
                "entity_batches": [["A Ana", "nobody"], ["é Ana"]],
                "labels": ["person"],
            },
        )

    def test_exact_offsets_and_shared_load(self):
        model = fake_model()

        def step(cap, req, **kwargs):
            result = extract(model, req.inputs.model_dump(), 384)
            validate(cap, result, req.inputs)
            return {
                "capability": cap,
                "result": result,
                "provenance": {"model": "fixture"},
            }

        self.assertIn("extract_entities", eligible_intents(self.req).values())
        self.assertEqual(preview(self.req)["planning"]["entity_batch_sizes"], [2, 1])
        with patch("model_pool_mcp.service._run_step", side_effect=step) as worker:
            out = execute(self.req)
            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["result"]["without_hits"], [1])
            self.assertEqual(out["execution"]["steps_used"], 2)
            self.assertEqual(out["execution"]["models_loaded"], 1)
            self.assertEqual(
                out["evidence"][0]["location"]["spans"], [[0, 2, 5], [2, 2, 5]]
            )
            self.assertEqual(model.predict_entities.call_count, 3)
            worker.assert_called_once()

    def test_invalid_span_or_missing_output(self):
        data = self.req.inputs
        good = extract(fake_model(), data.model_dump(), 384)
        for change in (
            {"text_index": 1},
            {"text_index": -1},
            {"end": 9},
            {"start": True},
            {"label": "location"},
            {"score": float("nan")},
            {"text": "ana"},
        ):
            result = {
                **good,
                "entities": [{**good["entities"][0], **change}, good["entities"][1]],
            }
            with self.assertRaises(PoolError):
                validate("extract_entities", result, data)
        for change in ({"without_hits": []}, {"batch_sizes": [1, 2]}, {"entities": []}):
            with self.assertRaises(PoolError):
                validate("extract_entities", {**good, **change}, data)

    def test_limits_before_inference(self):
        with patch("model_pool_mcp.service._run_step") as worker:
            self.req.policy.max_steps = 1
            self.assertEqual(execute(self.req)["error"]["code"], "step_budget")
            self.req.policy.max_steps = 2
            self.req.policy.exclude = ["extract_entities"]
            self.assertEqual(execute(self.req)["error"]["code"], "excluded")
            worker.assert_not_called()
        for groups in (
            [[]],
            [[" "]],
            [["x"] * 17],
            [["x"]] * 9,
            [["a" * 12000] * 16, ["z"]],
        ):
            with self.assertRaises(ValueError):
                Inputs(entity_batches=groups)
        with self.assertRaises(ValueError):
            Inputs(entity_batches=[["a"]], texts=["b"])
        model = fake_model()
        with self.assertRaises(PoolError):
            extract(model, {"text": None, "entity_batches": [["Ana"], ["too big"]]}, 1)
        model.predict_entities.assert_not_called()

    def test_coverage_requires_integer_counts_and_indices(self):
        data = self.req.inputs
        good = extract(fake_model(), data.model_dump(), 384)
        for changed in (
            {"text_count": 3.0},
            {"without_hits": [True]},
            {"batch_sizes": [2, True]},
            {"batch_sizes": [2.0, 1]},
        ):
            with self.subTest(changed=changed), self.assertRaises(PoolError):
                validate("extract_entities", {**good, **changed}, data)

    def test_single_text_cannot_claim_batch_provenance(self):
        data = Inputs(text="Ana", labels=["person"])
        good = extract(fake_model(), data.model_dump(), 384)
        for changed in (
            {"text_count": 1, "batch_sizes": [1], "without_hits": []},
            {"entities": [{**good["entities"][0], "text_index": 1}]},
        ):
            with self.subTest(changed=changed), self.assertRaises(PoolError):
                validate("extract_entities", {**good, **changed}, data)

    def test_single_text_compatible(self):
        for inputs in ({"text": "Ana"}, {"texts": ["Ana"]}):
            data = Inputs(**inputs, labels=["person"])
            out = extract(fake_model(), data.model_dump(), 384)
            validate("extract_entities", out, data)
            self.assertEqual("text_index" in out["entities"][0], "texts" in inputs)
