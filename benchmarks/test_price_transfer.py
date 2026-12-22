"""Cross-check public cost and transfer records without the local catalog text."""

import json
import unittest

import price_transfer as p
import price_transfer_score as audit
from check import HERE, LOCK, digest


class Transfer(unittest.TestCase):
    def setUp(self):
        self.plan = p.b.read(p.PLAN)
        self.report = json.loads((HERE / "results/price-transfer.json").read_text())

    def test_population(self):
        self.assertEqual(self.plan["protocol"], LOCK)
        self.assertEqual(digest(p.PLAN), self.report["plan"])
        self.assertEqual(
            digest(HERE / "price_transfer_score.py"), self.report["scorer"]
        )
        for name, value in self.plan["helpers"].items():
            self.assertEqual(digest(HERE / name), value)
        earlier = {k for path, _ in p.PRIOR for k in p.b.read(path)["sources"]}
        self.assertEqual(len(earlier), 24)
        self.assertFalse(earlier.intersection(self.plan["sources"]))
        self.assertEqual(set(self.report["results"]), set(self.plan["sources"]))
        self.assertEqual(len(self.report["results"]), 3)
        for k, r in self.plan["sources"].items():
            self.assertGreaterEqual(r["counts"]["eligible"], 160)
            self.assertLess(self.report["elapsed"][k], self.plan["limit_seconds"])

    def test_loss(self):
        for result in self.report["results"].values():
            for view, group in result.items():
                models = group["methods"]
                self.assertEqual(set(models), set(p.ARMS))
                for arm, r in models.items():
                    self.assertEqual(r["sources"], 80)
                    self.assertEqual(
                        r["available"],
                        {"complete": 80, "partial": 64, "disjoint": 0}[view],
                    )
                    self.assertEqual(r["available"], group["defer"])
                    self.assertEqual(r["wrong"] + r["correct"], r["accepted"])
                    self.assertEqual(
                        r["missed"] + r["accepted"] - r["on_missing"], r["available"]
                    )
                    self.assertEqual(
                        r["precision"],
                        r["correct"] / r["accepted"] if r["accepted"] else None,
                    )
                    self.assertEqual(r["coverage"], r["accepted"] / 80)
                    self.assertIsNone(r["error"])
                    self.assertEqual(r["loss"], 10 * r["wrong"] + r["missed"])
                    self.assertEqual(r["loss_1"], r["wrong"] + r["missed"])
                    self.assertEqual(r["controls"], int(arm != "lexical"))
                    self.assertLessEqual(r["steps"], 36)
                    self.assertEqual(
                        r["parity"],
                        [True] * 3 if arm == "assignment" and view == "partial" else [],
                    )
                self.assertEqual(
                    group["beats_all"],
                    models["assignment"]["loss"]
                    < min(
                        [group["defer"]]
                        + [v["loss"] for k, v in models.items() if k != "assignment"]
                    ),
                )

    def test_changes(self):
        for result in self.report["results"].values():
            for view in result.values():
                team = view["methods"]["assignment"]
                for arm, v in view["vs"].items():
                    other = view["methods"][arm]
                    self.assertEqual(
                        team["correct"] - other["correct"], v["recovered"] - v["lost"]
                    )
                    self.assertEqual(
                        team["wrong"], v["shared_errors"] + v["new_errors"]
                    )
                    self.assertEqual(
                        other["wrong"], v["shared_errors"] + v["removed_errors"]
                    )
                    if arm in p.b.bitext.ENCODERS:
                        self.assertLessEqual(view["unique_vs_singles"], v["recovered"])
        self.assertEqual(self.report["gates"], audit.gates(self.report["results"]))

    def test_support_limits(self):
        support = p.b.read(HERE / "results/price-support.json")
        self.assertEqual(support["protocol"], LOCK)
        self.assertEqual(support["adapter"], digest(HERE / "price_support.py"))
        for k, v in support["sources"].items():
            self.assertEqual(v, digest(HERE / "results" / (k + ".json")))
        for app, views in support["results"].items():
            for view, r in views.items():
                for observation in r["support"]:
                    self.assertEqual(
                        observation["supported"],
                        observation["common"] >= observation["minimum"],
                    )
                m = r["methods"]
                for k, v in m.items():
                    self.assertEqual(v["wrong"] + v["correct"], v["accepted"])
                    self.assertEqual(v["loss"], 10 * v["wrong"] + v["missed"])
                    if k in [
                        "primary",
                        "either",
                        "secondary",
                        "supported_primary",
                        "supported_team",
                    ]:
                        for key in ["correct", "wrong"]:
                            self.assertLessEqual(v[key], m["team"][key])
                if app in p.NAMES:
                    for key in ["correct", "wrong", "loss", "missed"]:
                        self.assertEqual(
                            m["team"][key],
                            self.report["results"][app][view]["methods"]["assignment"][
                                key
                            ],
                        )
                    if view == "disjoint":
                        self.assertEqual(m["supported_primary"]["accepted"], 0)
        self.assertEqual(
            support["results"]["belebele"]["disjoint"]["methods"]["supported_primary"][
                "wrong"
            ],
            232,
        )
