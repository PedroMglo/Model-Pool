import json
import unittest
from numbers import Real

import numpy as np
from alarm_cost import run, sensitivity
from check import HERE
from scifact_score import bm25, clusters, differences, metrics


class Comparisons(unittest.TestCase):
    def assert_cost_report_equal(self, actual, expected):
        if isinstance(expected, dict):
            self.assertIsInstance(actual, dict)
            self.assertEqual(actual.keys(), expected.keys())
            for key, value in expected.items():
                with self.subTest(key=key):
                    self.assert_cost_report_equal(actual[key], value)
        elif isinstance(expected, list):
            self.assertIsInstance(actual, list)
            self.assertEqual(len(actual), len(expected))
            for index, (item, value) in enumerate(zip(actual, expected, strict=True)):
                with self.subTest(index=index):
                    self.assert_cost_report_equal(item, value)
        elif isinstance(expected, float):
            self.assertIsInstance(actual, Real)
            # BLAS may round the same matrix reduction differently across runners.
            self.assertAlmostEqual(actual, expected, delta=1e-10)
        else:
            self.assertEqual(actual, expected)

    def test_alarm_sensitivity(self):
        self.assert_cost_report_equal(
            run(), json.loads((HERE / "results/q02-cost.json").read_text())
        )
        row = {"tp": 1, "fp": 0, "fn": 0, "events": 1, "delay_s": [3600]}
        result = sensitivity([{"online": row, "tukey": {**row, "fp": 2}}])
        self.assertIsNone(result["scenarios"][0]["paired_95"])
        self.assertEqual(result["scenarios"][1]["cost"]["online"], 1)
        self.assertEqual(result["scenarios"][1]["online_minus_tukey"], -2)

    def test_transitive_groups(self):
        groups = clusters({"1": {"a"}, "2": {"b"}, "3": {"a", "b"}, "4": {"c"}})
        self.assertEqual(groups, [[0, 1, 2], [3]])

    def test_ranking(self):
        self.assertEqual(bm25({"1": "abc", "2": "xyz"}, {"q": "XYZ"})["q"][0], "2")
        self.assertEqual(metrics(["b", "a"], {"a", "b"}), (1, 1, True))
        self.assertEqual(metrics([str(i) for i in range(11)], {"10"}), (0, 0, False))
        self.assertEqual(metrics(["a"], {"a", "b"})[1], 0.5)
        with self.assertRaises(ValueError):
            metrics(["a", "a"], {"a"})
        scores = np.array([[1, 1, 1], [0, 0, 0], [0, 0, 0]])
        result = differences(scores, np.roll(scores, 1, axis=0), [[0, 1], [2]])
        self.assertEqual(result["gained_hit"], 1)
        self.assertEqual(result["lost_hit"], 1)
        self.assertEqual(result["both_missed"], 1)
        self.assertEqual(result["intervals_95_ndcg_recall"], [[0, 0], [0, 0]])

    def test_pt_sentence_overlap_and_ranking(self):
        from pt_similarity import components, jaccard
        from pt_similarity_score import combine, metrics, ranks

        groups = components(
            [("SUL", "Norte")],
            [("Norte.", "A"), ("a", "C"), ("ontem", "hoje"), ("sul", "oeste")],
        )
        self.assertEqual(groups, [(0, True), (0, True), (1, False), (0, True)])
        self.assertEqual(jaccard("Sol, sol!", "SOL lua"), 0.5)
        self.assertEqual(ranks([4, 2, 2, 8]), [0.625, 0.25, 0.25, 0.875])
        scores = combine({"left": [0, 1, 2], "right": [4, 2, 0]})
        self.assertEqual(scores["left+right"], [0.5] * 3)
        report = metrics([1, 2, 3], [0, 0, 0], scores)
        self.assertIsNone(report["methods"]["left+right"]["pearson"])
        self.assertIsNone(report["methods"]["left"]["pearson_interval"])
        self.assertEqual(report["methods"]["right"]["spearman"], -1.0)

    def test_channel_scope_and_scaling(self):
        from check import LOCK, digest
        from tsb_channel_review import MANIFEST, scale

        report = json.loads(MANIFEST.read_text())
        self.assertEqual(report["protocol"], LOCK)
        self.assertEqual(report["adapter"], digest(HERE / "tsb_channels.py"))
        self.assertEqual(report["base"], digest(HERE / "tsb-files.json"))
        entries = list(report["files"].values())
        self.assertEqual(len(entries), 37)
        self.assertEqual(sum(r["rows"] for r in entries), 3756083)
        self.assertEqual(sum(r["out_of_bounds"] for r in entries), 1550164)
        self.assertEqual(sum((r["rows"] + 1023) // 1024 for r in entries), 3690)
        self.assertTrue(all(1 <= r["channels"] <= 32 for r in entries))
        self.assertTrue(all(r["rows"] % 1024 >= 32 for r in entries))
        x = np.array([[0, -4e9], [1e9, 0], [1, 1e9]])
        y, changed = scale(x)
        self.assertEqual(changed, 1)
        np.testing.assert_array_equal(y[:, 1], x[:, 1] / 4)
        np.testing.assert_array_equal(y[:, 0], x[:, 0])
        with self.assertRaises(ValueError):
            scale(np.array([[np.inf]]))

    def test_code_transfer_aliases_and_ties(self):
        from check import LOCK, digest
        from code_corpus import INDEX, SOURCE
        from code_transfer import corpus_ids, ranks
        from code_transfer_score import quality

        record = json.loads(INDEX.read_text())
        self.assertEqual(record["protocol"], LOCK)
        self.assertEqual(record["source"], digest(SOURCE))
        self.assertEqual(record["adapter"], digest(HERE / "code_corpus.py"))
        self.assertEqual(record["sizes"]["queries"]["distinct"], 50)
        self.assertEqual(record["sizes"]["corpus"]["n"], 816)
        self.assertEqual(corpus_ids(["a", "b"]), corpus_ids(["b", "a"]))
        self.assertEqual(ranks([4, 3, 5, 4]).tolist(), [2.5, 4, 1, 2.5])
        docs = ["duplicate"] + [str(i) for i in range(9)] + ["duplicate"]
        report = quality(list(range(11)), {10}, docs)
        self.assertEqual(report["text_hit10"], 1)
        self.assertEqual(report["ndcg10"], 0)
        self.assertEqual(report["rr"], 1 / 11)
        with self.assertRaises(ValueError):
            quality([1, 1], {1}, ["a", "b"])

    def test_supplementary_portuguese_similarity(self):
        from check import LOCK, digest

        report = json.loads((HERE / "results/extra-glue-pt.json").read_text())
        pin = report["receipt"]
        self.assertEqual(pin["protocol"], LOCK)
        self.assertEqual(pin["adapter"], digest(HERE / "pt_similarity.py"))
        for k, v in pin["helpers"].items():
            self.assertEqual(v, digest(HERE / k))
        self.assertLess(report["case_max"], pin["case_seconds"])
        self.assertEqual(set(report["execution"]), set(pin["models"]))
        for model, cost in report["execution"].items():
            self.assertIn(pin["models"][model], cost["representation"])
            self.assertEqual(cost["loads"], 188)
            self.assertEqual(cost["batches"], 188)
            self.assertEqual(cost["parity"], 8)
            self.assertEqual(cost["traces"], 188 + 8 * 3)
            self.assertLessEqual(cost["p95"], pin["policy"]["max_seconds"])
        both = "e5-small+paraphrase-minilm"
        for key, pairs, groups in (
            ("validation", 1500, 1373),
            ("without_train_overlap", 1270, 1258),
        ):
            part = report["strata"][key]
            self.assertEqual((part["pairs"], part["groups"]), (pairs, groups))
            scores = part["methods"]
            self.assertEqual(len(scores), 7)
            for method, members in part["marginal_pearson"].items():
                for delta in members.values():
                    self.assertAlmostEqual(
                        delta["delta"],
                        scores[method]["pearson"] - scores[delta["over"]]["pearson"],
                    )
            for member in pin["models"]:
                self.assertGreater(
                    part["marginal_pearson"][both][member]["interval"][0], 0
                )
            self.assertLess(
                scores["jaccard+" + both]["pearson"], scores[both]["pearson"]
            )

    def test_matched_scale_controls(self):
        from check import digest
        from pt_ablation import SOURCE, matched

        report = json.loads((HERE / "results/extra-glue-controls.json").read_text())
        self.assertEqual(report["original"], digest(SOURCE))
        self.assertEqual(report["adapter"], digest(HERE / "pt_ablation.py"))
        original = json.loads(SOURCE.read_text())
        self.assertEqual(report["sealed"], original["sealed"])
        example = matched({"left": [1, 0.5, -1], "right": [0, 0.5, -1]})
        self.assertEqual(example["raw_left+raw_right"], [0.5, 0.5, -1])
        for value in example["rank_left+rank_right"][:2]:
            self.assertAlmostEqual(value, 2 / 3)
        with self.assertRaises(ValueError):
            matched({"a": [1], "b": [1, 2]})
        for part, row in report["strata"].items():
            self.assertEqual(row["pairs"], original["strata"][part]["pairs"])
            for name in original["execution"]:
                self.assertEqual(
                    row["methods"]["raw_" + name],
                    original["strata"][part]["methods"][name],
                )
            for combination, contrasts in row["marginal_pearson"].items():
                self.assertEqual(len(contrasts), 2)
                for value in contrasts.values():
                    self.assertGreater(value["interval"][0], 0)
                    self.assertAlmostEqual(
                        value["delta"],
                        row["methods"][combination]["pearson"]
                        - row["methods"][value["over"]]["pearson"],
                    )

    def test_contest_inventory(self):
        from check import LOCK, digest
        from contest_inventory import INDEX, SOURCE, TASK

        info = json.loads(INDEX.read_text())
        self.assertEqual(info["protocol"], LOCK)
        self.assertEqual(info["source"], digest(SOURCE))
        self.assertEqual(info["adapter"], digest(HERE / "contest_inventory.py"))
        spec = json.loads(SOURCE.read_text())["R04"]["tasks"][TASK]["configs"][
            "default"
        ]
        self.assertEqual(info["sizes"]["queries"]["distinct"], spec["test_relations"])
        self.assertEqual(info["sizes"]["corpus"]["distinct"], spec["corpus"])
        self.assertEqual(info["task"], "codetrans-contest")
        self.assertEqual(len(info["files"]), 4)

    def test_code_rankings(self):
        from check import digest

        for key in ("dl", "contest"):
            path = HERE / f"results/r04-{key}.json"
            data = json.loads(path.read_text())
            pin = data["receipt"]
            n = data["queries"]
            self.assertLessEqual(data["max_case_seconds"], pin["case_seconds"])
            self.assertEqual(data["execution"]["rerank"]["calls"], n)
            for entry in data["execution"].values():
                self.assertEqual(entry["traced"], entry["calls"] + entry["audits"] * 3)
                self.assertEqual(entry["calls"], entry["loads"])
            for name, contrast in data["contrasts"].items():
                a, b = (data["methods"][k] for k in name.split("_minus_"))
                self.assertAlmostEqual(
                    a["ndcg10"] - b["ndcg10"], contrast["ndcg10"]["delta"]
                )
                self.assertAlmostEqual(
                    n * (a["hit10"] - b["hit10"]), contrast["gained"] - contrast["lost"]
                )
                self.assertEqual(contrast["ndcg10"]["units"], data["query_groups"])
            self.assertEqual(pin["inventory"], digest(HERE / f"code-{key}-files.json"))

    def test_duplicate_sensitivity(self):
        from check import digest
        from code_aliases import SOURCE, discount, text_score, upper

        data = json.loads((HERE / "results/r04-aliases.json").read_text())
        self.assertEqual(data["original"], digest(SOURCE))
        self.assertEqual(data["adapter"], digest(HERE / "code_aliases.py"))
        self.assertEqual(sum(data["nonidentical_top10_groups"].values()), 0)
        self.assertEqual(data["multiple_target_ids"], 50)
        self.assertEqual(upper({"one": [1, 1, 1]}), 1)
        self.assertAlmostEqual(upper({"one": [1, 2, 1]}), (2 + discount(2)) / 3)
        self.assertEqual(
            text_score([0, 1, 2], 2, ["x", "y", "x"]), (1 + discount(3)) / 2
        )
        for row in json.loads(SOURCE.read_text())["methods"].values():
            self.assertLessEqual(row["ndcg10"], data["id_oracle_bound"])
            self.assertLessEqual(row["hit10"], row["text_hit10"])
