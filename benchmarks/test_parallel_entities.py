"""Synthetic tests for the pinned parallel public benchmark. No public text."""

import unittest

from benchmarks import parallel_entities as e
from benchmarks import parallel_routes as routes
from benchmarks import parallel_search as search

EXAMPLE = """# sent_id = ex-1
# text = “João” foi a Porto Novo.
1	“	O	-	-
2	João	B-PER	-	-
3	”	O	-	-
4	foi	O	-	-
5	a	O	-	-
6	Porto	B-LOC	-	-
7	Novo	I-LOC	-	-
8	.	O	-	-"""


class ParallelEntityReferences(unittest.TestCase):
    def test_vote_uses_only_typed_model_mentions_from_the_shortlist(self):
        order = ["left", "right"]
        row = search.mentions("Amélia", [(0, 6, "PER")])
        self.assertEqual(row, {("PER", "amelia")})
        inventory = {"left": {("LOC", "amelia")}, "right": set(), "outside": row}
        self.assertEqual(search.named_vote(order, row, inventory), (order, False))
        inventory["right"] = row
        self.assertEqual(
            search.named_vote(order, row, inventory), (["right", "left"], True)
        )
        with self.assertRaises(ValueError):
            search.mentions("Amélia", [(0, 7, "PER")])

    def test_parallel_request_separates_spaces_and_excludes_source_language(self):
        row = {"text": "station", "metadata": {"language": "en"}}
        queries = {k: {"q": {"processing": k}} for k in routes.TABLES}
        out = search.request("dual", "q", {"q": row}, queries)
        self.assertEqual(out["fusion"], "independent_rankings")
        for item in out["searches"]:
            self.assertEqual(
                item["search"]["filters"], {"metadata": {"language": "pt"}}
            )
            self.assertEqual(item["search"]["vector"]["processing"], item["id"])
        self.assertNotIn("query", out)
        with self.assertRaises(ValueError):
            search.summary([])

    def test_punctuation_and_unicode_offsets(self):
        uid, text, gold = e.decode(EXAMPLE)
        self.assertEqual(uid, "ex-1")
        self.assertEqual(gold, {(1, 5, "PER"), (13, 23, "LOC")})
        self.assertEqual(text[13:23], "Porto Novo")
        for changed in (
            EXAMPLE.replace("B-PER", "I-PER"),
            EXAMPLE.replace("I-LOC", "I-ORG"),
            EXAMPLE.replace("João", "Joao", 1),
            EXAMPLE.replace("B-PER", "G-PER"),
            EXAMPLE.removesuffix("8\t.\tO\t-\t-"),
        ):
            with self.assertRaises(ValueError):
                e.decode(changed)

    def test_boundary_and_type_metrics_include_empty_examples(self):
        _, _, gold = e.decode(EXAMPLE)
        corpus = {"x": {"gold": gold}, "y": {"gold": set()}}
        found = {"x": {(1, 5, "LOC"), (13, 23, "LOC")}, "y": {(1, 2, "PER")}}
        score = e.metrics(found, corpus)
        self.assertEqual(score["typed"]["matches"], 1)
        self.assertEqual(score["typed"]["predicted"], 3)
        self.assertEqual(score["boundaries"]["matches"], 2)
        self.assertEqual(score["false_positives_on_negatives"], 1)
        with self.assertRaises(ValueError):
            e.metrics({"x": gold}, corpus)

    def test_routing_key_contains_no_relations_or_annotation(self):
        row = {"text": "Évora", "start": 12, "gold": {(0, 5, "LOC")}}
        a = routes.source_items({"pt": {"sample": row}})
        b = routes.source_items({"pt": {"different": {**row, "gold": set()}}})
        self.assertEqual(a, b)
        self.assertNotEqual(a[0]["id"], routes.identity("en", row["text"]))
        self.assertNotIn("gold", a[0])
        with self.assertRaises(ValueError):
            routes.source_items({"pt": {"a": row, "b": row}})
