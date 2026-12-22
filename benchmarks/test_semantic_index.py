"""Private search tests with hand-constructed embeddings and no external source."""

import tempfile
import unittest
from pathlib import Path

from check import HERE, digest
from squad_context import read
from title_rank import ARMS, PLAN, TEAM, checked, evaluate, plan

from examples.semantic_index import SemanticIndex, combine


def batch(vectors, role="passage", identity="one"):
    return {
        "role": role,
        "dimension": 2,
        "representation_id": identity,
        "vectors": vectors,
    }


class SemanticIndexTest(unittest.TestCase):
    def setUp(self):
        self.rows = [batch([[1, 0], [0, 1]]), batch([[1, 0], [-1, 0]])]
        self.index = SemanticIndex(self.rows, size=4)
        self.query = batch([[1, 0], [0, 1]], "query")

    def test_offsets_ties_and_private_copy(self):
        self.rows[0]["vectors"][0][0] = -1
        self.assertEqual(self.index.search(self.query, limit=2), [[0, 2], [1, 0]])
        self.assertEqual(self.index.search(self.query), [[0, 2, 1, 3], [1, 0, 2, 3]])

    def test_mixed_models_or_roles(self):
        for key, value in (
            ("role", "passage"),
            ("representation_id", "two"),
            ("representation_id", " "),
        ):
            with self.assertRaises(ValueError):
                self.index.search({**self.query, key: value})
        for row in (self.query, batch([[0, 1]], identity="two")):
            with self.assertRaises(ValueError):
                SemanticIndex([*self.rows, row], size=4 + len(row["vectors"]))

    def test_partial_or_malformed(self):
        for size in (3, 5, True, -1):
            with self.assertRaises(ValueError):
                SemanticIndex(self.rows, size=size)
        for v in (
            [],
            [[0, 0]],
            [[True, 0]],
            [[1, 1]],
            [[0]],
            [[1, "0"]],
            [[0, float("nan")]],
            [[0, float("inf")]],
            [[1, 0]] * 17,
        ):
            with self.assertRaises(ValueError):
                SemanticIndex([batch(v)], size=len(v) or 1)
        for k in (0, -1, True, 17):
            with self.assertRaises(ValueError):
                self.index.search(self.query, limit=k)

    def test_fusion_is_positional_and_stable(self):
        self.assertEqual(combine({"a": [10, 2], "b": [2, 10]}, size=14), [2, 10])
        self.assertEqual(combine({"a": [5, 8], "b": [7, 8]}, size=9, limit=1), [8])
        self.assertEqual(combine({"a": [], "b": [3, 1]}, size=4), [3, 1])
        self.assertEqual(combine({"a": []}, size=4), [])

    def test_no_out_of_bounds_or_double_votes(self):
        for votes in (
            {"a": [True]},
            {"a": [-1]},
            {"a": [1, 1]},
            {"a": [4]},
            {"": [0]},
            {},
        ):
            with self.assertRaises(ValueError):
                combine(votes, size=4)

    def test_hits_are_per_query_with_paired_direction(self):
        labels = {"q1": {"a", "b"}, "q2": {"b"}, "q3": {"c"}}
        ranks = {k: {m: [] for m in ARMS} for k in labels}
        ranks["q1"]["bm25"] = ["a", "b"]
        ranks["q2"][TEAM] = ["b"]
        ranks["q3"][TEAM] = ["x"] * 8 + ["c"]
        out = evaluate(ranks, labels)
        self.assertEqual(out["units"], 2)
        eight = out["cuts"]["8"]
        self.assertEqual(eight["hits"]["bm25"], 1)
        self.assertEqual(eight["team_only"], 1)
        self.assertEqual(eight["lost_by_team"], 1)
        self.assertEqual(eight["versus"]["bm25"]["worse"], 1)
        self.assertEqual(eight["versus"]["e5-small"]["delta"], 1 / 3)
        self.assertEqual(out["cuts"]["16"]["hits"][TEAM], 2)
        self.assertFalse(out["replication_signal"])

    def test_altered_batch_rejected_before_decode(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "batch.json"
            path.write_text("{}")
            expected = digest(path)
            self.assertEqual(checked(path, expected), {})
            path.write_text("[]")
            with self.assertRaisesRegex(ValueError, "Batch"):
                checked(path, expected)

    def test_plans_are_frozen(self):
        self.assertEqual(read(PLAN), plan())
        pin = read(HERE / "title-vectors-plan.json")
        for name, checksum in pin["helpers"].items():
            self.assertEqual(digest(HERE / name), checksum)
        self.assertEqual(pin["sizes"], {"query": 699, "passage": 22998})

    def test_diagnostic_rankings_are_not_automatic_decisions(self):
        from unittest.mock import patch

        from additional_records import RESULTS, title_indexes

        facts = read(HERE / "title-vectors-plan.json")
        costs = {}
        for name, revision in facts["models"].items():
            costs[name] = {"representation": "fixture@" + revision + ":test"}
            for role, count in (("passage", 1438), ("query", 44)):
                costs[name][role] = {
                    "loads": count,
                    "all_calls": count + 6,
                    "peak_kib": 100,
                    "p50": 1,
                    "p95": 2,
                    "max": 3,
                    "seconds": count,
                    "all_seconds": count + 6,
                }
        pair = {
            "n": 699,
            "units": 500,
            "improved": 0,
            "worse": 0,
            "unchanged": 699,
            "delta": 0,
            "interval": [0, 0],
        }

        def block(cut):
            return {
                "hits": dict.fromkeys(ARMS, 1),
                "any_single": 1,
                "exclusive": dict.fromkeys(ARMS[TEAM], 0),
                "team_only": 0,
                "lost_by_team": 0,
                "versus": {k: dict(pair) for k in ARMS if k != TEAM and cut == 8},
            }

        data = {
            "plan": digest(PLAN),
            "promotion": False,
            "queries": 699,
            "units": 500,
            "positives": 730,
            "stats": {
                "build_seconds": 300,
                "first": {"loads": 7},
                "steady": {"loads": 2957},
                "by_model": costs,
            },
            "rank_seconds": 10,
            "cuts": {str(c): block(c) for c in (1, 8, 16)},
            "replication_signal": False,
        }
        path = RESULTS / "title-index.json"
        with (
            patch(
                "additional_records.read",
                side_effect=lambda p: data if p == path else read(p),
            ),
            patch(
                "additional_records.digest",
                side_effect=lambda p: "1" * 64 if p == path else digest(p),
            ),
        ):
            rows = list(title_indexes())
            self.assertEqual(len(rows), 7)
            self.assertTrue(all(r.decisions is None and r.blockers() for r in rows))
            self.assertEqual(sum(r.scope.channel == "joint" for r in rows), 6)
            data["cuts"]["8"]["versus"]["bm25"]["worse"] = 1
            with self.assertRaises(ValueError):
                list(title_indexes())

    def test_reserved_places_survive_consensus_and_deduplication(self):
        from examples.reserved_search import reserve

        votes = {
            "a": [0, 1, 6, 7, 8, 9],
            "b": [2, 3, 6, 7, 8, 9],
            "c": [4, 5, 6, 7, 8, 9],
        }
        self.assertEqual(reserve(votes, size=10), [6, 7, 0, 2, 4, 1, 3, 5])
        self.assertEqual(
            reserve({"a": [], "b": [3, 1], "c": [3, 0]}, size=4), [3, 0, 1]
        )
        self.assertEqual(reserve(votes, size=10, limit=1), [6])
        with self.assertRaises(ValueError):
            reserve({"a": [1, 1]}, size=10)

    def test_shortlist_loss_receipt(self):
        from additional_records import RESULTS, title_indexes
        from title_losses import PLAN as loss_plan
        from title_losses import pin

        self.assertEqual(read(loss_plan), pin())
        original = read(RESULTS / "title-index.json")
        probe = read(RESULTS / "title-losses.json")
        self.assertEqual(len(list(title_indexes())), 7)
        self.assertEqual(probe["plan"], digest(loss_plan))
        self.assertFalse(probe["promotion"])
        for group in probe["losses"].values():
            self.assertEqual(sum(group.values()), original["cuts"]["8"]["lost_by_team"])
        for name, pair in probe["versus"].items():
            baseline = original["cuts"]["8"]["hits"][name]
            self.assertEqual(
                probe["protected_hits"] - baseline, pair["improved"] - pair["worse"]
            )
        for mode in ("live", "replay"):
            receipt = read(RESULTS / f"vector-{mode}.json")
            self.assertEqual(receipt["adapter"], digest(HERE / "vector_check.py"))
            self.assertEqual(
                receipt["wheel"],
                read(RESULTS / "offline-vectorcheck.json")["installation"]["candidate"][
                    "wheel"
                ],
            )
        self.assertEqual(receipt["build"], original["vectors"])
        self.assertEqual(receipt["batches"], 2964)
