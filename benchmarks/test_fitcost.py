"""Audit published offline selections without private sources, weights or a store."""

import json
import unittest

import fitcost
from check import HERE, LOCK, digest


def read(name):
    return json.loads((HERE / name).read_text())


class FitCost(unittest.TestCase):
    def setUp(self):
        self.plan = read("fitcost-plan.json")
        self.report = read("results/fitcost.json")
        self.groups = {
            r["origin"]: r for r in read("results/team-value.json")["groups"]
        }

    def test_receipt(self):
        p = self.plan
        self.assertEqual(p["protocol"], LOCK)
        self.assertEqual(self.report["plan"], digest(HERE / "fitcost-plan.json"))
        self.assertEqual(p["adapter"], digest(HERE / "fitcost.py"))
        self.assertEqual(p["source"], digest(HERE / "results/team-value.json"))
        self.assertEqual(p["profiles"], fitcost.PROFILES)
        self.assertEqual(p["scores"], fitcost.SCORES)
        self.assertEqual(
            p["network"],
            {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
        )
        self.assertEqual(
            p["wheel"],
            read("results/offline-fitcost.json")["installation"]["candidate"]["wheel"],
        )
        self.assertEqual(
            p["records"],
            fitcost.seal(
                sorted(
                    v["record"]
                    for r in self.groups.values()
                    for v in r["methods"].values()
                )
            ),
        )
        self.assertEqual(set(self.report["results"]), set(p["profiles"]))

    def test_exclusion_and_cost(self):
        for profile, result in self.report["results"].items():
            rows = result["cases"]
            self.assertEqual(result["summary"], fitcost.aggregate(rows))
            by_origin = {r["origin"]: r for r in rows}
            self.assertEqual(set(by_origin), set(self.groups) - {"belebele"})
            self.assertEqual(len(rows), 21)
            for origin, row in by_origin.items():
                group = self.groups[origin]
                methods = group["methods"]
                self.assertEqual(row["study"], group["study"])
                self.assertEqual(set(row["errors"]), set(methods))
                for k, v in methods.items():
                    reasons = list(v["blockers"])
                    if (
                        v["coverage"]
                        < self.plan["profiles"][profile]["minimum_coverage"]
                    ):
                        reasons.append("coverage_limit")
                    threshold = self.plan["scores"][group["metric"]]
                    if (
                        v["score"] < threshold
                        if group["metric"] == "link_f1"
                        else v["score"] > threshold
                    ):
                        reasons.append("score_limit")
                    self.assertEqual(
                        reasons,
                        [
                            x
                            for x in row["errors"][k]
                            if x not in ("latency_limit", "memory_limit")
                        ],
                    )
                self.assertEqual(
                    set(row["from"]),
                    {
                        k
                        for k, g in self.groups.items()
                        if k != origin and g["study"] == group["study"]
                    },
                )

                def seconds(name, origins):
                    return sum(
                        self.groups[x]["methods"][name]["seconds"] for x in origins
                    )

                peers = row["from"]
                candidates = [
                    k
                    for k in methods
                    if all(not by_origin[x]["errors"][k] for x in peers)
                ]
                choice = min(
                    candidates, key=lambda k: (seconds(k, peers), k), default=None
                )
                self.assertEqual(row["choice"], choice)
                valid = [k for k in methods if not row["errors"][k]]
                best = min(valid, key=lambda k: (seconds(k, [origin]), k), default=None)
                self.assertEqual(row["cheapest"], best)
                if choice in valid:
                    self.assertEqual(row["status"], "pass")
                    self.assertAlmostEqual(
                        row["ratio"],
                        seconds(choice, [origin]) / seconds(best, [origin]),
                    )
                else:
                    self.assertIsNone(row["ratio"])
                    self.assertEqual(
                        row["status"],
                        "fail" if choice else "missed" if best else "defer",
                    )

    def test_limits_are_not_a_transfer_guarantee(self):
        results = self.report["results"]
        base = results["base"]["summary"]
        self.assertEqual(
            base["counts"], {"pass": 8, "missed": 6, "fail": 5, "defer": 2}
        )
        self.assertEqual(base["failures"], {"precision": 4, "coverage_limit": 1})
        self.assertEqual(base["fixed"]["e5-small"], {"n": 21, "pass": 9})
        self.assertEqual(results["memory"]["summary"]["counts"], {"defer": 21})
        for row in results["memory"]["cases"]:
            self.assertTrue(all("memory_limit" in r for r in row["errors"].values()))

    def test_population_check_on_both_builds(self):
        for stage in ("fitcost", "peercheck"):
            result = read(f"results/selection-audit-{stage}.json")
            source = f"results/offline-{stage}.json"
            self.assertEqual(result["protocol"], LOCK)
            self.assertEqual(result["stage"], stage)
            self.assertEqual(result["installation"], digest(HERE / source))
            self.assertEqual(
                result["wheel"], read(source)["installation"]["candidate"]["wheel"]
            )
            self.assertEqual(result["files"], self.plan["files"])
            self.assertEqual(result["network"], self.plan["network"])
            self.assertEqual(result["adapter"], digest(HERE / "fitcost_audit.py"))
            self.assertEqual(result["helper"], self.plan["adapter"])
            self.assertEqual(result["original"], digest(HERE / "results/fitcost.json"))
            trials = result["trials"]
            self.assertTrue(trials["invalid"]["rejected"])
            self.assertEqual(trials["complete"], trials["missing"])
            self.assertIn(trials["complete"]["choice"], fitcost.SINGLES)
            self.assertEqual(trials["mismatch"]["rejected"], stage == "peercheck")
            self.assertEqual(
                result["unchanged_replays"], 84 if stage == "peercheck" else 0
            )
