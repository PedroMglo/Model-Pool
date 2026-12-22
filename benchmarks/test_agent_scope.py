"""Check the service-name audit without needing the private task files."""

import json
import unittest

import agent_scope as scope
from check import HERE, LOCK, digest


def group():
    return (
        1,
        {
            "servers": ["primary"],
            "tasks": [
                {
                    "task_id": k,
                    "distraction_servers": [str(i) for i in range(n, n + 10)],
                }
                for k, n in [("a", 0), ("b", 0), ("c", 1)]
            ],
        },
    )


class ServiceScope(unittest.TestCase):
    def test_overlap_and_ties(self):
        data = scope.screen([group()], {"primary", "0"})
        self.assertEqual(
            data["minimum_additional_names"],
            [
                {"tasks": 1, "extra_services": 9, "ties": 2},
                {"tasks": 2, "extra_services": 9, "ties": 1},
                {"tasks": 3, "extra_services": 10, "ties": 1},
            ],
        )

    def test_invalid_services(self):
        for token in ("primary", "1", "", " x ", None):
            item = group()
            item[1]["tasks"][0]["distraction_servers"][0] = token
            with self.assertRaises(ValueError):
                scope.screen([item], {"primary"})
        with self.assertRaises(ValueError):
            scope.screen([group(), group()], {"primary"})

    def test_aggregate(self):
        report = json.loads((HERE / "results/p02-services.json").read_text())
        self.assertEqual(report["protocol"], LOCK)
        self.assertEqual(report["inventory"], digest(scope.INDEX))
        self.assertEqual(report["adapter"], digest(HERE / "agent_scope.py"))
        self.assertEqual(report["executed"], 0)
        data = report["screen"]
        self.assertEqual(data["tasks"], 104)
        self.assertEqual(data["primary_subset"], 12)
        self.assertEqual(data["subset_without_extra_services"], 0)
        self.assertEqual(
            [x["extra_services"] for x in data["minimum_additional_names"]],
            [9, 13, 16, 17, 18, 19, 20, 22, 22, 23, 24, 24],
        )
