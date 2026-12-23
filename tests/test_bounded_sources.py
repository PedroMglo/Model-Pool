"""Segmented local sources and worker receipts, with no external fixtures."""

import base64
import copy
import io
import shutil
import subprocess
import tempfile
import unittest
import wave
import zipfile
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from model_pool_mcp.contracts import Inputs, Request, SheetWindow
from model_pool_mcp.daily import dispatch
from model_pool_mcp.errors import PoolError
from model_pool_mcp.graph import contracts, validate
from model_pool_mcp.media_evidence import MediaEvidenceRequest, observe_media


def b64(value):
    return base64.b64encode(value).decode()


def make_workbook():
    from openpyxl import Workbook

    book = Workbook()
    active = book.active
    active["A1"] = "Designação"
    active["C2"] = 0
    active["AA2"] = True
    active["C4"] = "=SUM(C2:C3)"
    active["D4"] = "fórmula"
    book.create_sheet("Vazia")
    hidden = book.create_sheet("Notas")
    hidden.sheet_state = "hidden"
    hidden["B2"] = "End"
    raw = io.BytesIO()
    book.save(raw)
    # A dimension tag that understates the real extent is not authoritative.
    fixed = io.BytesIO()
    with zipfile.ZipFile(raw) as source, zipfile.ZipFile(fixed, "w") as target:
        for name in source.namelist():
            content = source.read(name)
            if name == "xl/worksheets/sheet1.xml":
                content = content.replace(b'ref="A1:AA4"', b'ref="A1"')
            target.writestr(name, content)
    return fixed.getvalue()


@unittest.skipUnless(
    find_spec("openpyxl") and find_spec("defusedxml"), "Needs sheets extra"
)
class WorksheetWindows(unittest.TestCase):
    def examine(self, window=None, **options):
        inputs = {
            "file_type": "xlsx",
            "file_b64": b64(make_workbook()),
            "sheet_window": window,
        }
        return dispatch(Request(capabilities=["read_sheet"], inputs=inputs, **options))

    def test_roundtrip_sparse_values_hidden_empty_and_formula(self):
        received = []
        window = {"row_count": 2}
        while window:
            self.assertLess(len(received), 5)
            out = self.examine(window)
            self.assertEqual(out["status"], "ok", out.get("error"))
            result = out["result"]
            received.append(result)
            window = result["next_window"]
        self.assertEqual([r["rows"] for r in received], [[1, 2], [3, 4], None, [1, 2]])
        self.assertEqual(received[-1]["sheet"]["visibility"], "hidden")
        self.assertEqual(received[1]["cells"][0]["type"], "formula")
        self.assertEqual(received[1]["cells"][0]["value"], "=SUM(C2:C3)")
        self.assertEqual(
            [(c["coordinate"], c["value"]) for c in received[0]["cells"]],
            [("A1", "Designação"), ("C2", "0"), ("AA2", "true")],
        )
        self.assertEqual(received[2]["cells"], [])
        self.assertEqual(contracts()["read_sheet"]["quality"], "experimental")

    def test_path_grant_and_experimental_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sheet.xlsx"
            path.write_bytes(make_workbook())
            out = dispatch(Request(capabilities=["read_sheet"], inputs={}), path=path)
            self.assertEqual(out["status"], "ok", out.get("error"))
            self.assertEqual(len(out["result"]["cells"]), 5)
        self.assertEqual(
            self.examine(policy={"minimum_quality": "qualified"})["error"]["code"],
            "quality_threshold",
        )
        self.assertEqual(self.examine({"sheet": 4})["error"]["code"], "invalid_input")

    def test_worker_boundary_rejects_bad_coordinates_and_reused_cursor(self):
        first = self.examine({"row_count": 2})["result"]
        data = Inputs(sheet_window=SheetWindow(row_count=2))
        for key, bad in (
            ("cells", first["cells"][::-1]),
            ("next_window", data.sheet_window.model_dump()),
            ("next_window", None),
            ("rows", [1, 3]),
            ("characters", 0),
        ):
            with self.subTest(key=key), self.assertRaises(PoolError):
                validate("read_sheet", {**first, key: bad}, data)
        second = copy.deepcopy(first)
        second["cells"][0]["coordinate"] = "B2"
        with self.assertRaises(PoolError):
            validate("read_sheet", second, data)

    def test_never_split_a_row_and_never_advance_on_an_oversized_first_row(self):
        from model_pool_mcp.sheet_window import read_sheet

        data = {"file_b64": b64(make_workbook()), "file_type": "xlsx"}
        with patch("model_pool_mcp.sheet_window.MAX_CELLS", 2):
            first = read_sheet(data)
            self.assertEqual(first["rows"], [1, 1])
            self.assertEqual(first["next_window"]["first_row"], 2)
            self.assertEqual(len(first["cells"]), 1)
        with (
            patch("model_pool_mcp.sheet_window.MAX_CHARS", 5),
            self.assertRaises(PoolError) as caught,
        ):
            read_sheet(data)
        self.assertEqual(caught.exception.code, "input_limit")

    def test_preflight_rejects_macros_links_and_malformed_archives(self):
        from model_pool_mcp.sheet_window import read_sheet

        for name in ("xl/vbaProject.bin", "../outside", "/absolute"):
            raw = io.BytesIO()
            with zipfile.ZipFile(raw, "w") as z:
                z.writestr(name, b"example")
            with self.assertRaises(PoolError) as caught:
                read_sheet({"file_type": "xlsx", "file_b64": b64(raw.getvalue())})
            self.assertEqual(caught.exception.code, "invalid_input")
        with (
            patch("model_pool_mcp.sheet_window.MAX_INFLATED", 64),
            self.assertRaises(PoolError) as caught,
        ):
            read_sheet({"file_type": "xlsx", "file_b64": b64(make_workbook())})
        self.assertEqual(caught.exception.code, "input_limit")


