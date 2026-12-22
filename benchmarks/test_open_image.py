"""Preserve comparative controls, independent counts and selective request limits."""

import itertools
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import additional_records
import open_image_source as source
import open_image_trial as trial
from check import HERE, digest

from examples import selective_image_search as client
from examples.offline_image_search import order


class Prefix(unittest.TestCase):
    def test_tied_cutoff(self):
        groups = client.groups([{"a"}, {"a"}, {"b"}, set(), {"a", "b"}], 3)
        self.assertEqual(groups, [[1], [4], [2, 3]])
        self.assertEqual(client.needed(groups), [0, 2, 3])
        self.assertEqual(
            client.resolve(
                groups, {0: ("a", [1, 0]), 2: ("a", [0, 1]), 3: ("a", [1, 0])}, 3
            ),
            [1, 4, 3],
        )

    def test_exact_across_groups(self):
        for labels in itertools.product([set(), {"a"}, {"b"}, {"a", "b"}], repeat=5):
            vectors = [[1, 0], [0, 1], [-1, 0], [0, -1], [1, 0]]
            for values in [vectors, vectors[::-1], [[1, 0]] * 5]:
                descriptors = [
                    ("space", v, s) for v, s in zip(values, labels, strict=True)
                ]
                full = order(descriptors)
                for k in range(1, 5):
                    groups = client.groups(labels, k)
                    ids = client.needed(groups)
                    self.assertEqual(len(ids), len(set(ids)))
                    subset = {i: descriptors[i][:2] for i in ids}
                    self.assertEqual(client.resolve(groups, subset, k), full[:k])

    def test_mixed_spaces(self):
        with self.assertRaises(ValueError):
            client.resolve(
                [[1, 2]], {0: ("a", [1, 0]), 1: ("a", [0, 1]), 2: ("b", [1, 0])}, 1
            )

    def test_real_calls(self):
        base = HERE / "results/image-cutoff.json"
        report = json.loads(base.read_text())
        for path, sha in report["files"].items():
            self.assertEqual(digest(HERE.parent / path), sha)
        self.assertEqual(report["source"], digest(HERE / "results/image-ties.json"))
        self.assertEqual([r["calls"] for r in report["live"]], [5, 8, 5, 10])
        self.assertTrue(all(r["revoked"] == "abstain" for r in report["live"]))
        self.assertEqual(report["live"][2]["status"], "abstain")
        self.assertIsNone(report["live"][2]["ranking"])
        after = json.loads((HERE / "results/image-cutoff-score.json").read_text())
        self.assertEqual(after["diagnostic"], digest(base))
        self.assertEqual(after["adapter"], digest(HERE / "image_cutoff_score.py"))


class Session:
    def __init__(self, labels, broken=False):
        self.labels = labels
        self.broken = broken
        self.calls = []

    async def call_tool(self, name, args):
        if name == "capabilities":
            content = {"contracts": ["detect_objects", "embed_image"]}
        else:
            req = args["request"]
            cap = req["capabilities"][0]
            if name == "preview":
                content = {
                    "status": "preview",
                    "execution": {"steps": []},
                    "planning": {"steps": [cap]},
                }
            else:
                position = req["file_ref"]
                self.calls.append((cap, position))
                content = {
                    "status": "ok",
                    "execution": {
                        "steps": [cap],
                        "models_loaded": 1,
                        "generative_calls": 0,
                    },
                    "evidence": [{"capability": cap, "id": "e0"}],
                    "result_evidence": {"goal": ["e1" if self.broken else "e0"]},
                    "result": {"objects": [{"label": self.labels[position]}]}
                    if cap == "detect_objects"
                    else {"vector": [1, 0], "representation_id": "a"},
                }
        return SimpleNamespace(isError=False, structuredContent=content)


class Budget(unittest.IsolatedAsyncioTestCase):
    async def test_insufficient_before_detection(self):
        out = await client.search(None, ["q", "a"], max_analyses=1)
        self.assertEqual(out, {"status": "abstain", "reason": "budget", "trace": []})
        for k in (0, -1, True, 2, 1.0):
            with self.assertRaises(ValueError):
                await client.search(None, ["q", "a"], k=k)

    async def test_skip_and_abstain(self):
        labels = {"x": "a", "y": "a", "z": "b"}
        session = Session(labels)
        out = await client.search(session, labels, max_analyses=3)
        self.assertEqual(out["ranking"], [1])
        self.assertEqual(len(session.calls), 3)
        labels["z"] = "a"
        session = Session(labels)
        out = await client.search(session, labels, max_analyses=5)
        self.assertNotIn("ranking", out)
        self.assertEqual(out["reason"], "budget")
        self.assertEqual(len(session.calls), 3)
        session = Session(labels)
        out = await client.search(session, labels, max_analyses=6)
        self.assertEqual(out["ranking"], [1])
        self.assertEqual(len(session.calls), 6)

    async def test_evidence(self):
        session = Session({"q": "a", "x": "b"}, True)
        out = await client.search(session, session.labels)
        self.assertNotIn("ranking", out)
        self.assertEqual(out["status"], "abstain")


class Transfer(unittest.TestCase):
    def test_images(self):
        info = json.loads(source.FILES.read_text())
        self.assertEqual(info["script"], digest(HERE / "open_image_source.py"))
        self.assertEqual(info["coco_exclusion"], digest(HERE / "coco-files.json"))
        old = json.loads(source.coco.INDEX.read_text())["entries"]
        self.assertFalse(
            set(info["images"].values()).intersection(x["sha256"] for x in old.values())
        )
        self.assertEqual(source.flickr("https://example.org/12345_abcd_z.jpg"), "12345")
        self.assertIsNone(source.flickr("https://example.org/12345.jpg"))

    def test_independent_recount(self):
        path = HERE / "results/open-image.json"
        data = json.loads(path.read_text())
        audit = json.loads((HERE / "results/open-image-audit.json").read_text())
        self.assertEqual(audit["adapter"], digest(HERE / "open_image_audit.py"))
        self.assertEqual(audit["source"], digest(path))
        self.assertEqual(audit["cases"], 256)
        for view in ("all", "without_person"):
            for name in ("ties", "labels", "clip"):
                self.assertEqual(
                    audit[view]["first"][name],
                    data["scores"][view]["methods"][name]["overlap_hits"],
                )
            self.assertEqual(
                audit[view]["short_first"],
                data["short"][view]["by_query"]["all"]["ties"],
            )

    def test_no_retrieval_credit(self):
        rows = list(additional_records.open_images())
        self.assertEqual(len(rows), 2)
        self.assertEqual({r.scope.capability for r in rows}, set(trial.trial.MODELS))
        for row in rows:
            self.assertEqual(row.scope.universe, 41620)
            self.assertEqual(row.scope.split, "evaluation")
            self.assertEqual(row.metric, "nonempty_rate")
            self.assertEqual(row.decisions.accepted, 0)
            self.assertIn("precision", row.blockers())
            self.assertEqual(row.scope.eligible, row.cases)

    def test_reject_incomplete_replay(self):
        read = additional_records.read

        def tamper(path):
            data = read(path)
            if path.name == "open-image.json":
                data["short"]["replay"]["1"]["saved"] += 1
            return data

        with (
            patch.object(additional_records, "read", tamper),
            self.assertRaisesRegex(ValueError, "Selective ranking"),
        ):
            list(additional_records.open_images())
