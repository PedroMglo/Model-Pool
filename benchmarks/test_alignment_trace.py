"""Audit provenance separately from match quality, including partial evidence."""

import unittest
from copy import deepcopy

import alignment_trace as trial
import alignment_trace_score as scorer
from check import HERE, digest
from delivery import read


def sample():
    model = trial.bitext.ENCODERS[0]
    nodes = []
    for i in range(2):
        nodes.append(
            {"id": f"e{i}", "capability": "text", "depends_on": [], "source": i}
        )
    for i in range(2):
        nodes.append(
            {
                "id": f"e{i + 2}",
                "capability": "embed",
                "depends_on": [f"e{i}"],
                "source": i,
                "location": {"first_line": 1, "passages": 1, "fragment_counts": [1]},
                "model": model,
                "revision": trial.bitext.PINS[model],
            }
        )
    nodes.append(
        {
            "id": "e4",
            "capability": "align",
            "depends_on": ["e2", "e3"],
            "source": None,
            "location": {"sources": [0, 1]},
        }
    )
    return {
        "status": "ok",
        "steps": 3,
        "failure": None,
        "row": {"loads": 2, "steps": 3, "peak": 123, "links": [[0, 0]]},
        "nodes": nodes,
        "operations": [[x["capability"], x["id"]] for x in nodes[2:]],
        "ids": {"align": ["e2", "e3", "e4"]},
    }


class AlignmentTrace(unittest.TestCase):
    def test_graph(self):
        def check(data):
            scorer.verify(data, "e5-small", [["a"], ["b"]])

        check(sample())
        for corrupt in (
            lambda d: d["nodes"][2].update(revision="bad"),
            lambda d: d["nodes"][3].update(depends_on=["e0"]),
            lambda d: d["nodes"][4].update(depends_on=["e3"]),
            lambda d: d["nodes"][2]["location"].update(first_line=2),
            lambda d: d["nodes"][0].update(source=1),
            lambda d: d["operations"].pop(),
            lambda d: d["ids"]["align"].pop(0),
            lambda d: d["row"].update(links=[]),
            lambda d: d.update(steps=1),
        ):
            data = sample()
            corrupt(data)
            with self.assertRaises(ValueError):
                check(data)

    def test_refusals(self):
        data = sample()
        data.update(
            status="abstain",
            nodes=[],
            ids={},
            operations=[],
            failure={
                "code": "insufficient_alignment_support",
                "charged_steps": ["align", "embed", "embed"],
                "worker_attempts": 2,
                "worker_errors": [],
            },
        )
        data["row"].update(reason="insufficient_alignment_support", links=[])
        scorer.verify(data, "e5-small", [["a"], ["b"]])
        for corrupt in (
            lambda d: d["failure"]["charged_steps"].pop(),
            lambda d: d["ids"].update(align=["e2"]),
            lambda d: d["row"].update(links=[[0, 0]]),
        ):
            bad = deepcopy(data)
            corrupt(bad)
            with self.assertRaises(ValueError):
                scorer.verify(bad, "e5-small", [["a"], ["b"]])

    def test_conditional_provider(self):
        rows = [["x"] * 200, ["y"] * 205]
        base = list(scorer.batches("record_review", rows, False))
        extra = list(scorer.batches("record_review", rows, True))
        self.assertEqual(len(base), 6)
        self.assertEqual(len(extra), 10)
        self.assertEqual(extra[:6], base)
        self.assertEqual(extra[1][3], list(range(1, 206, 5)))
        self.assertEqual(extra[2][3][:5], [2, 3, 4, 5, 7])
        for model, role, _, _, parents in extra[6:]:
            self.assertEqual((model, role), ("paraphrase-minilm", "field"))
            self.assertEqual(parents, [f"e{i}" for i in range(2, 8)])

    def test_plan(self):
        plan = read(trial.PLAN)
        for file in ("alignment_trace.py", "alignment_trace_score.py"):
            self.assertEqual(plan["helpers"][file], digest(HERE / file))
        self.assertEqual(plan["prior"], digest(trial.prior.PLAN))
        self.assertEqual(plan["reference"], digest(HERE / "results/units.json"))
        self.assertEqual(
            plan["wheel"], read(HERE / "results/rebuilt-evidencecheck.json")["tested"]
        )

    def test_report(self):
        report = read(HERE / "results/alignment-trace.json")
        self.assertFalse(report["promotion"])
        self.assertEqual(report["plan"], digest(trial.PLAN))
        self.assertEqual(report["measurements"], 36)
        for name, calls in (
            ("global_mmlu", 36),
            ("flores", 12),
            ("eac", 12),
            ("accounting", 4),
        ):
            row = report["results"][name]
            self.assertEqual(calls, row["calls"])
            self.assertEqual(row["traced"] + row["refusals"], calls)
            self.assertEqual(row["denials"], 2 * calls)
            self.assertEqual(row["parity"], 0 if name == "accounting" else 3)
            self.assertLessEqual(row["loads"] + calls, row["steps"])
        for key, value in report["total"].items():
            self.assertAlmostEqual(
                sum(x[key] for x in report["results"].values()), value
            )
        self.assertEqual(report["total"]["revoked"], 12)
        self.assertEqual(report["passed"], report["total"]["changed"] == 0)

    def test_numeric_differences_remain_visible(self):
        data = read(HERE / "results/alignment-trace-diff.json")
        raw = HERE / "results/alignment-trace.json"
        report = read(raw)
        self.assertEqual(data["reference"], digest(raw))
        self.assertEqual(data["adapter"], digest(HERE / "alignment_trace_diff.py"))
        self.assertFalse(report["passed"])
        self.assertEqual(data["calls"]["different"], report["total"]["changed"])
        self.assertEqual(
            data["differences"], {"audit.compared": 6, "audit.uncompared": 6}
        )
        before, after = (data["reconstructed"][k] for k in ("units", "evidencecheck"))
        self.assertEqual(before["proposals"], after["proposals"])
        self.assertEqual(after["compared"] - before["compared"], 6)
        for k, r in data["reconstructed"].items():
            self.assertEqual(
                r["wheel"], read(HERE / f"results/rebuilt-{k}.json")["tested"]
            )
