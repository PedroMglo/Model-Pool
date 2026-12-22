"""Audit public receipts with no access to the private inputs or model store."""

import unittest
from copy import deepcopy

import directory_score as directory
import option_fields_score as fields
import record_probe_score as replay
from check import HERE, LOCK, digest

b = fields.b
p = fields.p
d = directory.p
r = replay.r


class Fields(unittest.TestCase):
    def test_support_ignores_candidate_order(self):
        chunk = [[5, 0], [1, 3]]
        links = [[0, 4], [1, 5], [4, 0], [5, 1], [6, 2]]
        self.assertEqual(fields.support(chunk, links), [3, 2])
        self.assertEqual(fields.support(chunk, links, True), [0, 0])
        for extra in ([1, 6], [3, 4], [-1, 3], [3, 8]):
            with self.assertRaises(ValueError):
                fields.support(chunk, links + [extra])

    def test_original(self):
        data = b.read(r.ORIGINAL)
        plan = b.read(p.PLAN)
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(data["plan"], digest(p.PLAN))
        self.assertEqual(data["scorer"], digest(HERE / "option_fields_score.py"))
        for k, v in plan["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        controls = b.read(p.CONTROL)
        for v, rows in data["blocks"].items():
            self.assertEqual(fields.summarize(rows, controls, v), data["results"][v])
        gates = fields.gates(data["results"], plan["primary"])
        self.assertEqual(gates, data["gates"])
        self.assertTrue(gates["valid"] and gates["budget"])
        self.assertFalse(gates["precision"] or gates["disjoint"])

    def test_off_proposal_evidence(self):
        links = [[i, i] for i in range(8)]
        raw = {"steps": 3, "loads": 2, "links": links}
        row = {**raw, "fields": links, "links": [[0, 0], [1, 1]], "status": "ok"}
        self.assertEqual(replay.project([[0, 1], [1, 0]], raw, row), ([], 2))
        for change in (
            {"steps": 4},
            {"loads": 1},
            {"fields": links[:-1]},
            {"links": [[0, 0]]},
        ):
            with self.assertRaises(ValueError):
                replay.project([[0, 1], [1, 0]], raw, {**row, **change})

    def test_replay(self):
        report = b.read(HERE / "results/record-check.json")
        self.assertEqual(report["plan"], digest(r.PLAN))
        self.assertEqual(report["scorer"], digest(HERE / "record_probe_score.py"))
        plan = b.read(r.PLAN)
        self.assertEqual(plan["adapter"], digest(HERE / "record_probe.py"))
        self.assertEqual(plan["original"], digest(r.ORIGINAL))
        for view, row in report["results"].items():
            old = b.read(r.ORIGINAL)["results"][view]
            for k, v in row["scores"].items():
                self.assertEqual(v, old["methods"][r.ARM]["4"][k])
            counts = row["observed"]
            for k in ("steps", "loads"):
                self.assertEqual(counts[k], old["cost"][r.ARM][k])
            self.assertEqual(counts["controls"], 2 * counts["batches"])
            self.assertEqual(counts["parity"], 3)
            self.assertEqual(counts["outside"], 0)


class Directory(unittest.TestCase):
    def test_restricted_fields(self):
        sample = "[Desktop Entry]\nExec=hidden\nName=A\nName[pt]=B\nComment=c\nComment[pt]=d\nKeywords=e;f;\nKeywords[pt]=g;h;\n"
        self.assertEqual(
            d.extract(sample + "[Desktop Action]\nName=ignored"),
            [["A", "c", "e f"], ["B", "d", "g h"]],
        )
        self.assertIsNone(d.extract(sample + "Name=duplicated"))
        self.assertIsNone(d.extract(sample.replace("Name[pt]", "Name[pt_BR]")))
        self.assertIsNone(d.extract(sample.replace("=g;h;", "=; ;")))

    def test_independent_sides(self):
        views = d.views(list(map(str, range(54))))
        self.assertEqual(views, d.views(list(map(str, reversed(range(54))))))
        for k, n in [("complete", 27), ("partial", 21), ("disjoint", 0)]:
            a, z = views[k]
            self.assertEqual(len(set(a) & set(z)), n)
            self.assertNotEqual(a, z)
        self.assertEqual(
            directory.exact(["x", "a", "b", "b"], ["a", "x", "x", "b"]), [[1, 0]]
        )

    def test_stricter_requires_all_fields(self):
        row = {"links": [[0, 0], [1, 1]], "fields": [[i, i] for i in range(5)]}
        self.assertEqual(directory.strict(row), [[0, 0]])
        with self.assertRaises(ValueError):
            directory.strict({**row, "fields": row["fields"][:-1]})

    def test_directory_summary(self):
        report = b.read(HERE / "results/directory.json")
        plan = b.read(d.PLAN)
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(report["plan"], digest(d.PLAN))
        for k, v in plan["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        results = report["results"]
        self.assertEqual(report["gates"], directory.gate(results))
        self.assertEqual(set(results), set(d.VIEWS))
        for view, items in results.items():
            n = min(42, plan["count"] // 2)
            available = {"complete": n, "partial": n - (n + 4) // 5, "disjoint": 0}[
                view
            ]
            for row in items.values():
                self.assertEqual(row["sources"], n)
                self.assertEqual(row["available"], available)
                self.assertEqual(row["wrong"] + row["correct"], row["accepted"])
                self.assertEqual(
                    row["missed"] + row["accepted"] - row["on_missing"], available
                )
                self.assertEqual(row["loss"], 10 * row["wrong"] + row["missed"])
            for arm in d.ARMS:
                self.assertLessEqual(
                    items["strict/" + arm]["accepted"],
                    items["grouped/" + arm]["accepted"],
                )
        fake = deepcopy(results)
        fake["disjoint"]["grouped/consensus"]["accepted"] = 1
        self.assertFalse(directory.gate(fake)["disjoint"])
