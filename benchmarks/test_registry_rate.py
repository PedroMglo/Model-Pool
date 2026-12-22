"""Exercise audit controls without installing the statistics extra or public catalogues."""

import unittest
from copy import deepcopy
from unittest.mock import patch

import registry_records as registry
from registry_reference import boundaries


class RegistryRate(unittest.TestCase):
    def setUp(self):
        self.pin = registry.read(registry.PLAN)
        self.report = registry.read(registry.REPORT)
        self.source = self.report["evaluation"]["pci-ids"]

    def test_population(self):
        rows = list(registry.records())
        self.assertEqual(len(rows), 4)
        self.assertEqual(
            {(r.scope.language, r.scope.origin) for r in rows},
            {(lang, src) for lang in ("pt", "en") for src in ("pci-ids", "iso-codes")},
        )
        self.assertEqual(len({r.scope.partition for r in rows}), 2)
        for row in rows:
            self.assertEqual(row.scope.risk, "critical")
            self.assertEqual(row.cases, 192)
            self.assertEqual(row.decisions.verified, row.decisions.accepted)

    def test_lost_language(self):
        del self.source["en"]
        with self.assertRaises(ValueError):
            registry.audit(self.pin, self.report)

    def test_missing_verification(self):
        self.source["pt"]["verified"] -= 1
        with self.assertRaises(ValueError):
            registry.audit(self.pin, self.report)

    def test_wrong_cost(self):
        for key, value in (
            ("max", 21),
            ("p95", 0),
            ("seconds", 0),
            ("peak_kib", 1024**2 + 1),
        ):
            with (
                self.subTest(key=key),
                patch.dict(self.source["en"], {key: value}),
                self.assertRaises(ValueError),
            ):
                registry.audit(self.pin, self.report)

    def test_extra_events(self):
        for label in ("socket.connect", "worker", "online_worker"):
            events = self.report["events"]["iso-codes"]
            with (
                patch.dict(events, {label: events.get(label, 0) + 1}),
                self.assertRaises(ValueError),
            ):
                registry.audit(self.pin, self.report)

    def test_no_precision_inflation(self):
        cell = self.source["pt"]
        cell["status"] = {"correct": 180, "display": 12}
        cell["precision"] = 1.0
        with self.assertRaises(ValueError):
            registry.audit(self.pin, self.report)

    def test_changed_evidence(self):
        copy = deepcopy(self.report)
        copy["plan"] = "0" * 64
        old = registry.read
        with (
            patch.object(
                registry,
                "read",
                lambda path: copy if path == registry.REPORT else old(path),
            ),
            self.assertRaises(ValueError),
        ):
            list(registry.records())

    def test_wrong_posterior_quantile(self):
        scale = 10**13
        proof = {
            "cdf_targets_over_40": [1, 39],
            "interval_scale": scale,
            "interval_brackets": [
                [k * scale // 40 - 4, k * scale // 40 + 4] for k in (1, 39)
            ],
        }
        value = {"interval_95": [0.025, 0.975]}
        boundaries(1, 1, value, proof)
        with self.assertRaises(ValueError):
            boundaries(2, 1, value, proof)
