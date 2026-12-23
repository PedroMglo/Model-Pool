"""Abstain on mismatched revisions, fields, coverage and ambiguous numeric formats."""

import unittest
from unittest.mock import patch

from pydantic import ValidationError

from model_pool_mcp.knowledge import ProviderRegistry, compose
from model_pool_mcp.knowledge_contracts import KnowledgeRequest


def evidence(key, value, source_id=None, *, start=0, quote=None, **change):
    source = {
        "modality": "image" if key == "label" else "structured",
        "source_id": source_id or key,
        "revision": "v1",
    }
    c = {
        "id": key,
        "source": source,
        "start": 5,
        "end": 5 + len(value),
        "text": value,
        "derivation": "ocr" if key == "label" else "structured_record",
        **change,
    }
    return (
        {"candidate": c},
        {
            "candidate_id": key,
            "revision": "v1",
            "start": start,
            "quote": quote if quote is not None else value,
        },
    )


def compare(*evidence, separator=".", limit=8, unit="kg"):
    items, quotes = zip(*evidence, strict=True)
    request = KnowledgeRequest(
        limit=limit,
        rankings=[{"id": "local", "channel": "provided", "hits": items}],
        quantities=[
            {
                "id": "lot",
                "unit": unit,
                "decimal_separator": separator,
                "citations": quotes,
            }
        ],
    )
    with patch("model_pool_mcp.knowledge.execute") as model:
        out = compose(request, ProviderRegistry())
        model.assert_not_called()
    return out["stages"]["quantities"]["comparisons"][0], out["abstained"]


class FieldChecks(unittest.TestCase):
    def test_numeric_fields_have_explicit_units_and_exact_source_offsets(self):
        ref = evidence("row", "-12,5 kg")
        check, abstained = compare(
            ref,
            evidence("label", "Massa: -12,50 kg\n", start=7, quote="-12,50 kg"),
            separator=",",
        )
        self.assertEqual(check["status"], "equal")
        self.assertEqual(check["citations"][1]["source_start"], 12)
        self.assertEqual(check["citations"][1]["source_end"], 21)
        self.assertFalse(abstained)
        self.assertEqual(
            compare(ref, evidence("label", "-12,50 kg"))[0]["status"], "unresolved"
        )

    def test_decimal_comparison_preserves_all_digits(self):
        a, b = "9007199254740992.000000000001 kg", "9007199254740992 kg"
        result, abstained = compare(evidence("row", a), evidence("label", b))
        self.assertEqual(result["status"], "different")
        self.assertTrue(abstained)

    def test_never_extract_a_unit_prefix_or_part_of_a_number(self):
        original = evidence("row", "12 kg")
        for text in (
            "112 kg",
            "-12 kg",
            "1 12 kg",
            "1,12 kg",
            "1.12 kg",
            "12 kg/m",
            "12 kg x",
            "12 kgf",
        ):
            with self.subTest(text=text):
                result, abstained = compare(
                    original,
                    evidence("label", text, start=text.index("12 kg"), quote="12 kg"),
                )
                self.assertEqual(result["citations"][1]["status"], "unsupported_field")
                self.assertTrue(abstained)
        for text in ("12 lb", "12 KG", "1.2e1 kg", "1,200.0 kg", "12", "NaN kg"):
            self.assertTrue(compare(original, evidence("label", text))[1])

    def test_missing_filtered_or_unverified_data_takes_precedence(self):
        a = evidence("row", "12 kg")
        b = evidence("label", "12 kg")
        self.assertTrue(compare(a)[1])
        self.assertTrue(compare(a, b, limit=1)[1])
        self.assertTrue(compare(a, evidence("label", "12 kg", source_id="row"))[1])
        for item, why in (
            (
                evidence("label", "12 kg", derivation="detection"),
                "ineligible_derivation",
            ),
            (
                evidence("label", "12 kg", quality={"truncated": "true"}),
                "ineligible_derivation",
            ),
            (evidence("label", "12 kg", quote="13 kg"), "quote_mismatch"),
            ((b[0], {**b[1], "revision": "stale"}), "revision_mismatch"),
        ):
            result, abstained = compare(a, evidence("third", "13 kg"), item)
            self.assertTrue(abstained)
            self.assertEqual(result["status"], "unresolved")
            self.assertEqual(result["citations"][2]["status"], why)

    def test_strict_ids_and_version_contract(self):
        a = evidence("row", "1 kg")
        for kwargs in ({"separator": "auto"}, {"unit": ""}, {"unit": "(kg)?"}):
            with self.assertRaises(ValidationError):
                compare(a, **kwargs)
        with self.assertRaises(ValidationError):
            compare(a, a)
        with self.assertRaises(ValidationError):
            compare((a[0], {**a[1], "revision": None}))
