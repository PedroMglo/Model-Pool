"""Cross-unit comparison can remove matches. It cannot certify them."""

import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import Inputs
from model_pool_mcp.quantities import screen
from model_pool_mcp.service import execute, preview

if __package__:
    from . import test_record_review as fixture
else:
    import test_record_review as fixture


def audit(left, right):
    hit = {"source": {"line": 3, "text": left}, "target": {"line": 8, "text": right}}
    matches, report = screen([hit], lambda: None)
    return report["compared"], bool(matches)


class Quantities(unittest.TestCase):
    def test_column_measures_keep_their_own_scales(self):
        self.assertEqual(audit("15 cm H2O", "15 m H₂O"), (1, False))
        self.assertEqual(audit("15 cm H2O", "150 mmH₂O"), (1, True))
        self.assertEqual(audit("12 mm Hg", "12 cmHg"), (1, False))
        self.assertEqual(audit("12 mm Hg", "15 cm H₂O"), (0, True))
        self.assertEqual(audit("12 cm", "12 cm H₂O"), (0, True))

    def test_hyphenated_measurement_keeps_range_ambiguous(self):
        self.assertEqual(audit("12-cm tube", "tubo de 120 mm"), (1, True))
        self.assertEqual(audit("12-cm tube", "tubo de 12 mm"), (1, False))
        self.assertEqual(audit("5-12-cm tubes", "tubos de 15 mm"), (0, True))

    def test_pressure_does_not_mask_lengths(self):
        for suffix in ("mm Hg", "mmHg", "mm\u00a0Hg", "cm H2O", "cm de H₂O"):
            pressure = "110/70 " + suffix
            with self.subTest(suffix=suffix):
                self.assertEqual(audit(pressure + " and 20 cm", "20 m"), (1, False))
                self.assertEqual(audit("0.2 m", pressure + " e 20 cm"), (1, True))
                self.assertEqual(audit("12 " + suffix, "15 mm"), (0, True))

    def test_ambiguous_length_still_disables_comparison(self):
        for text in ("1/2 mm", "1/2 mm HgX", "5,000 mm"):
            self.assertEqual(audit(text + " and 5 m", "6 m"), (0, True))

    def test_scale_and_order(self):
        for a, b in (
            ("15 percent and 5 per cent", "5 por cento e 15%"),
            ("Run 1.5 km in 20 s", "20000 ms para 1500 m"),
            ("1,25 kg, 15 g", "15000 mg e 1250 g"),
            ("2000 mL at 0.05%", "0,05 % e 2 L"),
            ("-2.00% then +5%", "5 % e −2 %"),
            ("1 mm", "0,001 m"),
            ("0.000000001 ms", "0,000000001 ms"),
        ):
            self.assertEqual(audit(a, b), (1, True), a)

    def test_conflicts_and_multiplicity(self):
        for a, b in (
            ("15% and 5%", "5%"),
            ("2% then 2%", "2%"),
            ("-1%", "1%"),
            ("2 kg", "2 g"),
            ("1 cm", "1 mm"),
            ("1.5 L", "150 mL"),
            ("0.000000001 ms", "0 ms"),
        ):
            self.assertEqual(audit(a, b), (1, False), a)

    def test_insufficient_evidence(self):
        for a in (
            "1.000 m",
            "1,500 m",
            "1 000 m",
            "4e-3 m",
            "1/2 m",
            "1–2 m",
            "1 m/s",
            "1 m²",
            "7-8 m",
            "A1 m",
            "1 m 2,000 m",
            "1 M",
            "1 metre",
            "3 s",
            "none",
        ):
            self.assertEqual(audit(a, "20 m"), (0, True), a)

    def test_scope(self):
        for cfg in (
            {},
            {"alignment_mode": "adaptive", "alignment_error_cost": 1},
            {"alignment_unit": "line", "alignment_records": {"size": 2, "minimum": 2}},
        ):
            with self.assertRaises(ValueError):
                Inputs(**cfg, alignment_guard="quantities")
        with self.assertRaises(ValueError):
            Inputs(**fixture.MODE, alignment_guard="margin")


class Execution(unittest.TestCase):
    def setUp(self):
        fixture.ReviewTests.setUp(self)

    @staticmethod
    def encode(cap, req, options, **kwargs):
        texts = [*req.inputs.texts, *options["additional_passages"]]
        vectors = [[int(text[0] == k) for k in "XYabcd"] for text in texts]
        return {
            "capability": cap,
            "result": {
                "representation_id": options["encoder"] or fixture.PRIMARY,
                "vectors": vectors,
            },
        }

    def request(self, left, right, mode):
        req = fixture.ReviewTests.request(self, left, right)
        cfg = (
            fixture.MODE
            if mode == "record_review"
            else {"alignment_unit": "line", "alignment_mode": mode}
        )
        req.inputs = Inputs(**cfg, alignment_guard="quantities")
        return req

    def test_no_reassignment(self):
        for mode in ("reciprocal", "consensus", "record_review"):
            left, right = ["X 1.5 km", "Y 5% and 15%"], ["Y 5%", "X 1500 m"]
            if mode == "record_review":
                left = [left[0], "a", "b", left[1], "c", "d"]
                right = [right[0], "d", "c", right[1], "b", "a"]
            req = self.request(left, right, mode)
            self.assertEqual(preview(req)["planning"]["alignment_guard"], "quantities")
            self.worker.assert_not_called()
            result = execute(req)["result"]
            end = 4 if mode == "record_review" else 2
            self.assertEqual(
                result["quantity_check"],
                {
                    "proposals": 2,
                    "compared": 2,
                    "uncompared": 0,
                    "conflicts": [
                        {
                            "source_line": end,
                            "target_line": 1,
                            "dimensions": ["percent"],
                        }
                    ],
                },
            )
            self.assertEqual(result["unmatched"], [1, 1])
            self.assertEqual(result["alignments"][0]["target"]["line"], end)
            if mode == "record_review":
                self.assertEqual(result["review"]["suggestions"], [])
                self.assertEqual(self.worker.call_count, 4)
            self.worker.reset_mock()

    def test_no_empty_success(self):
        req = self.request(["X 1 s", "a", "b"], ["X 10 s", "b", "a"], "record_review")
        out = execute(req)
        self.assertEqual(out["status"], "abstain")
        self.assertEqual(out["error"]["code"], "insufficient_alignment_support")
        self.assertFalse(out.get("result"))
        self.assertFalse(out.get("evidence"))
        self.assertEqual(out["execution"]["steps_used"], 3)
        self.assertEqual(self.worker.call_count, 2)

    def test_default_unchanged(self):
        req = self.request(["X 1 s"], ["X 10 s"], "reciprocal")
        req.inputs = Inputs(alignment_unit="line")
        with patch("model_pool_mcp.quantities.screen") as check:
            out = execute(req)
            self.assertEqual(out["status"], "ok")
            self.assertNotIn("quantity_check", out["result"])
            check.assert_not_called()
