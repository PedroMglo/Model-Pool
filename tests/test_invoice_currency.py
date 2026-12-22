"""An external consumer may pin an exact monetary code without any conversion."""

import os
import tempfile
import unittest
from unittest.mock import patch

from model_pool_mcp.billing import invoice
from model_pool_mcp.contracts import AskRequest, Inputs, PoolError, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.graph import contracts
from model_pool_mcp.service import execute, preview


def sample(code):
    return f"Subtotal: {code} 140,00\nIVA: 7,00 {code}\nTotal: {code} 147,00\nValor pago: 2,35 {code}\nTotal a pagar: 144,65 {code}"


class Currency(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(
            os.environ, MODEL_POOL_HOME=folder.name, XDG_RUNTIME_DIR=folder.name
        )
        env.start()
        self.addCleanup(env.stop)

    def test_strict_code(self):
        for bad in ("US", "USD ", "usd", "XYΣ", "K1A", "A|B", "EUR\n", 123, b"CHF"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Inputs(invoice_currency=bad)

    def test_matching_labels(self):
        self.assertIn("invoice_currency", contracts()["invoice"])
        for code in ("CHF", "CAD", "BRL", "EUR"):
            args = {"text": sample(code), "invoice_currency": code}
            req = Request(inputs=args, capabilities=["invoice"])
            plan = preview(req)
            self.assertEqual(plan["planning"]["invoice_currency"], code)
            self.assertEqual(plan["execution"]["steps"], [])
            result = execute(req)
            self.assertEqual(result["execution"]["steps"], ["invoice"])
            self.assertEqual(result["execution"]["models_loaded"], 0)
            r = result["result"]
            self.assertEqual(r["currency"], code)
            self.assertEqual(r["matched_currency"], code)
            self.assertEqual((r["total"], r["amount_due"]), ("147.00", "144.65"))
            self.assertTrue(r["arithmetic_checked"])
            self.assertEqual(r["evidence"]["paid"]["line"], 4)
            for q in ("Invoice total and amount due", "Valor a pagar"):
                out = ask(
                    AskRequest(instruction=q, inputs=args, presentation="diagnostic")
                )
                self.assertEqual(out["result"], r)

    def test_reject_currency_ambiguity(self):
        for value in (
            "10,00",
            "€ 10,00",
            "GBP 10.00",
            "10,00 eur",
            "10,00EUR",
            "10,00 EUR EUR",
            "EUR 10,00 EUR",
            "EUR 10,000",
            "EUR 1.00.00",
            "EUR １.００",
        ):
            with self.subTest(value=value), self.assertRaises(PoolError):
                invoice([(1, "Total: " + value)], expected_currency="EUR")
        text = sample("EUR").replace("7,00 EUR", "7,00 CAD")
        with self.assertRaises(PoolError):
            invoice([(1, text)], expected_currency="EUR")

    def test_reject_non_invoice_or_critical(self):
        inputs = {"invoice_currency": "CHF", "text": sample("CHF")}
        for cap, risk in (("invoice", "critical"), ("count", "standard")):
            out = execute(
                Request(inputs=inputs, capabilities=[cap], policy={"risk": risk})
            )
            self.assertFalse(out.get("result"))
            self.assertEqual(out["execution"]["steps"], [])

    def test_old_parser_and_arithmetic_guards(self):
        for value, currency in [
            ("EUR 1.200,00", "EUR"),
            ("1,200.00 GBP", "GBP"),
            ("1200.00", None),
        ]:
            r = invoice([(1, "Total: " + value)])
            self.assertEqual(r["total"], "1200.00")
            self.assertEqual(r["currency"], currency)
            self.assertNotIn("matched_currency", r)
        with self.assertRaises(PoolError):
            invoice([(1, sample("CHF"))])
        for bad in (
            sample("CHF").replace("144,65", "144,66"),
            sample("CHF") + "\nIVA: CHF 7,00",
            sample("CHF").replace("140,00", "140,10"),
        ):
            with self.assertRaises(PoolError):
                invoice([(1, bad)], expected_currency="CHF")


class InvoiceNumberFields(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(
            os.environ, MODEL_POOL_HOME=folder.name, XDG_RUNTIME_DIR=folder.name
        )
        env.start()
        self.addCleanup(env.stop)

    def lookup(self, question, text):
        return ask(
            AskRequest(
                instruction=question, inputs={"text": text}, presentation="diagnostic"
            )
        )

    def test_selects_label_and_preserves_page_line(self):
        for prompt, labels in [
            (
                "Qual é o número da fatura?",
                ["N.º da fatura", "Número de fatura", "Fatura n.º", "Fatura nº"],
            ),
            (
                "What is the invoice number?",
                ["Invoice No.", "Invoice number", "Invoice #", "Invoice ID"],
            ),
        ]:
            for label in labels:
                with self.subTest(label=label):
                    text = f"Invoice date: 2026-03-04\n{label}: AB-204\nTotal da fatura: 473,00 EUR\nInvoice total: 473.00 EUR"
                    out = self.lookup(prompt, text)
                    self.assertEqual(out["status"], "ok")
                    self.assertEqual(
                        out["result"]["fields"],
                        [{"field": label, "value": "AB-204", "page": None, "line": 2}],
                    )
                    self.assertEqual(out["execution"]["models_loaded"], 0)
                    self.assertEqual(out["execution"]["generative_calls"], 0)

    def test_missing_number_does_not_return_other_invoice_fields(self):
        text = "Data da fatura: 2026-03-04\nTotal da fatura: 20 EUR\nInvoice total: 20 EUR\nPrevious invoice number: 401\nInvoice number of items: 12"
        for prompt in ("Qual é o número da fatura?", "What is the invoice number?"):
            out = self.lookup(prompt, text)
            self.assertEqual(out["status"], "abstain")
            self.assertEqual(out["error"]["code"], "empty_result")
            self.assertFalse(out.get("result"))

    def test_tax_label_matches_a_token(self):
        out = self.lookup(
            "Qual é o NIF?", "Manifest: 31\nNIF do emitente: A\nSignificant: B"
        )
        self.assertEqual([x["value"] for x in out["result"]["fields"]], ["A"])

    def test_combined_fields_are_a_union(self):
        out = self.lookup(
            "Indica o NIF e o número da fatura.",
            "Invoice total: 33\nNIF: A\nInvoice No.: F-5",
        )
        self.assertEqual([x["value"] for x in out["result"]["fields"]], ["A", "F-5"])

    def test_generic_request_keeps_labels(self):
        text = "Invoice date: 2026-03-04\nInvoice number: A\nInvoice total: 20 EUR"
        out = self.lookup("Extract the fields", text)
        self.assertEqual([x["line"] for x in out["result"]["fields"]], [1, 2, 3])

    def test_incomplete_combined_lookup_abstains(self):
        for text in (
            "NIF: A",
            "Invoice number: A",
            "NIF: A\n" * 100 + "Invoice number: A",
        ):
            out = self.lookup("Indica o NIF e o número da fatura", text)
            self.assertEqual(out["status"], "abstain")
            self.assertFalse(out.get("result"))
