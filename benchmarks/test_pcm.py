"""Independent counts, decision binding and public aggregate controls."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from struct import pack

from pcm_reference import grade, reference


def clip(floating=False):
    width = 4 if floating else 1
    rate = 16000 if floating else 8000
    fmt = pack(
        "<HHIIHHH", 3 if floating else 7, 1, rate, rate * width, width, 8 * width, 0
    )
    payload = bytes(width * 5)
    chunks = [(b"fmt ", fmt), (b"fact", pack("<I", 5)), (b"data", payload)]
    body = b"WAVE" + b"".join(
        k + pack("<I", len(v)) + v + bytes(len(v) % 2) for k, v in chunks
    )
    return b"RIFF" + pack("<I", len(body)) + body


class WaveReference(unittest.TestCase):
    def test_exact_unpadded_payload(self):
        for floating, codec, rate in [
            (False, "pcm_mulaw", 8000),
            (True, "pcm_f32le", 16000),
        ]:
            data = reference(clip(floating))
            self.assertEqual(data["duration_seconds"], 5 / rate)
            self.assertEqual(
                data["streams"],
                [
                    {
                        "type": "audio",
                        "codec": codec,
                        "sample_rate_hz": rate,
                        "channels": 1,
                    }
                ],
            )

    def test_bad_lengths_and_unknown_types(self):
        raw = clip()
        for bad in [
            raw[:-1],
            raw + b"x",
            raw.replace(b"fmt ", b"data"),
            raw.replace(b"fact", b"data"),
            raw[:20] + b"\x01" + raw[21:],
            raw[:28] + bytes(4) + raw[32:],
            raw[:46] + bytes(4) + raw[50:],
        ]:
            with self.subTest(header=bad[:52]), self.assertRaises(ValueError):
                reference(bad)

    def test_metadata_and_display_are_separate(self):
        expected = reference(clip())
        row = {
            "answer": deepcopy(expected),
            "display": "Áudio · pcm_mulaw · 8000 Hz · 1 canal",
        }
        self.assertEqual(grade(row, expected, "pt"), "correct")
        self.assertEqual(grade(row, expected, "en"), "presentation")
        row["answer"]["duration_seconds"] += 2e-6
        self.assertEqual(grade(row, expected, "pt"), "metadata")
        row["answer"] = deepcopy(expected)
        row["answer"]["streams"][0]["channels"] = 2
        self.assertEqual(grade(row, expected, "pt"), "metadata")
        row["answer"] = {"error": "busy"}
        self.assertEqual(grade(row, expected, "pt"), "refusal")

    def test_prediction_order_and_provenance(self):
        from pcm_score import partition

        expected = reference(clip())
        answer = {
            "answer": expected,
            "display": "pcm_mulaw 8000 Hz 1 canal",
            "preview": "preview",
            "seconds": 0.1,
            "peak": 400,
        }
        rows = [
            {"index": i, "hash": str(i), "data": {"pt": answer, "en": answer}}
            for i in range(2)
        ]
        truth = [(str(i), expected) for i in range(2)]
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "rows"

            def evaluate(samples):
                f.write_text("".join(json.dumps(r) + "\n" for r in samples))
                return partition(f, truth)

            self.assertEqual(len(evaluate(rows)["pt"]), 2)
            for bad in (
                rows[:1],
                rows[::-1],
                [rows[0], rows[0]],
                [rows[0], dict(rows[1], hash="0")],
                [rows[0], dict(rows[1], data={"en": answer})],
            ):
                with self.assertRaises(ValueError):
                    evaluate(bad)


class WaveAudit(unittest.TestCase):
    def test_published_campaign(self):
        from pcm_records import PLAN, REPORT, audit, read, records

        pin, report = read(PLAN), read(REPORT)
        experiments = list(records())
        self.assertEqual(len(experiments), 4)
        self.assertEqual(sum(r.cases for r in experiments), 2938)
        self.assertEqual(len({e.scope.origin for e in experiments}), 2)
        for trail, wrong in [
            ("controls.revoked", 1492),
            ("controls.other_consumer", 1492),
            ("events.worker", 2985),
            ("evaluation.minds14.pt.cases", 1167),
            ("evaluation.coraa.en.status.correct", 317),
            ("evaluation.minds14.en.timings.loads", 1),
            ("operations.en-US.pt.timings.max", 21),
            ("excluded_from_evaluation", 0),
            ("promotion", True),
        ]:
            altered = deepcopy(report)
            keys = trail.split(".")
            dest = altered
            for key in keys[:-1]:
                dest = dest[key]
            dest[keys[-1]] = wrong
            with self.subTest(field=trail), self.assertRaises(ValueError):
                audit(pin, altered)

    def test_contention_reports_two_rounds_per_method(self):
        from check import HERE, digest
        from pcm_contention import ARMS, DESIGN, PLAN, read

        plan = read(DESIGN)
        report = read(HERE / "results/pcm-contention.json")
        self.assertEqual(digest(DESIGN), report["design"])
        self.assertEqual(digest(PLAN), plan["base"])
        self.assertEqual(digest(HERE / "pcm_contention.py"), plan["adapter"])
        self.assertEqual(set(report["arms"]), set(ARMS))
        self.assertIs(report["promotion"], False)
        base = report["arms"]["immediate"]["statuses"]["correct"]
        for name, arm in report["arms"].items():
            self.assertEqual(sum(arm["statuses"].values()), 96)
            n = arm["statuses"]["correct"]
            self.assertEqual(n, base + arm["recovered"] - arm["lost"])
            self.assertEqual(n, sum(arm["correct_by_consumer"]))
            self.assertEqual(n, sum(arm["correct_by_round"]))
            self.assertEqual(n, 32 if name == "immediate" else 96)
            self.assertAlmostEqual(
                n * arm["ms_per_correct"], 1000 * arm["bursts_seconds"]
            )
            self.assertTrue(0 < arm["correct_p50_ms"] <= arm["correct_p95_ms"] <= 20000)
