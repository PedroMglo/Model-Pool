"""Audit cohorts, evidence composition and the separate review budget offline."""

import unittest
from collections import Counter

import history_long as long_rows
import history_score as s
import history_trial as trial
from check import HERE, LOCK, digest


class SubjectIndex(unittest.TestCase):
    def test_duplicates_and_limits(self):
        rows = {
            "a": ["geo", "A", "v", "b", "a", "c"],
            "b": ["geo", "A", "b", "c", "v", "a"],
            "c": ["geo", "x" * 901, "1", "2", "3", "4"],
            "d": ["geo", "Valid", "1", "2", "3", "4"],
        }
        values, excluded, counts = trial.prepare(
            {"en": rows, "pt": {**rows, "e": ["geo", "Other", "2", "1", "3", "4"]}}
        )
        self.assertEqual(values["en"]["a"], ("A", "a", "b", "c", "v"))
        self.assertEqual(excluded, {"a", "b", "c", "e"})
        self.assertEqual(
            counts,
            {"universe": 5, "missing": 1, "duplicate": 2, "invalid": 1, "excluded": 4},
        )

    def test_roles(self):
        ids = [str(i) for i in range(209)]
        for partition, limit in ((trial.partition, 48), (long_rows.small_blocks, 24)):
            seen = set()
            blocks = partition("test", ids)
            self.assertEqual(blocks, partition("test", ids[::-1]))
            for row in blocks:
                a, z = map(set, row["cases"]["partial"])
                left, right = map(set, row["cases"]["disjoint"])
                self.assertEqual(a, left)
                self.assertLessEqual(len(left), limit)
                self.assertEqual(len(left), len(right))
                self.assertEqual(len(z & a), (len(a) + 1) // 2)
                self.assertFalse(left & right)
                self.assertFalse(seen & (left | right))
                seen.update(left | right)
            self.assertEqual(len(seen), 208)

    def test_review_is_separate(self):
        pairs = {(i, i) for i in range(8)}
        values = {s.PRIMARY: pairs, s.SOLO: {(0, 0)}}
        confirmed = {(i, i) for i in range(1, 6)}
        row = s.review(
            [list(range(8)), list(range(6)) + [8, 9]],
            values,
            {("question", s.PEER): confirmed},
        )
        self.assertEqual(
            row,
            {
                "proposed": 7,
                "true": 5,
                "confirmed": 5,
                "reviewed": 5,
                "true_reviewed": 5,
                "accepted": 0,
            },
        )
        self.assertEqual(values[s.SOLO], {(0, 0)})

    def test_conflicts_and_conditional_cost(self):
        q = ("question", s.BASE)
        f = ("fields", s.BASE)
        peer = ("fields", s.PEER)
        other = ("question", s.PEER)
        links = {
            q: {(1, 1), (2, 2)},
            f: {(1, 1)},
            peer: {(1, 2), (2, 2)},
            other: {(1, 1)},
        }
        arms = {name: (pairs, calls) for name, pairs, calls in s.variants(links)}
        self.assertEqual(arms[s.PRIMARY], (links[q], [q, f, peer]))
        self.assertEqual(arms[s.BASE + "/checked"], (links[f], [q, f, peer, other]))
        links[f] = links[q]
        self.assertEqual(
            next(c for k, v, c in s.variants(links) if k == s.PRIMARY), [q, f]
        )
        self.assertEqual(s.exact(["x", "x", "y"], ["x", "y"]), {(2, 1)})

    def check_receipt(self, name, n):
        plan = HERE / (name + "-plan.json")
        pin = trial.b.read(plan)
        report = trial.b.read(HERE / "results" / (name + ".json"))
        self.assertEqual(pin["lock"], LOCK)
        self.assertEqual(pin["dataset"], trial.b.read(HERE / (name + "-design.json")))
        self.assertEqual(report["receipt"]["plan"], digest(plan))
        for source, sha in pin["helpers"].items():
            self.assertEqual(digest(HERE / source), sha)
        self.assertEqual(len(report["receipt"]["blocks"]), n)
        self.assertEqual(report["gates"], s.gates(report["results"], n))
        self.assertLess(
            max(report["elapsed"]) + report["receipt"]["setup"], pin["case_seconds"]
        )
        calls = []
        for view, blocks in report["blocks"].items():
            self.assertEqual(len(blocks), n)
            summary = report["results"][view]
            self.assertEqual(s.summarize(blocks), summary)
            for block in blocks:
                calls.extend(block["calls"])
                review = block["review"]
                self.assertEqual(review["accepted"], 0)
                self.assertEqual(review["reviewed"], min(5, review["proposed"]))
                self.assertLessEqual(review["true_reviewed"], review["true"])
                a, b = (block["methods"][k] for k in (s.SOLO, s.PRIMARY))
                self.assertEqual(b["correct"] - a["correct"], review["true"])
                self.assertEqual(b["accepted"] - a["accepted"], review["proposed"])
            for k, info in summary["methods"].items():
                self.assertEqual(info["accepted"], info["correct"] + info["wrong"])
                self.assertEqual(info["loss"], 10 * info["wrong"] + info["missed"])
                if info["max_steps"] is not None:
                    self.assertLessEqual(info["max_steps"], 64)
                if view == "disjoint":
                    self.assertEqual(info["correct"] + info["available"], 0)
                if k != s.PRIMARY:
                    self.assertEqual(
                        summary["changes"][k]["saved"],
                        info["loss"] - summary["methods"][s.PRIMARY]["loss"],
                    )
        self.assertEqual(len(calls), n * 8)
        self.assertEqual(sum(r["cold"] for r in calls), pin["jobs"])
        self.assertEqual(Counter(r["controls"] for r in calls), {1: n * 4, 2: n * 4})
        return report

    def test_short(self):
        self.check_receipt("history", 12)

    def test_long(self):
        report = self.check_receipt("history-long", 11)
        for row in report["question_fragments"].values():
            self.assertLessEqual(row["maximum"], 16)
            self.assertGreater(row["pieces"], row["lines"])

    def test_ledger_separates_composition_and_raw_links(self):
        from additional_records import subject_alignment

        for name, n in (("history", 401), ("history-long", 246)):
            rows = list(subject_alignment(name))
            self.assertEqual(len(rows), 40)
            self.assertEqual(
                Counter(r.scope.channel for r in rows),
                {"analyze": 8, "reference": 10, "joint": 22},
            )
            self.assertTrue(all(r.cases == n for r in rows))
            for r in rows:
                self.assertEqual(
                    "not_mcp" in r.blockers(), r.scope.channel != "analyze"
                )
                if r.configuration.endswith(".rescue"):
                    self.assertEqual(r.scope.channel, "joint")
                if r.scope.split == "diagnostic":
                    self.assertEqual(r.decisions.correct, 0)
                self.assertTrue(r.blockers())
