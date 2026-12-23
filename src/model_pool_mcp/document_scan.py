"""Experimental native-first PDF page triage and scan diagnostics."""

import io
import re
import subprocess
from statistics import median

from .errors import PoolError
from .media import recognize

MIN_RASTER_AREA = 0.08


def raster_profile(page):
    from pypdfium2 import raw

    width, height = page.get_size()
    total = width * height
    regions = []
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]):
        left, bottom, right, top = obj.get_bounds()
        area = max(0, right - left) * max(0, top - bottom)
        if area < MIN_RASTER_AREA * total:
            continue
        x, y = obj.get_px_size()
        regions.append(round(72 * min(x / (right - left), y / (top - bottom))))
        if len(regions) > 256:
            raise PoolError("input_limit", "Too many raster regions on page")
    return regions


def orientation(image, directory):
    png = io.BytesIO()
    image.save(png, format="PNG")
    command = [
        "tesseract",
        "stdin",
        "stdout",
        "--tessdata-dir",
        directory,
        "-l",
        "osd",
        "--psm",
        "0",
        "--dpi",
        "200",
    ]
    try:
        out = subprocess.run(
            command, input=png.getvalue(), capture_output=True, timeout=6, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    turn = re.search(rb"^Rotate: (0|90|180|270)$", out.stdout, re.MULTILINE)
    confidence = re.search(
        rb"^Orientation confidence: ([0-9.]+)$", out.stdout, re.MULTILINE
    )
    if out.returncode or turn is None or confidence is None:
        return None
    return {"rotate_clockwise": int(turn[1]), "score": float(confidence[1])}


def skew_estimate(image):
    """Estimate small text-line tilt by comparing horizontal projection profiles."""
    gray = image.convert("L")
    gray.thumbnail((420, 420))
    ink = gray.point(lambda v: 255 if v < 150 else 0)
    width, height = ink.size
    if sum(ink.getdata()) < width * height * 255 * 0.004:
        return None

    def energy(angle):
        pixels = ink.rotate(angle, fillcolor=0).tobytes()
        return sum(
            sum(pixels[start : start + width]) ** 2
            for start in range(0, len(pixels), width)
        )

    baseline = energy(0)
    angles = list(range(-5, 6))
    scores = [energy(angle) for angle in angles]
    best = max(range(len(scores)), key=scores.__getitem__)
    if scores[best] < 1.15 * baseline or best in (0, len(scores) - 1):
        return None
    if scores[best] < 1.03 * median(scores):
        return None
    return angles[best]


def scan_page(job, page, native, page_count):
    dpi = raster_profile(page)
    kind = (
        ("hybrid_candidate" if dpi else "native")
        if native
        else ("scanned_candidate" if dpi else "no_native_text")
    )
    native_quality = (
        not native or "\ufffd" in native or not any(c.isalnum() for c in native)
    )
    quality = {
        "page_rotation": page.get_rotation(),
        "estimated_image_dpi": dpi,
        "orientation": None,
        "skew_correction_deg": None,
        "flags": ["low_image_resolution"] if dpi and min(dpi) < 150 else [],
    }
    needs_ocr = (
        kind != "native"
        or native_quality
        or job.get("options", {}).get("include_image_text")
    )
    text, method = native, "pdfium_text"
    if native and native_quality:
        quality["flags"].append("suspect_native_text")
    if needs_ocr:
        directory = job["providers"].get("ocr")
        if not directory:
            raise PoolError("model_unavailable", "Page requires admitted OCR provider")
        width, height = page.get_size()
        image = page.render(scale=min(3, 2400 / max(width, height))).to_pil()
        job["used"] = ["ocr"]
        detected = orientation(image, directory)
        quality["orientation"] = detected
        if detected is None or detected["score"] < 15:
            quality["flags"].append("orientation_uncertain")
        elif detected["rotate_clockwise"]:
            quality["flags"].append("orientation_corrected")
            image = image.rotate(
                -detected["rotate_clockwise"], expand=True, fillcolor="white"
            )
        tilt = skew_estimate(image)
        quality["skew_correction_deg"] = tilt
        if tilt is not None:
            quality["flags"].append("possible_skew")
        try:
            raster = recognize(image, directory, job["language"], limit=100001)
        except (OSError, subprocess.SubprocessError) as exc:
            raise PoolError("ocr_failure", "Tesseract failed or timed out") from exc
        if len(raster) > 100000:
            raise PoolError("output_limit", "OCR page exceeds text limit")
        if not raster:
            quality["flags"].append("ocr_no_text")
        if native:
            known = {" ".join(line.split()) for line in native.splitlines()}
            more = [
                line
                for line in raster.splitlines()
                if " ".join(line.split()) not in known
            ]
            if more:
                text = "\n".join([native, *more])
                method = "pdfium_text_and_tesseract"
        else:
            text, method = raster, "tesseract"
    if not text.strip():
        raise PoolError("empty_document", "No text recovered from selected page")
    if len(text) > 100000:
        raise PoolError("output_limit", "Combined page exceeds text limit")
    return {
        "schema_version": 1,
        "method": method,
        "page": job["inputs"]["page"],
        "pages": page_count,
        "page_kind": kind,
        "text": text,
        "truncated": False,
        "ocr_attempted": bool(needs_ocr),
        "quality": quality,
        "limitations": [
            "Image area, DPI, orientation and skew estimates are heuristic.",
            "Full-page OCR can duplicate native content or miss text within images.",
        ],
    }
