"""Spatial PDF reading remains explicit, verifiable and model-free."""

import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import Inputs, PoolError, Request
from model_pool_mcp.graph import contracts, validate
from model_pool_mcp.pdf_page import row_text
from model_pool_mcp.service import preview


class PageRows(unittest.TestCase):
    def test_horizontal_order_and_unicode_offsets(self):
        text, rows = row_text(
            [
                ("4.00", (55, 10, 70, 19)),
                ("Preço", (7, 45, 50, 55)),
                ("Taxa", (7, 10.1, 23, 19.1)),
            ]
        )
        self.assertEqual(text, "Preço\nTaxa 4.00")
        self.assertEqual(rows[1], {"start": 6, "end": 15, "box": [7, 10, 70, 19.1]})
        data = Inputs(page=3, page_order="rows")
        result = {
            "method": "pdfium_rows",
            "text": text,
            "rows": rows,
            "page": 3,
            "pages": 4,
            "truncated": False,
        }
        validate("read_page", result, data)
        for changes in (
            {"truncated": True},
            {"page": 4},
            {"method": "tesseract"},
            {"text": "missing"},
            {"rows": []},
            {"rows": [rows[0], {**rows[1], "start": 5}]},
            {"rows": [rows[0], {**rows[1], "box": [0, 0, float("inf"), 5]}]},
        ):
            with self.assertRaises(PoolError):
                validate("read_page", {**result, **changes}, data)

    def test_no_vertical_chaining(self):
        words = [
            (c, (x, y, x + 2, y + 10))
            for c, x, y in [("A", 1, 20), ("B", 5, 17), ("C", 1, 14)]
        ]
        self.assertEqual(row_text(words)[0], "A B\nC")
        with patch("model_pool_mcp.pdf_page.MAX_ROWS", 1), self.assertRaises(PoolError):
            row_text(words)

    def test_plan_and_exclusions(self):
        self.assertEqual(Inputs().page_order, "native")
        self.assertEqual(contracts()["read_page"]["page_order"], ["native", "rows", "scan"])
        with self.assertRaises(ValueError):
            Inputs(page_order="auto")

        def plan(cap="read_page", **policy):
            return preview(
                Request(
                    capabilities=[cap],
                    inputs={
                        "file_type": "pdf",
                        "file_b64": "AAAA",
                        "page_order": "rows",
                    },
                    policy=policy,
                )
            )

        for excluded in ([], ["ocr"]):
            out = plan(exclude=excluded, max_steps=1)
            self.assertEqual(out["status"], "preview")
            graph = out["planning"]["graph"]
            self.assertEqual([n["capability"] for n in graph], ["read_page"])
            self.assertEqual(graph[0]["page_order"], "rows")
            self.assertFalse(out["execution"]["steps"])
        for bad in (
            plan("count_pages"),
            plan(include_image_text=True),
            plan(exclude=["read_page"]),
            plan(risk="critical"),
        ):
            self.assertNotEqual(bad["status"], "preview")
            self.assertFalse(bad["execution"]["steps"])
