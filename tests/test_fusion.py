import unittest

from model_pool_mcp.contracts import PoolError
from model_pool_mcp.search import fuse_rankings


class Fusion(unittest.TestCase):
    def test_combine_by_id_only(self):
        rankings = {"encoder_a": ["a", "z"], "encoder_b": ["b", "z"]}
        rows = fuse_rankings(rankings)
        self.assertEqual([r["id"] for r in rows], ["z", "a", "b"])
        self.assertEqual(rows[0]["ranks"], {"encoder_a": 2, "encoder_b": 2})
        self.assertEqual(rows, fuse_rankings(dict(reversed(list(rankings.items())))))

    def test_reject_duplicate_and_unobserved(self):
        for ranking in ([], ["z", "z"], [[1, 2, 3]]):
            with self.assertRaises(PoolError):
                fuse_rankings({"one": ranking, "two": ["a"]})
