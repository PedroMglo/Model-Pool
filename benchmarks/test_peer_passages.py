"""Verify peer corroboration with synthetic rankings and aggregate receipts."""

import json
import unittest

from check import HERE, digest
from peer_passages import PLAN, A, B, choices
from peer_passages_score import BASE, CANDIDATE, decision, loss, summarize

from examples.peer_review import preferred_source


class PeerPassages(unittest.TestCase):
    def test_artifacts_match_study_plans(self):
        record = json.loads((HERE / "results/weight-audit.json").read_text())
        self.assertEqual(record["adapter"], digest(HERE / "weight_audit.py"))
        self.assertEqual(
            record["network"],
            {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
        )
        models = record["models"]
        self.assertEqual(set(models), {A, B, "gliner-multi", "gliner-backbone"})
        self.assertEqual(sum(m["files"] for m in models.values()), 11)
        for filename, field in (
            ("passage-plan.json", "models"),
            ("multinerd-pt-plan.json", "pins"),
        ):
            self.assertEqual(record["plans"][filename], digest(HERE / filename))
            for name, revision in json.loads((HERE / filename).read_text())[
                field
            ].items():
                item = models[name]
                self.assertEqual(item["revision"], revision)
                self.assertEqual(item["store"], "research" if name == B else "default")
                self.assertRegex(item["snapshot"], r"^[a-f0-9]{64}$")
                self.assertGreater(item["bytes"], 0)

    def test_confirmation_does_not_replace_preferred(self):
        lexical = [{A: 2, "bm25": 1, B: 1}, {A: 1, B: 2}]
        output = choices({"top": [0], "votes": lexical})
        self.assertEqual(output["supported"], 0)
        self.assertEqual(output["preferred"], 1)
        self.assertIsNone(output[BASE])
        self.assertIsNone(output[CANDIDATE])
        lexical[0][B], lexical[1][B] = 2, 1
        output = choices({"top": [0], "votes": lexical})
        self.assertIsNone(output[BASE])
        self.assertEqual(output[CANDIDATE], 1)
        self.assertIsNone(output["supported"])

    def test_reject_artificial_support(self):
        rows = [{A: 1, B: 1.5, "unrelated": 1}, {A: 2, B: 1.5}]
        self.assertIsNone(preferred_source(rows, A, peers=[B]))
        for peers in ([A], [B, B]):
            with self.assertRaises(ValueError):
                preferred_source(rows, A, peers=peers)
        self.assertIsNone(preferred_source(rows, B, peers=[A]))
        self.assertIsNone(preferred_source([], A, peers=[B]))

    def test_loss_counts_refusal_and_zero_index(self):
        outcomes = [decision(k, 0) for k in (0, 1, None)]
        self.assertEqual([loss(x, 10) for x in outcomes], [0, 10, 1])
        rows = summarize([(i, {"candidate": x}) for i, x in enumerate(outcomes)])
        self.assertEqual(rows["candidate"]["precision"], 0.5)
        self.assertEqual(rows["candidate"]["coverage"], 2 / 3)
        self.assertEqual(rows["candidate"]["cost"], {"1": 2, "10": 11, "50": 51})

    def test_fixed_inputs(self):
        pin = json.loads(PLAN.read_text())
        self.assertEqual(pin["parent"], digest(HERE / "passage-plan.json"))
        self.assertEqual(pin["diagnostic"], digest(HERE / "results/passage.json"))
        for k, v in pin["files"].items():
            self.assertEqual(digest(HERE.parent / k), v)
        self.assertEqual(pin["pairs"], 192)

    def test_confirmation_receipt(self):
        report = json.loads((HERE / "results/peer-passages.json").read_text())
        self.assertEqual(report["plan"], digest(PLAN))
        self.assertEqual(report["scorer"], digest(HERE / "peer_passages_score.py"))
        self.assertFalse(report["promotion"])
        self.assertEqual(set(report["results"]), {"por", "eng"})
        self.assertEqual(
            report["met_both"],
            all(all(r["checks"].values()) for r in report["results"].values()),
        )
        for group in report["results"].values():
            n = group["n"]
            self.assertEqual(n, 192)
            self.assertEqual(
                set(group["methods"]),
                {
                    "preferred",
                    "unique",
                    "supported",
                    "unanimous",
                    BASE,
                    CANDIDATE,
                    "withhold",
                },
            )
            base, peer = [group["methods"][k] for k in (BASE, CANDIDATE)]
            self.assertEqual(
                group["checks"],
                {
                    "coverage": peer["coverage"] > base["coverage"],
                    "precision": (peer["precision"] or 0) >= 0.98,
                    "cost": peer["cost"]["10"] < base["cost"]["10"],
                },
            )
            self.assertEqual(n - base["withheld"], group["routes"]["consensus"]["n"])
            self.assertEqual(group["cost"]["loads"], n + base["withheld"])
            change = group["saved_cost_per_query"]
            self.assertEqual(change["units"], n)
            self.assertEqual(change["improved"], peer["correct"] - base["correct"])
            self.assertEqual(change["worse"], peer["wrong"] - base["wrong"])
            self.assertAlmostEqual(
                change["delta"], (base["cost"]["10"] - peer["cost"]["10"]) / n
            )
            for name, row in group["methods"].items():
                accepted = n - row["withheld"]
                self.assertEqual(accepted, row["correct"] + row["wrong"])
                self.assertEqual(
                    row["precision"], row["correct"] / accepted if accepted else None
                )
                self.assertEqual(row["coverage"], accepted / n)
                self.assertEqual(row["cost"]["10"], 10 * row["wrong"] + row["withheld"])
                for field in ("correct", "wrong", "withheld"):
                    self.assertEqual(
                        row[field],
                        sum(
                            r["methods"][name][field]
                            for r in group["routes"].values()
                            if r["n"]
                        ),
                    )
