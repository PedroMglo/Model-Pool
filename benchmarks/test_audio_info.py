"""Check the supplementary audio evidence without local recordings or PyAV."""

import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

from audio_info_score import correct, reference, vorbis
from audio_records import PLAN, REPORT, audit, read, records


def page(index, flags, payload, samples=0, serial=3):
    return (
        b"OggS\x00"
        + bytes([flags])
        + samples.to_bytes(8, "little")
        + serial.to_bytes(4, "little")
        + index.to_bytes(4, "little")
        + b"\x00" * 4
        + bytes([1, len(payload)])
        + payload
    )


class AudioAudit(unittest.TestCase):
    def test_population(self):
        rows = list(records())
        self.assertEqual(len({r.key for r in rows}), 12)
        self.assertEqual(sum(r.cases for r in rows), 228)
        self.assertTrue(
            all(
                r.scope.split == "diagnostic" and r.scope.channel == "ask" for r in rows
            )
        )

    def test_partial_or_duplicate(self):
        for kind in ("missing", "duplicate", "counts", "workers", "peak"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                data, pin = read(REPORT), read(PLAN)
                after = data["arms"]["after"]
                group = after["groups"]["alsa-utils"]
                if kind == "missing":
                    group.pop("pt")
                elif kind == "duplicate":
                    pin["groups"]["alsa-utils"] = pin["groups"]["gnome-clocks"]
                elif kind == "counts":
                    group["pt"]["status"]["ok"] -= 1
                elif kind == "workers":
                    after["events"]["worker"] -= 1
                else:
                    group["en"]["timings"]["peak_kib"] = 0
                audit(data, pin)

    def test_ogg_page_boundaries(self):
        ident = (
            b"\x01vorbis"
            + b"\x00" * 4
            + b"\x02"
            + (44100).to_bytes(4, "little")
            + b"\x00" * 14
        )
        head = page(0, 2, ident)
        end = page(1, 4, b"OggS\x00", 22050)
        self.assertEqual(vorbis(head + end), ("vorbis", 44100, 2, 22050))
        for bad in (
            end[:-1],
            end + end,
            page(1, 4, b"a", 1, 4),
            page(2, 4, b"b", 1),
            page(1, 4, b"c", 0),
        ):
            with self.assertRaises(ValueError):
                vorbis(head + bad)

    def test_pcm_reference(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "test.wav"
            with wave.open(str(path), "wb") as w:
                w.setparams((1, 2, 8000, 0, "NONE", ""))
                w.writeframes(bytes(800))
            truth = reference(path)
            self.assertEqual(truth["duration_seconds"], 0.05)
            self.assertTrue(correct({**truth, "duration_seconds": 0.0500005}, truth))
            self.assertFalse(correct({**truth, "duration_seconds": 0.050002}, truth))
            self.assertFalse(correct({**truth, "streams": []}, truth))
            path.write_bytes(path.read_bytes()[:-2])
            with self.assertRaises(ValueError):
                reference(path)
