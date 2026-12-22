"""Audit sparse matching and distinguish joint replays from direct observations."""

import json
import unittest

import density_audit as audit
import density_score as score
import density_trial as trial
import field_disagreement as diagnostic
import field_frontier as frontier
from additional_records import density_alignment
from check import HERE, digest


def choose(first, second, size=32):
    return {
        k: (links, used)
        for k, links, used in diagnostic.policies(
            (first, second), [["text"] * (size * 5)] * 2
        )
    }[score.PRIMARY]


class Density(unittest.TestCase):
    def test_completing_a_nonempty_list(self):
        x = {"available": 3, "correct": 2, "wrong": 0, "accepted": 2}
        rows = {k: x for k in frontier.CONTROLS}
        rows["union"] = {**x, "correct": 3, "accepted": 3}
        self.assertEqual(frontier.compare(rows, "union")["only_team"], 1)
        rows["exact"] = rows["union"]
        rows["union"] = {**x, "correct": 3, "wrong": 1, "accepted": 4}
        self.assertEqual(frontier.compare(rows, "union")["only_single"], 1)
        empty = {
            k: {"available": 0, "correct": 0, "wrong": 0, "accepted": 0} for k in rows
        }
        self.assertEqual(frontier.compare(empty, "union")["team_full"], 0)

    def test_exclusive_counts(self):
        info = trial.b.read(HERE / "results/field-frontier.json")
        self.assertEqual(info["adapter"], digest(HERE / "field_frontier.py"))
        self.assertEqual(
            info["sources"], [digest(frontier.BASE), digest(frontier.FRESH)]
        )
        for study in info["results"].values():
            for record in study.values():
                counts = record["counts"]
                self.assertEqual(
                    counts["only_team"] - counts["only_single"],
                    counts["team_full"] - counts["single_full"],
                )
                self.assertEqual(
                    len(record["exclusive"]),
                    counts["only_team"] + counts["only_single"],
                )

    def test_population(self):
        plan = trial.b.read(trial.PLAN)
        self.assertEqual(len(plan["eligible"]), 8)
        self.assertEqual(plan["design"], trial.b.read(trial.DESIGN))
        self.assertEqual(
            plan["counts"],
            {
                "missing": 0,
                "invalid": 0,
                "duplicate": 24,
                "excluded": 24,
                "prior_extra": 11,
                "universe": 1884,
            },
        )
        for name, value in plan["helpers"].items():
            self.assertEqual(digest(HERE / name), value)
        a = trial.partition(range(100))
        self.assertEqual(a, trial.partition(reversed(range(100))))
        for name, (left, right) in a.items():
            self.assertEqual(left, a["half"][0])
            self.assertEqual([len(set(s)) for s in (left, right)], [32, 32])
            self.assertEqual(len(set(left) & set(right)), trial.VIEWS[name])

    def test_support_boundary(self):
        links = {(i, i) for i in range(4)}
        extra = {(7, 7)}
        self.assertEqual(choose(links - {(0, 0)}, extra), (set(), (0,)))
        self.assertEqual(choose(links, extra), (links | extra, (0, 1)))
        self.assertEqual(choose(links, extra, 33), (set(), (0,)))
        full = {(i, i) for i in range(32)}
        self.assertEqual(choose(full, extra), (full, (0,)))
        self.assertEqual(audit.simulate(links, extra), (links | extra, True))

    def test_conflicts_never_reroute(self):
        links = {(i, i) for i in range(5)}
        rival = {(2, 4), (1, 3), (7, 7)}
        expected = {(0, 0), (7, 7)}
        self.assertEqual(choose(links, rival), (expected, (0, 1)))
        self.assertEqual(audit.simulate(links, rival), (expected, True))

    def test_recover(self):
        edges = [[i, 7 - i] for i in range(4)]
        self.assertEqual(audit.recover(edges), {(0, 1)})
        self.assertFalse(audit.recover(edges[:-1]))
        for bad in (edges + [[3, 77]], edges + [[8, 7]], [[128, 4]]):
            with self.assertRaises(ValueError):
                audit.recover(bad)

    def test_prior_diagnostic(self):
        report = trial.b.read(HERE / "results/field-disagreement.json")
        self.assertEqual(report["script"], digest(HERE / "field_disagreement.py"))
        for study, data in report["results"].items():
            self.assertEqual(
                report["inputs"][study], digest(HERE / f"results/{study}.json")
            )
            for view in data.values():
                buckets = view["buckets"]
                for key in ("correct", "wrong"):
                    self.assertEqual(
                        sum(
                            r[key] for name, r in buckets.items() if name != "contested"
                        ),
                        view["methods"]["union"][key],
                    )

    def test_reports(self):
        report = json.loads(audit.REPORT.read_text())
        for view, blocks in report["blocks"].items():
            self.assertEqual(score.summarize(blocks), report["results"][view])
        records = list(density_alignment())
        self.assertEqual(len(records), 8)
        self.assertTrue(all(r.cases == 256 and r.blockers() for r in records))
        self.assertEqual(
            {r.configuration for r in records},
            {name + ".fields" for name in diagnostic.ARMS},
        )
