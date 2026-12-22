"""Audit disordered lists, absent implementations and fixed review costs."""

import asyncio
import itertools
import unittest
from unittest.mock import AsyncMock

import orphan_inventory as inventory
import orphan_records as records
import orphan_score as score

from examples import orphan_links as consumer

FUTURE = float("inf")


class OrphanHelp(unittest.TestCase):
    def test_scoped_text(self):
        source = """
@never_execute
def increment(value):
    '''Add exactly one unit to the given integer.'''
    # secret comment
    return value+1

class Demo:
    def hidden(self):
        '''This hidden method mentions its own identifier.'''
        return 2
"""
        (reason, (query, code)), (other, none) = list(inventory.extract(source))
        self.assertEqual((reason, other, none), ("candidate", "query", None))
        self.assertNotIn(query, code)
        self.assertIn("return value + 1", code)
        self.assertNotIn("never_execute", code)
        self.assertNotIn("secret", code)

    def test_mixed_and_partial_vectors(self):
        for fault in ("wrong_space", "partial"):

            async def send(cap, inputs, fault=fault):
                second = inputs["embedding_role"] == "passage"
                return {
                    "role": inputs["embedding_role"],
                    "dimension": 2,
                    "vectors": [[1, 0]] * (1 if second and fault == "partial" else 2),
                    "representation_id": "y"
                    if second and fault == "wrong_space"
                    else "x",
                }

            with self.assertRaises(ValueError):
                asyncio.run(
                    consumer.similarities(send, "embed", ["a", "b"], ["c", "d"])
                )

    def test_no_call_on_ambiguous_source(self):
        for data in (["x", "x"], ["x", " "], "xy", ["x"] * 129):
            send = AsyncMock()
            with self.assertRaises(ValueError):
                asyncio.run(consumer.similarities(send, "embed_code", ["a", "b"], data))
            send.assert_not_awaited()

    def test_permutation_and_missing(self):
        first = [[0, 0, 9], [0, 9, 0], [9, 0, 0], [0, 0, 0]]
        other = [[0, 0, 8], [8, 0, 0], [0, 8, 0], [0, 0, 0]]
        combined = consumer.reconcile(first, other, FUTURE)
        self.assertEqual(
            combined, {"links": {0: 2}, "review": [1, 2, 3], "conflicts": [1, 2]}
        )
        self.assertEqual(consumer.proposals([[1, 1], [1, 1]], FUTURE), {})
        with self.assertRaises(TimeoutError):
            consumer.proposals(first, 0)
        with self.assertRaises(ValueError):
            consumer.reconcile(first, other[:-1], FUTURE)
        with self.assertRaises(ValueError):
            consumer.proposals([[0, 1], [float("nan"), 1]], FUTURE)

    def test_global_check_by_exhaustive_search(self):
        for scores in (
            [[9, 8, 0], [9, 2, 1], [2, 5, 8]],
            [[2, 2, 0], [8, 7, 0], [0, 0, 1]],
            [[2, 1, 0], [1, 2, 1], [2, 1, 2]],
        ):
            gains = [
                [max(round(x * 1_000_000), 0) for x in row]
                for row in consumer.standard(scores).tolist()
            ]
            plans = {
                p: sum(row[j] for row, j in zip(gains, p, strict=True))
                for p in itertools.permutations(range(3))
            }
            winners = [p for p, v in plans.items() if v == max(plans.values())]
            expected = {}
            for i, j in enumerate(winners[0]):
                if all(p[i] == j for p in winners) and gains[i][j] > max(
                    [0]
                    + [gains[i][k] for k in range(3) if k != j]
                    + [gains[k][j] for k in range(3) if k != i]
                ):
                    expected[i] = j
            self.assertEqual(consumer.proposals(scores, FUTURE), expected)

    def test_missing_is_not_a_free_hit(self):
        data = score.evaluate([1, 0, 2], [0, 2], [(0, 1), (1, 0)])
        self.assertEqual(
            (data[3]["utility"], data[3]["wrong_on_missing"], data[3]["review"]),
            (-9, 1, 1),
        )
        self.assertIsNone(
            score.totals([score.evaluate([1, 0], [0], [])[3]])["precision"]
        )
        for bad in ([(0, 1), (1, 1)], [(0, 0), (0, 1)], [(0, True)], [(1, 2)]):
            with self.assertRaises(ValueError):
                score.evaluate([1, 0], [0, 1], bad)
        self.assertIsNone(score.sign_test([0, 0])["p"])
        self.assertEqual(score.sign_test([1] * 6)["p"], 1 / 32)

    def test_full_scope(self):
        rows = list(records.records())
        self.assertEqual(len(rows), 48)
        self.assertEqual(sum(r.scope.channel == "joint" for r in rows), 36)
        self.assertEqual(len({r.scope.partition for r in rows}), 12)
        for row in rows:
            self.assertEqual(row.cases, 48)
            self.assertIn("not_mcp", row.blockers())
            self.assertTrue(-10 <= row.score <= 1)

    def test_counts_and_credits(self):
        for mutate in (
            lambda r: r["quality"]["consensus"].update(correct=49),
            lambda r: r["quality"]["average"].update(utility=100),
            lambda r: r["runs"]["embed"]["encoders"]["embed"].update(calls=5),
            lambda r: r["runs"]["consensus"]["encoders"]["embed_code"].update(
                matrix="other"
            ),
            lambda r: r["against"]["embed"].update(gained=1),
            lambda r: r.update(conflicts=-1),
        ):
            data = records.read(records.REPORT)
            mutate(data["tracks"]["missing"]["groups"]["pandas"])
            with self.assertRaises(ValueError):
                records.audit(data, records.read(records.PLAN))


