"""Audit media request scope, delivery and word-error denominators."""

import unittest

import av_records as records


class MediaDiagnostics(unittest.TestCase):
    def test_population(self):
        rows = list(records.records())
        self.assertEqual(len(rows), 20)
        self.assertEqual(sum(r.cases for r in rows), 256)
        self.assertEqual({r.scope.capability for r in rows}, set(records.CAPS.values()))
        for r in rows:
            self.assertIn("no_independent_evaluation", r.blockers())
            self.assertIsNone(r.decisions.precision)
            self.assertEqual(r.decisions.selection, 1)
            self.assertEqual(r.decisions.traced, r.cases)

    def test_speech_preserved_in_replay(self):
        first = records.load("av-pair")[1]["groups"]
        repeat = records.load("av-replay")[1]["groups"]
        for arm, group in repeat.items():
            for lang, rows in group.items():
                for a, b in zip(first[arm][lang], rows, strict=True):
                    for key in (
                        "key",
                        "transcript",
                        "timeline",
                        "localization",
                        "errors",
                        "speech_language",
                    ):
                        self.assertEqual(a[key], b[key])
                    self.assertTrue(b["language"])
                    self.assertGreater(b["segments"], 0)
                    self.assertEqual(b["visible_segments"], b["segments"])
                    if arm == "video":
                        self.assertEqual(a["visible_segments"], 0)
                        self.assertEqual(
                            b["transcript"],
                            repeat["speech"][lang][b["key"][1]]["transcript"],
                        )

    def test_image_parity(self):
        groups = records.load("visual-pair")[1]["groups"]
        for group in groups.values():
            for a, b in zip(group["pt"], group["en"], strict=True):
                self.assertEqual(a["result"], b["result"])
                self.assertTrue(a["language"] and b["language"])

    def test_media_corruption(self):
        for change in (
            lambda r: r.update(trace=None),
            lambda r: r.update(loads=1),
            lambda r: r.update(wall=65),
            lambda r: r["errors"].update(words=0),
            lambda r: r.update(visible_segments=-1),
            lambda r: r.update(key=["lecture", 2, "video", "pt"]),
        ):
            pin, data = records.load("av-replay")
            change(data["groups"]["video"]["pt"][0])
            with self.assertRaises(ValueError):
                list(records.experiments("av-replay", pin, data))

    def test_image_corruption(self):
        for change in (
            lambda d: d["groups"]["objects"]["en"].pop(),
            lambda d: d["summary"]["boxes"]["raw"].update(fn=-1),
            lambda d: d["summary"]["retrieval"].update(shared=33),
        ):
            pin, data = records.load("visual-pair")
            change(data)
            with self.assertRaises(ValueError):
                list(records.experiments("visual-pair", pin, data))
