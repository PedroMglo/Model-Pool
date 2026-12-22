"""JSON inspection preserves logical key identity and bounds."""

import json
import unittest
from importlib.util import find_spec
from types import SimpleNamespace

from model_pool_mcp.contracts import PoolError
from model_pool_mcp.extended import builtins
from model_pool_mcp.presentation import render


def inspect(text):
    return builtins("inspect_code", {"code_language": "json", "code": text})


@unittest.skipUnless(find_spec("tree_sitter_json"), "code extra")
class JsonKeys(unittest.TestCase):
    def test_decoded_order_duplicate_and_line(self):
        value = inspect('{"a":1,\n"\\u0061":[{"\\ud83c\\udf31":2}],\n"\\"":3,"":4}')
        self.assertEqual(
            [(x["name"], x["line"]) for x in value["symbols"]],
            [("a", 1), ("a", 2), ("🌱", 2), ('"', 3), ("", 3)],
        )
        self.assertFalse(value["truncated"])

    def test_visible_controls_are_escaped(self):
        value = inspect(r'{"line\nbreak":1,"\u0000":0,"":null}')
        text = render(
            "code",
            value,
            lambda pt, en: en,
            SimpleNamespace(positive="keys"),
            rank_fusion=False,
        )
        self.assertIn(r'"line\nbreak" (L1)', text)
        self.assertIn(r'"\u0000" (L1)', text)
        self.assertIn('"" (L1)', text)
        self.assertEqual(len(text.splitlines()), 2)

    def test_bounded_structural_nodes(self):
        data = {f"é{i}": "ó" * 20 for i in range(170)}
        plain = inspect(json.dumps(data, ensure_ascii=False))
        escaped = inspect(json.dumps(data))
        self.assertEqual(escaped, plain)
        self.assertFalse(escaped["truncated"])
        self.assertEqual(len(escaped["symbols"]), 170)
        many = inspect(json.dumps({str(i): i for i in range(900)}))
        self.assertTrue(many["truncated"])
        self.assertLessEqual(len(many["nodes"]), 500)

    def test_long_and_unpaired(self):
        value = inspect(json.dumps({"a" * 255 + "€": 0}))
        self.assertTrue(value["truncated"])
        self.assertEqual(value["symbols"][0]["name"], "a" * 255)
        intact = inspect(json.dumps({"é" * 128: 0}))
        self.assertFalse(intact["truncated"])
        self.assertEqual(intact["symbols"][0]["name"], "é" * 128)
        with self.assertRaises(PoolError):
            inspect(r'{"\ud800":1}')

    def test_malformed_keeps_diagnostics(self):
        r = inspect('{"a": [1,,2]}')
        self.assertTrue(r["has_error"])
        self.assertTrue(r["diagnostics"])
