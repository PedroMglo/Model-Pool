"""Audit the fixed population, crossover and negative controls without private data."""

import unittest

import nano_build as build
import nano_rank as rank
import nano_records as records
from check import digest
from squad_context import read

from examples.grouped_index import unpack_batches


class NanoQuora(unittest.TestCase):
    def test_grouped_index_boundaries(self):
        header = {"representation_id": "test", "role": "query", "dimension": 1}
        vectors = [[i] for i in range(19)]
        result = {**header, "vectors": vectors, "batch_sizes": [2, 16, 1]}
        parts = unpack_batches(result)
        self.assertEqual([len(x["vectors"]) for x in parts], [2, 16, 1])
        self.assertEqual([v for part in parts for v in part["vectors"]], vectors)
        for part in parts:
            self.assertEqual(part, {**header, "vectors": part["vectors"]})
        for sizes in ([2, 16], [1, 17, 1], [True, 16, 2], [], [4, 4, 4, 4, 3]):
            with self.assertRaises(ValueError):
                unpack_batches({**result, "batch_sizes": sizes})

    def test_population_and_crossover(self):
        parts = {
            key: dict.fromkeys(range(n), "a")
            for key, n in read(build.PLAN)["sizes"].items()
        }
        tasks = list(build.tasks(parts))
        self.assertEqual(len(tasks), 160)
        self.assertEqual(sum(r[4] for r in tasks), 80)
        for i, name in enumerate(build.NAMES):
            rows = [r for r in tasks if r[0] == name]
            # Alternation restarts for the single query block.
            self.assertEqual(sum(r[4] for r in rows), 41 if i == 0 else 39)
            self.assertTrue(all(r[4] == ((r[2] // 64 + i) % 2 == 0) for r in rows))
            self.assertEqual(sum(len(r[3]) for r in rows), 320)
            self.assertEqual(list(map(len, rows[-2][3])), [16, 16, 16, 6])
            self.assertEqual(list(map(len, rows[-1][3])), [16, 16, 16, 2])
            for role, values in parts.items():
                self.assertEqual(
                    sum(len(v) for r in rows if r[1] == role for v in r[3]), len(values)
                )

    def test_plan_and_controls(self):
        self.assertEqual(rank.plan(), read(rank.PLAN))
        self.assertEqual(digest(rank.PLAN), records.PIN)
        pin = read(build.PLAN)
        self.assertEqual(pin["models"].keys(), set(rank.pair.ENCODERS))
        self.assertEqual(pin["policy"]["max_steps"], 4)
        self.assertEqual(pin["files"], build.FILES)

    def test_denies_truncated_steps_and_missing_calls(self):
        cost = {"loads": 1, "steps": 1, "peak": 100, "controls": 0, "seconds": 0.5}
        data = {"single": [cost] * 4, "grouped": [{**cost, "steps": 4}]}
        rank.verify_costs(data, range(4))
        for change in (
            {"steps": 3},
            {"seconds": 61},
            {"peak": 0},
            {"controls": 1},
            {"loads": 2},
        ):
            with self.assertRaises(ValueError):
                rank.verify_costs(
                    {**data, "grouped": [{**data["grouped"][0], **change}]}, range(4)
                )
        with self.assertRaises(ValueError):
            rank.verify_costs({**data, "single": [cost] * 3}, range(4))

    def test_new_collection_is_diagnostic(self):
        rows = list(records.records())
        self.assertEqual(len(rows), 5)
        for row in rows:
            self.assertEqual(
                (row.scope.universe, row.scope.eligible, row.cases), (50, 50, 50)
            )
            self.assertEqual(row.scope.split, "diagnostic")
            self.assertEqual(row.scope.origin, "nanoquora")
            self.assertTrue(row.blockers())
        data = read(records.RESULT)
        data["stats"]["cost_signal"] = not data["stats"]["cost_signal"]
        with self.assertRaisesRegex(ValueError, "Cost signal"):
            records.audit_costs(data, read(records.PLAN), read(records.BUILD))
