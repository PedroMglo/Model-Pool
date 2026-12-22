"""Cross-check the diagnostic index and confirmation experiment without data."""

import unittest

from additional_records import HERE, LOCK, RESULTS, digest, global_retrieval, read
from global_trial import choices
from passage_trial import A, B
from question_history import distinct

from examples.passage_index import PassageIndex
from model_pool_mcp.retrieval import lexical


class IndexTests(unittest.TestCase):
    def test_exact_parity(self):
        pool = [
            "Água de Lisboa",
            "Água de Braga",
            "Área de Lisboa",
            "Lisboa?",
            "quatro quatro quatro",
        ]
        index = PassageIndex(pool)
        for q in [
            "ÁGUA",
            "Lisboa e Braga",
            "quatro quatro",
            "braga, água",
            "...",
            "abc",
            "área_de Lisboa",
        ]:
            expected = lexical(q, pool)
            self.assertEqual(index.words.scores(q), expected)
            self.assertEqual(
                index.search(q),
                sorted(
                    (i for i, v in enumerate(expected) if v), key=lambda i: -expected[i]
                ),
            )

    def test_expansion(self):
        pool = ["Porto e Lisboa", "Lisboa e Porto", "universidade"]
        index = PassageIndex(pool, expand=True)
        self.assertEqual(index.search("Lisboa e Porto", limit=1), [1])
        self.assertEqual(index.search("universidades"), [2])
        self.assertEqual(index.search("zero"), [])
        self.assertEqual(PassageIndex(pool).search("universidades"), [])

    def test_limits(self):
        for invalid in [[], [" "], "linha", [True]]:
            with self.assertRaises(ValueError):
                PassageIndex(invalid)
        index = PassageIndex(["um"])
        for limit in [True, 0, 17, 1.5]:
            with self.assertRaises(ValueError):
                index.search("um", limit=limit)
        with self.assertRaises(ValueError):
            index.search(" ")

    def test_history_uses_id_and_normalized_text(self):
        rows = list(
            distinct(
                [
                    ("old", {"a": "Nome A"}),
                    (
                        "new",
                        {
                            "a": "different",
                            "b": " NOME\n a ",
                            "d": "igual",
                            "c": "Igual ",
                        },
                    ),
                ]
            )
        )
        self.assertEqual(rows[1][1], {"c"})
        for key in ("prior_id", "prior_text", "within_text", "fresh"):
            self.assertEqual(rows[1][2][key], 1)

    def test_global_confirmation(self):
        obs = {"votes": [{A: 2, B: 2, "bm25": 1}, {A: 1, B: 1, "bm25": 2}], "top": [1]}
        self.assertIsNone(choices(obs, None)["confirmed"])
        self.assertIsNone(choices(obs, 0)["confirmed"])
        self.assertEqual(choices(obs, 1)["confirmed"], 1)
        self.assertIsNone(choices(obs, 1)["both"])
        obs["votes"] = [{A: 1, "bm25": 1}, {A: 2, "bm25": 2}]
        obs["top"] = [0]
        self.assertEqual(choices(obs, 0)["both"], 0)

    def test_index_integrity(self):
        plan = read(HERE / "index-plan.json")
        data = read(RESULTS / "index-trial.json")
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(data["plan"], digest(HERE / "index-plan.json"))
        installed = read(RESULTS / "delivery-supportlimit.json")["contents"]
        for k, v in plan["files"].items():
            if k.startswith("src/"):
                self.assertEqual(v, installed[k.removeprefix("src/")])
            else:
                self.assertEqual(v, digest(HERE.parent / k))
        self.assertFalse(data["promotion"])
        self.assertFalse(data["passed"])
        for name, n in (("squad", 768), ("support", 48), ("faquad", 63)):
            group = data["groups"][name]
            for arm, cost in group["costs"].items():
                self.assertLessEqual(cost["peak"], plan["max_mib"] * 1024)
                self.assertLessEqual(
                    cost["build"] + cost["search"], plan["max_seconds"]
                )
                hits = [group["results"][k]["hits"][arm] for k in ("1", "8", "16")]
                self.assertEqual(hits, sorted(hits))
            for result in group["results"].values():
                diff = result["hits"]["expanded"] - result["hits"]["words"]
                gain = result["paired"]
                self.assertEqual(gain["n"], n)
                self.assertEqual(diff, gain["improved"] - gain["worse"])
                self.assertEqual(diff / n, gain["delta"])

    def test_joint_results(self):
        data = read(RESULTS / "global.json")
        history = read(RESULTS / "question-history.json")
        for group, n in (("support", 47), ("index", 764), ("global", 95)):
            self.assertEqual(history["history"][group]["fresh"], n)
        for part in ("all", "fresh"):
            r = data[part]
            candidate = r["methods"]["expanded.confirmed"]
            control = r["methods"]["words.preferred_lexical"]
            self.assertEqual(
                r["checks"],
                {
                    "precision": candidate["precision"] >= 0.98,
                    "coverage": candidate["coverage"] > control["coverage"],
                    "loss": r["gain"]["interval"][0] > 0,
                },
            )
            self.assertEqual(
                r["gain"]["delta"],
                (control["cost"]["10"] - candidate["cost"]["10"]) / r["n"],
            )
        ledger = read(RESULTS / "ledger.json")
        records = list(global_retrieval())
        self.assertEqual(len(records), 20)
        for r in records:
            self.assertIn(r.key, ledger["records"])
            self.assertIn("no_independent_evaluation", r.blockers())
