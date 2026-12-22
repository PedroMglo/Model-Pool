"""Provider-independent checks at the worker output boundary."""

import unittest

from model_pool_mcp.contracts import Inputs, PoolError
from model_pool_mcp.graph import validate


def vector(dimension):
    return [0.6, -0.8] + [0.0] * (dimension - 2)


def text_batch(dimension, role="query"):
    return {
        "dimension": dimension,
        "role": role,
        "pooling": "masked_mean_l2",
        "vectors": [vector(dimension)],
    }


class EmbeddingValidationTest(unittest.TestCase):
    def setUp(self):
        self.query = Inputs(texts=["test"], embedding_role="query")

    def rejected(self, cap, result, data):
        with self.assertRaises(PoolError) as error:
            validate(cap, result, data)
        self.assertEqual(error.exception.code, "invalid_output")

    def test_text_and_code_contracts(self):
        for cap, d in (("embed", 384), ("embed_code", 768)):
            row = text_batch(d)
            validate(cap, row, self.query)
            for patch in (
                {"dimension": 0, "vectors": [[]]},
                {"dimension": float(d)},
                {"dimension": 2, "vectors": [[1, 0]]},
                {"pooling": "other"},
                {"role": "passage"},
                {"vectors": [vector(d), vector(d)]},
                {"vectors": [vector(d - 1)]},
                {"vectors": [[0] * d]},
                {"vectors": [[1] * d]},
                {"vectors": ["a" * d]},
            ):
                self.rejected(cap, {**row, **patch}, self.query)

    def test_one_invalid_passage_fails_whole_batch(self):
        passages = Inputs(texts=["alpha", "beta"], embedding_role="passage")
        row = text_batch(384, "passage")
        row["vectors"].append(vector(384))
        validate("embed", row, passages)
        for x in (False, None, "0", float("nan"), float("inf"), 10**400):
            row["vectors"][-1][-1] = x
            self.rejected("embed", row, passages)

    def test_image_similarity_only_when_queried(self):
        data = Inputs(query="a tree")
        row = {"dimension": 512, "vector": vector(512), "similarity": -0.42}
        validate("embed_image", row, data)
        validate("embed_image", {**row, "similarity": None}, Inputs())
        self.rejected("embed_image", row, Inputs())
        for score in (None, True, 1.1, -1.1, float("nan")):
            self.rejected("embed_image", {**row, "similarity": score}, data)

    def test_image_vector_is_normalized_and_complete(self):
        row = {"dimension": 512, "vector": vector(512), "similarity": None}
        for v in ([0] * 512, vector(511), [float("nan")] * 512, [True] + [0] * 511):
            self.rejected("embed_image", {**row, "vector": v}, Inputs())
        self.rejected("embed_image", {**row, "dimension": 1, "vector": [1]}, Inputs())
