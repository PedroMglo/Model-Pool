"""Audit the sealed Python inventory supplement without requiring either package."""

import io
import json
import unittest

from check import HERE, LOCK, digest
from symbol_inventory import declarations, observed


class SymbolTests(unittest.TestCase):
    def test_definitions(self):
        ref = declarations(
            io.StringIO(
                "class Boat:\n    async def sail(self):\n        def sail(): pass\n"
                "        return {'def ghost': 3}\n"
            )
        )
        self.assertEqual(ref.total(), 3)
        self.assertEqual(ref["def", "sail", 3], 1)
        out = observed(
            {
                "symbols": [
                    {"kind": "pair", "name": "unrelated", "line": 2},
                    {"kind": "class_definition", "name": "Boat", "line": 1},
                ]
            }
        )
        self.assertEqual(out, [["class", "Boat", 1]])

    def test_seal_and_coverage(self):
        data = json.loads((HERE / "results/symbols.json").read_text())
        plan = json.loads((HERE / "symbols-plan.json").read_text())
        self.assertEqual(data["receipt"], plan)
        self.assertEqual(plan["lock"], LOCK)
        for k, v in plan["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        initial = json.loads((HERE / "archive/symbols-initial.json").read_text())
        first = initial.pop("helpers")
        final = plan.pop("helpers")
        self.assertEqual(
            first["symbol_inventory.py"],
            final["archive/symbol_inventory_initial.py.txt"],
        )
        self.assertEqual(initial, plan)
        recovery = json.loads((HERE / "symbols-recovery.json").read_text())
        self.assertEqual(len(recovery["hashes"]), 23)
        self.assertNotIn(recovery["failed"], recovery["hashes"])
        for pkg, n, lost, defs, partial in [
            ("jinja2", 24, 1, 935, 17),
            ("packaging", 22, 0, 594, 18),
        ]:
            group = data["results"][pkg]
            self.assertEqual(group["definitions"], defs)
            self.assertEqual(group["interrupted"], lost)
            self.assertEqual(len(plan["packages"][pkg]["modules"]), n + lost)
            for name, row in group["arms"].items():
                self.assertEqual(row["traced"], n)
                self.assertEqual(row["selected"], n)
                self.assertEqual(row["cli_mismatch"], 0)
                self.assertEqual(row["accepted"], row["correct"])
                self.assertEqual(
                    row["truncated"], partial if name == "inspect_code" else 0
                )
                self.assertEqual(row["accepted"] + row["truncated"], n)
                self.assertEqual(row["matched"] + row["missing"], defs)
                self.assertEqual(row["extra"], 0)