class WindowContracts(unittest.TestCase):
    def test_video_window_cuts_and_budget_must_match_coverage(self):
        data = Inputs(media_window_ms=[4000, 6000])
        receipt = {
            "sampling": {"mode": "adaptive", "span_seconds": 2, "limit": 24},
            "events": [{"at": 0.1, "speech_indices": []}],
            "cuts": [0.8, 1.6],
            "transcribed": [],
            "video_coverage": {"start": 0.1, "end": 2},
            "window_decoding": {
                "reached_window_end": True,
                "preroll_frames": 43,
                "frame_budget_exhausted": False,
            },
        }
        validate("analyze_video", receipt, data)
        for cuts in ([1, 0.9], [True], [0.5, 0.5], [2], [0.09]):
            with self.assertRaises(PoolError):
                validate("analyze_video", {**receipt, "cuts": cuts}, data)
        for key, value in (
            ("reached_window_end", "true"),
            ("preroll_frames", 1801),
            ("frame_budget_exhausted", True),
        ):
            window = {**receipt["window_decoding"], key: value}
            with self.assertRaises(PoolError):
                validate("analyze_video", {**receipt, "window_decoding": window}, data)

    def test_structural_limits_and_no_unscoped_intervals(self):
        for invalid in (
            [2, 1],
            [1, 1],
            [0, 300001],
            [-1, 10],
            [0, True],
            [1.0, 2],
            [604800000, 604800001],
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                Inputs(media_window_ms=invalid)
        for option in (
            {"row_count": 201},
            {"first_row": 0},
            {"sheet": True},
            {"offset": 1},
        ):
            with self.assertRaises(ValidationError):
                Inputs(sheet_window=option)
        for cap, file_type, opts, error in (
            ("read_sheet", "pdf", {}, "unsupported_combination"),
            (
                "analyze_document",
                "xlsx",
                {"sheet_window": {}},
                "unsupported_combination",
            ),
            (
                "media_info",
                "wav",
                {"media_window_ms": [1, 2]},
                "unsupported_combination",
            ),
            (
                "embed_acoustic",
                "wav",
                {"media_window_ms": [5000, 10001]},
                "input_limit",
            ),
            (
                "analyze_video",
                "mp4",
                {"media_window_ms": [0, 2000], "video_seconds": 1},
                "input_limit",
            ),
        ):
            with (
                self.subTest(cap=cap),
                patch("model_pool_mcp.service._run_step") as worker,
            ):
                out = dispatch(
                    Request(
                        capabilities=[cap],
                        inputs={"file_type": file_type, "file_b64": b64(b"x"), **opts},
                    )
                )
                worker.assert_not_called()
                self.assertEqual(out["error"]["code"], error)

    def test_window_duration_and_source_conflicts(self):
        source = {
            "source_id": "A",
            "modality": "audio",
            "timestamp_start": 0.1,
            "timestamp_end": 0.3,
        }
        request = {
            "capabilities": ["transcribe"],
            "inputs": {"media_window_ms": [10, 200]},
        }
        MediaEvidenceRequest(source=source, analysis=request)
        with self.assertRaises(ValidationError):
            MediaEvidenceRequest(
                source={**source, "timestamp_end": 0.299}, analysis=request
            )
        for cap, result in (
            ("transcribe", {"segments": [{"text": "ok", "start": 0, "end": 0.191}]}),
            ("detect_speech_activity", {"intervals": [], "duration_seconds": 0.2}),
            (
                "embed_acoustic",
                {"dimension": 58, "vector": [1] + [0] * 57, "duration_seconds": 0.2},
            ),
        ):
            with self.assertRaises(PoolError):
                validate(cap, result, Inputs(**request["inputs"]))
        self.assertIn("media_window_ms", contracts()["analyze_video"])

    @unittest.skipUnless(find_spec("av") and find_spec("numpy"), "Needs media extras")
    def test_audio_seek_uses_pts_not_just_a_shorter_prefix(self):
        import numpy as np

        from model_pool_mcp.media import audio_samples

        signal = (
            np.sin(np.arange(16000 * 6) * np.repeat([0.03, 0.82, 0.21], 32000)) * 11000
        ).astype("<i2")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "audio.wav"
            with wave.open(str(path), "wb") as stream:
                stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                stream.writeframes(signal.tobytes())
            full = audio_samples(path, 6, 16000)
            part = audio_samples(path, 1.25, 16000, clip=True, offset=2.125)
            np.testing.assert_array_equal(part, full[34000:54000])
            self.assertFalse(np.array_equal(part, full[:20000]))
            with self.assertRaises(PoolError):
                audio_samples(path, 1, 16000, clip=True, offset=9)
            audio = b64(path.read_bytes())
        items = []
        for start, end in ((0, 1000), (2000, 3000), (5000, 7000)):
            req = MediaEvidenceRequest(
                source={
                    "source_id": "same",
                    "modality": "audio",
                    "timestamp_start": 15,
                },
                analysis={
                    "capabilities": ["embed_acoustic"],
                    "inputs": {
                        "file_type": "wav",
                        "file_b64": audio,
                        "media_window_ms": [start, end],
                    },
                },
            )
            out = observe_media(req)
            self.assertEqual(out["status"], "ok", out.get("errors"))
            row = out["items"][0]
            items.append(row["candidate"]["id"])
            self.assertEqual(out["coverage"]["duration_seconds"], 1)
            self.assertEqual(out["coverage"]["source_time_origin"], 15 + start / 1000)
            self.assertEqual(
                row["candidate"]["source"]["timestamp_end"], 16 + start / 1000
            )
        self.assertEqual(len(set(items)), 3)


class RecordWindows(unittest.TestCase):
    def examine(self, content, extension="csv", prompt=None, **options):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / f"data.{extension}"
            path.write_bytes(content.encode("utf-8-sig"))
            request = Request(
                capabilities=["rows"],
                inputs={"record_window": options},
                **({"prompt": prompt} if prompt else {}),
            )
            return dispatch(request, path=path)

    def test_selected_columns_with_index_multiline_filter_and_blank_lines(self):
        csv = ',secret,note,lang\r\n0,omit,"uma\r\nlinha",PT\r\n\r\n1,omit,other,en\r\n2,omit,last,PT\r\n'
        spec = {"columns": ["note"], "equals": {"lang": "PT"}, "record_count": 1}
        out = self.examine(csv, **spec)
        self.assertEqual(out["status"], "ok", out.get("error"))
        result = out["result"]
        self.assertEqual(result["records"], [1])
        self.assertEqual(result["line_ranges"], [[2, 3]])
        self.assertEqual(result["column_indices"], {"note": 3})
        self.assertEqual(result["rows"], [{"note": "uma\r\nlinha"}])
        self.assertEqual(result["next_record"], 3)
        self.assertNotIn("omit", str(out))
        self.assertNotIn("PT", str(out["planning"].get("record_window")))
        final = self.examine(csv, **spec, first_record=3)["result"]
        self.assertEqual(final["line_ranges"], [[6, 6]])
        self.assertEqual(final["records"], [3])
        self.assertIsNone(final["next_record"])
        self.assertFalse(final["has_more"])

    def test_selected_record_output_budget_has_explicit_continuation(self):
        for size in (51000, 100001):
            content = "a,b\n1," + "z" * size + "\n2," + "w" * size + "\n"
            out = self.examine(content, columns=["b"])
            if size == 51000:
                self.assertEqual(out["result"]["next_record"], 2)
                self.assertEqual(out["result"]["characters"], size)
            else:
                self.assertEqual(out["error"]["code"], "input_limit")

    def test_tsv_and_quoted_custom_delimiter(self):
        for ext, header, body, options in (
            ("tsv", "a\tb", "1\t2", {}),
            ("csv", "a;b", '1;"2"', {"delimiter": ";"}),
        ):
            result = self.examine(f"{header}\n{body}\n", ext, columns=["b"], **options)
            self.assertEqual(result["result"]["rows"], [{"b": "2"}])

    def test_missing_ambiguous_malformed_and_policy(self):
        for value, error in (
            ("x\nno\n", "column"),
            ("a,a\nx,y\n", "column"),
            ("a,b\nx\n", "table"),
        ):
            out = self.examine(value, columns=["a"])
            self.assertEqual(out["error"]["code"], error)
        mixed = self.examine("a\n1\n", columns=["a"], prompt="sort rows by a")
        self.assertEqual(mixed["error"]["code"], "unsupported_combination")
        for spec in (
            {"columns": ["a", "a"]},
            {"columns": ["a"], "record_count": 101},
            {"columns": [""]},
            {"columns": ["a"], "first_record": False},
        ):
            with self.assertRaises(ValidationError):
                Inputs(record_window=spec)


class RegularNativeTables(unittest.TestCase):
    def test_only_generated_crlf_can_differ_from_bounded_pdf_text(self):
        from model_pool_mcp.pdf_page import _generated_breaks_only

        source = "  AB\r\n123  "

        def generated(layer, index):
            return int(index in (4, 5))

        self.assertTrue(_generated_breaks_only(None, source, "AB123", generated))
        for value in ("AB 123", "AB12", "AB23", "A123", "AB1234"):
            self.assertFalse(_generated_breaks_only(None, source, value, generated))
        self.assertFalse(
            _generated_breaks_only(None, source, "AB123", lambda layer, index: 0)
        )

    @staticmethod
    def box_grid():
        return [
            (word, (left, top - 12, left + len(word) * 5, top))
            for top, names in (
                (220, ("First", "grade", "School")),
                (200, ("Elm", "Street", "23")),
                (180, ("New", "Lane", "42")),
            )
            for word, left in zip(names, (20, 23 + len(names[0]) * 5, 120), strict=True)
        ]

    def test_offsets_and_reject_bad_grid(self):
        from model_pool_mcp.pdf_page import row_text

        text, rows, extra = row_text(self.box_grid(), table_grid=True)
        self.assertEqual(extra["grid_status"], "inferred")
        cells = extra["table"]["cells"]
        self.assertEqual(
            [c["text"] for c in cells],
            ["First grade", "School", "Elm Street", "23", "New Lane", "42"],
        )
        data = Inputs(page_order="rows", table_grid=True)
        result = {
            "method": "pdfium_rows",
            "text": text,
            "rows": rows,
            "page": 1,
            "pages": 1,
            "truncated": False,
            **extra,
        }
        validate("read_page", result, data)
        for changes in (
            {"row": [0, 3]},
            {"column": [1, 2]},
            {"text": "wrong"},
            {"start": 1},
            {"end": 12},
        ):
            broken = copy.deepcopy(result)
            broken["table"]["cells"][0].update(changes)
            with self.assertRaises(PoolError):
                validate("read_page", broken, data)

    def test_abstain_irregular_or_missing_cells_without_replacing_rows(self):
        from model_pool_mcp.pdf_page import row_text

        for words in (
            self.box_grid()[:-1],
            self.box_grid()[:6],
            self.box_grid()[:-1] + [("42", (142, 168, 152, 180))],
        ):
            text, rows, extra = row_text(words, table_grid=True)
            self.assertEqual(extra["grid_status"], "abstained")
            self.assertIsNone(extra["table"])
            self.assertEqual((text, rows), row_text(words))

    @unittest.skipUnless(find_spec("pypdfium2") and find_spec("PIL"), "PDF fixtures")
    def test_read_native_grid_without_model(self):
        from fixtures.knowledge.documents import GRID, generate

        with tempfile.TemporaryDirectory() as folder:
            generate(Path(folder))
            path = Path(folder) / "combined.pdf"
            out = dispatch(
                Request(
                    capabilities=["read_page"],
                    inputs={"page": 5, "page_order": "rows", "table_grid": True},
                    policy={"exclude": ["ocr"]},
                ),
                path=path,
            )
            self.assertEqual(out["status"], "ok", out.get("error"))
            self.assertEqual(out["execution"]["models_loaded"], 0)
            self.assertEqual(out["result"]["page"], 5)
            self.assertEqual(
                [c["text"] for c in out["result"]["table"]["cells"]],
                [v for row in GRID for v in row],
            )
            wrong = dispatch(
                Request(capabilities=["read_page"], inputs={"table_grid": True}),
                path=path,
            )
            self.assertEqual(wrong["error"]["code"], "unsupported_combination")


@unittest.skipUnless(find_spec("av") and find_spec("numpy"), "Media extras")
class AcousticBatch(unittest.TestCase):
    def test_silent_intervals_are_identified_and_never_receive_a_vector(self):
        import numpy as np

        sample = io.BytesIO()
        tone = (np.sin(np.arange(44100) * 0.04) * 12000).astype("<i2").tobytes()
        with wave.open(sample, "wb") as stream:
            stream.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
            stream.writeframes(tone + bytes(len(tone)) + tone)

        def replay(policy, stop=3000):
            return observe_media(
                MediaEvidenceRequest(
                    source={
                        "source_id": "movie",
                        "modality": "audio",
                        "timestamp_start": 9,
                    },
                    analysis={
                        "capabilities": ["embed_acoustic"],
                        "inputs": {
                            "file_type": "wav",
                            "file_b64": b64(sample.getvalue()),
                            "media_window_ms": [0, stop],
                            "acoustic_segment_ms": 1000,
                            "acoustic_gap_policy": policy,
                        },
                    },
                )
            )

        strict = replay("reject")
        self.assertEqual(strict["status"], "error")
        self.assertEqual(strict["errors"][0]["code"], "empty_result")
        tolerant = replay("report")
        self.assertEqual(tolerant["status"], "ok")
        self.assertEqual(len(tolerant["items"]), 2)
        self.assertEqual(tolerant["coverage"]["segments"], 3)
        self.assertEqual(
            tolerant["coverage"]["gaps"],
            [
                {
                    "timestamp_start": 10,
                    "timestamp_end": 11,
                    "reason": "no_usable_signal",
                }
            ],
        )
        self.assertEqual(
            [
                item["candidate"]["source"]["timestamp_start"]
                for item in tolerant["items"]
            ],
            [9, 11],
        )
        self.assertEqual(
            replay("report", 4000)["errors"][0]["code"], "coverage_conflict"
        )
        with self.assertRaises(ValidationError):
            Inputs(acoustic_gap_policy="report")

    @unittest.skipUnless(shutil.which("ffmpeg"), "Local media fixture")
    def test_embedded_audio_and_scenes_use_the_same_source_clock(self):
        with tempfile.TemporaryDirectory() as working:
            path = Path(working) / "clock.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=black:s=128x72:r=12:d=2[a];color=white:s=128x72:r=12:d=2[b];[a][b]concat=n=2:v=1:a=0",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=440:sample_rate=44100:duration=4",
                    "-c:v",
                    "mpeg4",
                    "-c:a",
                    "aac",
                    "-threads",
                    "1",
                    path,
                ],
                check=True,
                timeout=15,
            )
            video = b64(path.read_bytes())

        def run(capability, **options):
            return observe_media(
                MediaEvidenceRequest(
                    source={
                        "source_id": "movie",
                        "modality": "video",
                        "timestamp_start": 20,
                        "timestamp_end": 24,
                    },
                    include_scene_evidence=capability == "analyze_video",
                    analysis={
                        "capabilities": [capability],
                        "policy": {"exclude": ["transcribe", "ocr", "detect_objects"]},
                        "inputs": {
                            "file_type": "mp4",
                            "file_b64": video,
                            "media_window_ms": [1500, 3500],
                            **options,
                        },
                    },
                )
            )

        audio = run("embed_acoustic", acoustic_segment_ms=500)
        self.assertEqual(audio["status"], "ok", audio.get("errors"))
        clips = [r["candidate"]["source"] for r in audio["items"]]
        self.assertEqual([s["timestamp_start"] for s in clips], [21.5, 22, 22.5, 23])
        self.assertEqual(clips[-1]["timestamp_end"], 23.5)
        visual = run("analyze_video", video_sampling="scene")
        self.assertEqual(visual["status"], "ok", visual.get("errors"))
        self.assertEqual(visual["coverage"]["source_time_origin"], 21.5)
        self.assertTrue(visual["coverage"]["window_decoding"]["reached_window_end"])
        self.assertFalse(visual["coverage"]["truncated"])
        scenes = [
            r["candidate"]["source"]
            for r in visual["items"]
            if r["candidate"]["quality"].get("interval_signal")
        ]
        self.assertEqual(
            [(s["timestamp_start"], s["timestamp_end"]) for s in scenes],
            [(21.5, 22), (22, 23.5)],
        )

    def signal(self):
        import numpy as np

        sample = io.BytesIO()
        with wave.open(sample, "wb") as stream:
            stream.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
            stream.writeframes(
                (
                    np.sin(
                        np.arange(4 * 44100)
                        * np.repeat([0.03, 0.22, 0.11, 0.08], 44100)
                    )
                    * 12000
                )
                .astype("<i2")
                .tobytes()
            )
        return b64(sample.getvalue())

    def test_same_origins_and_values_as_individual_intervals(self):
        data = self.signal()

        def run(start, stop, **opts):
            return observe_media(
                MediaEvidenceRequest(
                    source={
                        "source_id": "montage",
                        "modality": "audio",
                        "timestamp_start": 12.5,
                    },
                    analysis={
                        "capabilities": ["embed_acoustic"],
                        "inputs": {
                            "file_type": "wav",
                            "file_b64": data,
                            "media_window_ms": [start, stop],
                            **opts,
                        },
                    },
                )
            )

        batch = run(1000, 3000, acoustic_segment_ms=1000)
        self.assertEqual(batch["status"], "ok", batch.get("errors"))
        self.assertEqual(batch["coverage"]["segments"], 2)
        self.assertEqual(
            batch["items"], run(1000, 2000)["items"] + run(2000, 3000)["items"]
        )
        self.assertEqual(
            batch["items"][0]["candidate"]["source"]["timestamp_start"], 13.5
        )
        short = run(3000, 5000, acoustic_segment_ms=1000)
        self.assertEqual(short["status"], "error")
        self.assertNotIn("items", short)
        self.assertEqual(short["errors"][0]["code"], "coverage_conflict")

    def test_batch_coverage_and_boundary_validation(self):
        for interval, width in (
            (None, 100),
            ([0, 2000], 300),
            ([0, 3300], 100),
            ([0, 100], 10),
            ([0, 333], 333),
        ):
            with self.assertRaises(ValidationError):
                Inputs(media_window_ms=interval, acoustic_segment_ms=width)
        request = Inputs(media_window_ms=[5, 205], acoustic_segment_ms=100)
        intervals = [
            {"start_ms": i * 100, "end_ms": i * 100 + 100, "vector": [1] + [0] * 57}
            for i in range(2)
        ]
        result = {"dimension": 58, "duration_seconds": 0.2, "vector_windows": intervals}
        validate("embed_acoustic", result, request)
        gap = {"start_ms": 0, "end_ms": 100, "unavailable": "no_usable_signal"}
        mixed = {**result, "vector_windows": [gap, intervals[1]]}
        with self.assertRaises(PoolError):
            validate("embed_acoustic", mixed, request)
        diagnostic = request.model_copy(update={"acoustic_gap_policy": "report"})
        validate("embed_acoustic", mixed, diagnostic)
        for ambiguous in (
            {**gap, "unavailable": "decode_error"},
            {**gap, **intervals[0]},
        ):
            with self.assertRaises(PoolError):
                validate(
                    "embed_acoustic",
                    {**result, "vector_windows": [ambiguous, intervals[1]]},
                    diagnostic,
                )
        for wrong in (intervals[:1], intervals[::-1], [intervals[0]] * 2):
            with self.assertRaises(PoolError):
                validate("embed_acoustic", {**result, "vector_windows": wrong}, request)


@unittest.skipUnless(find_spec("PIL"), "Pillow")
class VisualSignature(unittest.TestCase):
    def test_signature_is_versioned_and_never_promoted_to_semantics(self):
        from PIL import Image

        image = Image.new("L", (9, 8))
        image.putdata(list(range(9)) * 8)
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        analysis = {
            "capabilities": ["image_signature"],
            "inputs": {"file_type": "png", "file_b64": b64(buf.getvalue())},
        }
        source = {"modality": "image", "source_id": "gradient"}
        out = observe_media(MediaEvidenceRequest(source=source, analysis=analysis))
        self.assertEqual(out["status"], "ok", out.get("errors"))
        item = out["items"][0]
        self.assertEqual(item["vector"], [0.125] * 64)
        candidate = item["candidate"]
        self.assertEqual(candidate["derivation"], "direct_observation")
        self.assertNotIn("text", candidate)
        self.assertIn("pillow", candidate["representation"]["revision"])
        self.assertEqual(candidate["representation"]["dimension"], 64)
        gated = observe_media(
            MediaEvidenceRequest(
                source=source,
                analysis={**analysis, "policy": {"minimum_quality": "qualified"}},
            )
        )
        self.assertEqual(gated["errors"][0]["code"], "quality_threshold")
