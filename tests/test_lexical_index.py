"""Parity of the reusable index with the direct lexical scorer."""

import unittest
from importlib.util import find_spec

from model_pool_mcp.lexical_index import LexicalIndex, terms
from model_pool_mcp.retrieval import lexical


@unittest.skipUnless(find_spec("numpy"), "optional index")
class Index(unittest.TestCase):
    def test_scoring_and_pruning(self):
        docs = ["x_123 x 123!", "X x x y", "a,b,c", " ", "válido — Não", "123", "x"]
        queries = ["123 x x", "X", "VÁLIDO Não", "absent", ""]
        vocab = {t for q in queries for t in terms(q)}
        for index in (LexicalIndex(docs), LexicalIndex(iter(docs), vocab)):
            for q in queries:
                actual = index.scores(q)
                expected = lexical(q, docs)
                for a, b in zip(actual, expected, strict=True):
                    self.assertAlmostEqual(a, b, places=12)
                for limit in range(1, len(docs) + 2):
                    self.assertEqual(
                        index.top(actual, limit),
                        sorted(range(len(docs)), key=lambda i: -expected[i])[:limit],
                    )

    def test_ties_and_cancellation(self):
        def stop():
            raise TimeoutError

        with self.assertRaises(TimeoutError):
            LexicalIndex(["abc"], check=stop)
        with self.assertRaises(ValueError):
            LexicalIndex([])
        idx = LexicalIndex(["", "a", "a", "", "a"])
        with self.assertRaises(TimeoutError):
            idx.scores("a", check=stop)
        self.assertEqual(idx.top(idx.scores("a"), 2), [1, 2])
        self.assertEqual(idx.top(idx.scores(""), 2), [0, 1])