class LocalHelpReview(unittest.TestCase):
    def run_review(self, *, mismatch=False, same=False, conflict=False):
        from examples.help_repair import review

        class Pool:
            async def call(self, kind, *, request):
                (cap,) = request["capabilities"]
                role = request["inputs"]["embedding_role"]
                results = [[1, 0], [0, 1]]
                if role == "passage" and (cap == "embed" or not conflict):
                    results.reverse()
                if kind == "preview":
                    return {
                        "status": "preview",
                        "planning": {"steps": [cap]},
                        "execution": {
                            "models_loaded": 0,
                            "generative_calls": 0,
                            "steps": [],
                        },
                    }
                return {
                    "status": "ok",
                    "execution": {
                        "steps": [cap],
                        "models_loaded": 1,
                        "generative_calls": 0,
                        "steps_used": 1,
                    },
                    "result": {
                        "role": role,
                        "representation_id": "one" if same else cap,
                        "dimension": 2,
                        "vectors": results,
                    },
                    "result_evidence": {cap: ["other" if mismatch else "e0"]},
                    "evidence": [{"id": "e0", "capability": cap}],
                }

        return asyncio.run(review(Pool(), ["a", "b"], ["c", "d"]))

    def test_trace_and_review_only(self):
        result = self.run_review()
        self.assertEqual(result["status"], "review")
        self.assertEqual([x["snippet"] for x in result["proposals"]], [1, 0])
        self.assertEqual([r["call"] for r in result["trace"]], list(range(4)))
        self.assertEqual(result["unresolved"], [])

    def test_fail_closed(self):
        for fault in ("mismatch", "same"):
            with self.assertRaises(ValueError):
                self.run_review(**{fault: True})
        out = self.run_review(conflict=True)
        self.assertEqual(out["status"], "abstain")
        self.assertEqual(out["proposals"], [])
        self.assertEqual(out["conflicts"], [0, 1])
        self.assertEqual(out["unresolved"], [0, 1])
        self.assertEqual(out["unlinked_snippets"], [0, 1])
