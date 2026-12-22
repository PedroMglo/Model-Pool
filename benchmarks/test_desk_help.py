"""Prevent incomplete catalogues or correlated votes from passing as evidence."""

import unittest

from desk_help_records import PLAN, SOURCE, audit, read, records
from desk_help_score import A, decision, resolve

from examples.help_search import HelpSearch


class HelpConsumer(unittest.TestCase):
    def test_only_selected_text_crosses_boundary(self):
        viewer = HelpSearch(
            {"private-key": "Sound on the desktop", "other": "Keyboard"}
        )
        req = viewer.request("Sound", (1,), "en", {})
        self.assertEqual(req["inputs"]["passages"], ["Sound on the desktop"])
        self.assertNotIn("private-key", str(req))
        for bad in [(), (0, 0), (-1,), (2,), (False,)]:
            with self.assertRaises(ValueError):
                viewer.request("Sound", bad, "en", {})

    def test_local_mapping_requires_exact_excerpt_and_position(self):
        viewer = HelpSearch({"a": "One", "b": "Two"})
        result = {
            "tied_first": [0],
            "ranking": [{"index": 0, "text": "Two"}],
            "support": {"lexical_limit": 1, "decision": "bm25"},
        }
        reply = {"status": "ok", "result": result}
        self.assertEqual(viewer.resolve((1, 0), reply), "b")
        with self.assertRaises(ValueError):
            viewer.resolve((0, 1), reply)
        result["tied_first"] = [0, 1]
        with self.assertRaises(ValueError):
            viewer.resolve((1, 0), reply)
        self.assertIsNone(
            viewer.resolve(
                (0,), {"status": "abstain", "error": {"code": "insufficient_evidence"}}
            )
        )

    def test_repeated_vote_is_not_independent(self):
        # BM25 and fusion both prefer the first excerpt, E5 prefers the third.
        votes = [
            {"bm25": i + 1, A: rank} for i, rank in enumerate([2, 3, 1, 4, 5, 6, 7, 8])
        ]
        replies = {
            "native": {
                "loads": 0,
                "top": [0],
                "votes": [{"bm25": i + 1} for i in range(8)],
            },
            "fusion": {"loads": 1, "top": [0], "votes": votes},
            "separate": {"loads": 1, "top": None, "decision": "abstain"},
        }
        choices = resolve(replies)
        self.assertEqual(choices["reuse"], 0)
        self.assertEqual(choices["e5"], 2)
        self.assertIsNone(choices["separate"])
        replies["separate"].update(top=0, decision="bm25")
        with self.assertRaises(ValueError):
            resolve(replies)

    def test_missing_page_and_failed_shortlist_are_distinct(self):
        self.assertEqual(decision(None, None, False), ("withheld", 0))
        self.assertEqual(decision(None, None, True), ("withheld", 1))
        self.assertEqual(decision(0, None, False), ("wrong", 10))
        self.assertEqual(decision(0, 0, True), ("correct", 0))

    def test_records_preserve_composite_scope(self):
        rows = list(records())
        self.assertEqual(len({r.key for r in rows}), 24)
        self.assertEqual({r.scope.channel for r in rows}, {"joint", "reference"})
        self.assertEqual(sum(r.resources is not None for r in rows), 8)
        self.assertTrue(all(r.blockers() for r in rows))

    def test_reject_incomplete_or_relabelled_trials(self):
        for path, key in [
            (["events"], "worker"),
            (["results", "pt", "combined_loss"], "separate"),
            (["results", "en", "removed"], "shortlist_hits"),
            (["results", "en", "present", "methods", "fusion", "cost"], "loads"),
            (["results", "pt", "removed", "methods", "native"], "loss"),
            (["results", "pt", "paired_savings", "e5"], "delta"),
        ]:
            data = read(SOURCE)
            obj = data
            for field in path:
                obj = obj[field]
            obj[key] += 1
            with self.assertRaises(ValueError):
                audit(read(PLAN), data)
        data = read(SOURCE)
        data["results"]["en"]["blockers"] = []
        with self.assertRaises(ValueError):
            audit(read(PLAN), data)
