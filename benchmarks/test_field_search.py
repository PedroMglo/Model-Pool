"""Cross-check the sparse two-field example without external documents."""

import unittest

from check import HERE, digest
from squad_context import read

from examples.field_search import FieldSearch, matches
from examples.passage_index import PassageIndex


class FieldSearchTest(unittest.TestCase):
    def setUp(self):
        self.titles = ["blue sea", "red kite", "blue sea", "kite", "sky blue"]

    def test_sparse_index_matches_original_dense_search(self):
        for expand in (True, False):
            dense = PassageIndex(self.titles, expand=expand)
            sparse = FieldSearch(self.titles, expand=expand)
            for q in (
                "blue sea",
                "blue",
                "RED kite kite",
                "kites",
                "nothing",
                "blue kite",
            ):
                self.assertEqual(
                    matches(sparse.title, q),
                    {i: v for i, v in enumerate(dense.words.scores(q)) if v},
                )
                for k in (1, 2, 8, 16):
                    self.assertEqual(
                        sparse.search(q, limit=k), dense.search(q, limit=k)
                    )

    def test_eligible_body_only_match_and_stable_tie(self):
        index = FieldSearch(self.titles, ["", "sea", "sea", "", "zeppelin"])
        self.assertEqual(index.search("zeppelin"), [4])
        self.assertEqual(index.search("sea"), [2, 0, 1])
        self.assertEqual(index.search("missing"), [])
        self.assertEqual(FieldSearch(self.titles, [""] * 5).search("sea"), [0, 2])

    def test_validation(self):
        for titles, bodies in (([], None), ([""], ["x"]), (["a"], []), (["a"], [None])):
            with self.assertRaises(ValueError):
                FieldSearch(titles, bodies)
        index = FieldSearch(self.titles)
        for q, k in (("x", True), ("x", 0), ("x", 17), (" ", 1)):
            with self.assertRaises(ValueError):
                index.search(q, limit=k)

    def test_receipt_identity(self):
        pin = read(HERE / "cqa-fields-plan.json")
        self.assertEqual(pin["prior"], digest(HERE / "results/cqa.json"))
        for name, checksum in pin["helpers"].items():
            self.assertEqual(digest(HERE / name), checksum)
        report = read(HERE / "results/cqa.json")
        self.assertEqual(report["parity"], 1570)
        self.assertEqual(
            report["groups"]["present"]["n"] + report["groups"]["absent"]["n"], 1570
        )
        self.assertEqual(report["methods"]["local"]["correct"], 158)
        self.assertFalse(report["promotion"])
