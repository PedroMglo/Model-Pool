"""Exercise multi-label review without loading any private conversation."""

import unittest
from unittest.mock import patch

import nlu_score as score
import nlu_trial as trial

from examples.multi_intents import MultiIntentReview


class Review(unittest.TestCase):
    def setUp(self):
        self.voter = MultiIntentReview(
            ["one", "two", "three", "four", "five"],
            [["a", "b"], ["a"], ["b"], ["a"], []],
        )

    def test_components_and_whole_set(self):
        out = self.voter.ballot([1, 0, 2])
        self.assertEqual(
            out, {"majority": ("a", "b"), "nearest": ("a",), "unanimous": ()}
        )
        self.assertEqual(self.voter.ballot([0, 2])["majority"], ())
        self.assertEqual(self.voter.ballot([])["nearest"], ())

    def test_conflict(self):
        singles = {"bm25": [0, 1, 2], "e5": [2, 1, 0], "mini": [1, 3, 4]}
        fused = {name: [1, 3, 4] for name in trial.TEAMS}
        votes = self.voter.compare(singles, fused)
        self.assertEqual(votes[trial.PRIMARY], ())
        self.assertEqual(votes["bm25+e5.agreement"], ("a", "b"))
        self.assertEqual(votes["bm25+e5+mini.quorum"], ("a", "b"))
        self.assertEqual(votes["bm25+e5+mini.majority"], ("a",))
        with self.assertRaises(ValueError):
            self.voter.compare(singles, {})

    def test_invalid_votes(self):
        for positions in ([0, 0], [False], [5], [-1]):
            with self.assertRaises(ValueError):
                self.voter.ballot(positions)
        for texts, sets in [
            (["a", " A "], [[], []]),
            (["a"], [["a", "a"]]),
            (["a"], ["abc"]),
            (["a"], [[None]]),
        ]:
            with self.assertRaises(ValueError):
                MultiIntentReview(texts, sets)

    def test_partition(self):
        rows = {
            str(i): ("domain", i, i, text)
            for i, text in enumerate(
                ["first", "second", " FIRST ", "Third", "third", "Fourth", "fourth"]
                + [f"extra {i}" for i in range(18)]
            )
        }
        support = {k: ("a",) if k != "6" else ("b",) for k in list(rows)[2:]}
        with (
            patch.object(trial, "annotations", return_value=support) as reader,
            patch.dict(trial.build.SIZES, domain=len(rows)),
        ):
            test, keep, _, _, stats = trial.partition(rows, "domain", 0)
        reader.assert_called_once_with("domain", list(range(2, 20)))
        self.assertEqual(test, ["0", "1"])
        self.assertEqual(keep, ["3"] + list(rows)[7:])
        self.assertEqual(
            stats,
            {
                "support": 19,
                "test": 2,
                "removed_matches": 1,
                "repeated": 2,
                "conflicting_groups": 1,
            },
        )

    def test_no_empty_success(self):
        rows = [
            ((), ()),
            (("a",), ()),
            (("a", "b"), ("a",)),
            (("a",), ("a", "b")),
            ((), ("a",)),
            (("a", "b"), ("a", "b")),
        ]
        out = score.quality(rows)
        self.assertEqual(
            [
                out[k]
                for k in (
                    "exact",
                    "wrong",
                    "miss",
                    "withheld",
                    "false_on_empty",
                    "partial",
                    "subset",
                    "spurious_only",
                )
            ],
            [1, 3, 1, 1, 1, 2, 1, 1],
        )
        self.assertEqual(out["loss"]["10"], 31)
        self.assertEqual(out["precision"], 0.25)
        self.assertEqual(out["parts"]["tp"], 4)
        self.assertIsNone(score.quality([((), ())])["precision"])

    def test_availability_is_not_success(self):
        keys = [0, 1, 2]
        gold = {i: ("a", "b") for i in keys}
        votes = {i: {trial.PRIMARY: ("a",)} for i in keys}
        pools = {i: {arm: [("a",)] for arm in trial.SINGLES} for i in keys}
        pools[1]["e5"] = [("b",)]
        pools[2]["mini"] = [("a", "b")]
        result = score.diagnose(keys, gold, votes, pools)
        self.assertEqual(result["available"]["union@3.whole"], 1)
        self.assertEqual(result["available"]["union@3.parts"], 2)
        self.assertEqual(
            result["primary"], {"wrong.incomplete_pool": 1, "wrong.complete_pool": 2}
        )

    def test_duplicate_clusters(self):
        keys = score.units(
            {i: ("d", 2 * i, 0, text) for i, text in enumerate(["a", "b", " A ", "c"])}
        )
        self.assertEqual(keys[0], keys[2])
        self.assertEqual(len(set(keys.values())), 3)

    def test_receipt_and_splits(self):
        from check import HERE, digest
        from squad_context import read

        report = read(HERE / "results/nlu-review.json")
        self.assertFalse(report["promotion"])
        self.assertEqual(report["plan"], digest(trial.PLAN))
        self.assertEqual(report["build"], digest(trial.build.PLAN))
        self.assertEqual(trial.plan(), read(trial.PLAN))
        self.assertEqual(len(report["partition"]), 20)
        costs = report["costs"]
        self.assertLessEqual(costs["ranking_seconds"], trial.SECONDS)
        self.assertLessEqual(costs["embedding"]["build_seconds"], trial.build.SECONDS)
        for group in costs["embedding"]["by_model"].values():
            for role in ("query", "passage"):
                self.assertEqual(group[role]["loads"], 193)
                self.assertEqual(group[role]["all_calls"], 199)
        self.assertEqual(set(costs["fusion"]), set(trial.TEAMS))
        for arm in costs["fusion"].values():
            self.assertEqual(arm["n"], 3080)
            self.assertEqual(arm["loads"], 0)
        for domain, n in trial.build.SIZES.items():
            for i in range(10):
                p = report["partition"][f"{domain}-{i}"]
                self.assertEqual(sum(p.values()), n)

    def test_score_reconciliation(self):
        from check import HERE
        from squad_context import read

        report = read(HERE / "results/nlu-review.json")
        for name, n in {**trial.build.SIZES, "pooled": 3080}.items():
            data = report["results"][name]
            tables = data["views"]
            self.assertEqual(len(tables["all"]), 26)
            for tag, group in tables.items():
                for arm, r in group.items():
                    self.assertEqual(r["n"], r["proposed"] + r["withheld"] + r["miss"])
                    self.assertEqual(r["proposed"], r["exact"] + r["wrong"])
                    self.assertEqual(
                        r["supported"], r["miss"] + r["proposed"] - r["false_on_empty"]
                    )
                    self.assertEqual(r["loss"]["10"], r["miss"] + 10 * r["wrong"])
                    self.assertEqual(
                        r["precision"], score.fraction(r["exact"], r["proposed"])
                    )
                    if tag == "all":
                        self.assertEqual(r["n"], n)
                        for field in (
                            "n",
                            "exact",
                            "wrong",
                            "miss",
                            "withheld",
                            "proposed",
                            "supported",
                        ):
                            self.assertEqual(
                                r[field],
                                sum(
                                    tables[k][arm][field]
                                    for k in ("empty", "single", "multiple")
                                ),
                            )
            for arm, c in data["paired"].items():
                self.assertEqual(sum(c["changes"].values()), n)
                self.assertEqual(
                    c["saving"],
                    tables["all"][arm]["loss"]["10"]
                    - tables["all"][trial.PRIMARY]["loss"]["10"],
                )
            for view, diag in data["diagnostic"].items():
                v = diag["available"]
                self.assertLessEqual(v["union@3.whole"], v["union@3.parts"])
                self.assertLessEqual(v["union@3.parts"], v["union@16.parts"])
                self.assertEqual(
                    sum(diag["primary"].values()),
                    tables[view][trial.PRIMARY]["supported"],
                )

    def test_import_only_two_domains(self):
        import nlu_records

        rows = list(nlu_records.records())
        self.assertEqual(len(rows), 52)
        self.assertEqual(len({r.key for r in rows}), 52)
        self.assertTrue(
            all(r.blockers() and r.scope.split == "diagnostic" for r in rows)
        )
        self.assertEqual(sum(r.scope.channel == "reference" for r in rows), 6)

    def test_reject_modified_reports(self):
        import nlu_records
        from squad_context import read

        for keys in (
            ("banking", "views", "all", trial.PRIMARY, "wrong"),
            ("hotels", "views", "multiple", "e5.majority", "miss"),
            ("pooled", "paired", "mini.nearest", "saving"),
        ):
            report = read(nlu_records.SOURCE)
            section = report["results"]
            for field in keys[:-1]:
                section = section[field]
            section[keys[-1]] += 1
            with self.assertRaises(ValueError):
                list(nlu_records.entries(report))

    def test_phrase_warnings(self):
        from examples.intent_cues import IntentCues

        docs = [
            "change change seat",
            "change reservation",
            "change booking",
            "change date",
            "change flight",
        ] + [f"room {i}" for i in range(6)]
        idx = IntentCues(docs, [["edit"]] * 4 + [[]] * 7)
        rankings = {"a": [0, 1, 2], "b": [1, 4, 5], "c": [4, 5, 6]}
        note = idx.additions("Change a seat", ("travel",), rankings)["edit"]
        self.assertEqual(note["positive"], 4)
        self.assertEqual(len(note["positions"]), 5)
        self.assertEqual(note["providers"], ["a", "b"])
        self.assertFalse(idx.additions("change", (), rankings))
        self.assertFalse(idx.additions("change", ("edit",), rankings))
        self.assertFalse(idx.additions("change", ("flight",), rankings | {"b": []}))
        self.assertFalse(idx.evidence("seat"))
        with self.assertRaises(ValueError):
            idx.additions("change", ("flight",), {"a": [1, 2, 3]})

    def test_omissions_and_new_errors(self):
        import nlu_cues as cues
        from check import HERE, digest
        from squad_context import read

        result = read(HERE / "results/nlu-cues.json")
        self.assertEqual(cues.plan(), read(cues.PLAN))
        self.assertEqual(result["plan"], digest(cues.PLAN))
        self.assertFalse(result["promotion"])
        for domain, views in result["results"].items():
            for view, arms in views.items():
                reference = read(cues.SOURCE)["results"][domain]["views"][view]
                for arm, block in arms.items():
                    q = block["quality"]
                    a = reference[arm]
                    self.assertEqual(a, q["original"])
                    for tag, c in block["changes"].items():
                        self.assertEqual(
                            a["exact"]
                            + c["recovered"]
                            - c["spoiled"]
                            - c["correct_withheld"],
                            q[tag]["exact"],
                        )
                        self.assertEqual(
                            a["proposed"] - c["correct_withheld"] - c["wrong_withheld"],
                            q[tag]["proposed"],
                        )
                        self.assertEqual(
                            c["changed"],
                            sum(
                                c[k]
                                for k in (
                                    "recovered",
                                    "spoiled",
                                    "correct_withheld",
                                    "wrong_withheld",
                                    "still_wrong",
                                )
                            ),
                        )
        self.assertEqual(
            result["diagnostic_gain"],
            all(
                result["results"][d]["all"][trial.PRIMARY]["quality"]["guided"]["exact"]
                > result["results"][d]["all"][trial.PRIMARY]["quality"]["original"][
                    "exact"
                ]
                for d in trial.build.SIZES
            ),
        )
