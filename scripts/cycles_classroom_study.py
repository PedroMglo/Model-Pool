"""Blender background script for a fixed-frame Classroom study."""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from resource import RUSAGE_SELF, getrusage
from time import perf_counter

import bpy


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("cpu", "CUDA", "OPTIX"), default="cpu")
    parser.add_argument("--samples", type=int, choices=(4, 16, 64, 128), required=True)
    parser.add_argument(
        "--width", type=int, choices=(320, 640, 1280, 2048, 2816), default=320
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    output = args.output.resolve()
    if output.exists() or output.with_suffix(".json").exists():
        parser.error("Choose an unused output path")
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    if args.backend == "cpu":
        scene.cycles.device = "CPU"
    else:
        preferences = bpy.context.preferences.addons["cycles"].preferences
        preferences.compute_device_type = args.backend
        preferences.refresh_devices()
        devices = [
            device for device in preferences.devices if device.type == args.backend
        ]
        if len(devices) != 1:
            raise RuntimeError("The exact requested device is unavailable")
        for device in preferences.devices:
            device.use = device == devices[0]
        scene.cycles.device = "GPU"
    scene.frame_set(1)
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 4
    width, height = args.width, args.width * 9 // 16
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.use_border = False
    scene.cycles.seed = 18
    scene.cycles.samples = args.samples
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.filepath = str(output)
    with Path(bpy.data.filepath).open("rb") as source:
        scene_hash = hashlib.file_digest(source, "sha256").hexdigest()
    started = perf_counter()
    result = bpy.ops.render.render(write_still=True)
    elapsed = perf_counter() - started
    if "FINISHED" not in result or not output.is_file():
        raise RuntimeError("Cycles did not produce the requested image")
    with output.open("rb") as image:
        image_hash = hashlib.file_digest(image, "sha256").hexdigest()
    summary = {
        "source": "measured-local",
        "fixture": "classroom-cc0-frame1-v1",
        "blender": bpy.app.version_string,
        "backend": args.backend,
        "scene_sha256": scene_hash,
        "image_sha256": image_hash,
        "image": output.name,
        "frame": 1,
        "camera": scene.camera.name,
        "seed": 18,
        "width": width,
        "height": height,
        "samples": args.samples,
        "frame_seconds_through_png": elapsed,
        "samples_per_pixel_per_minute": args.samples * 60 / elapsed,
        "peak_process_rss_kib": getrusage(RUSAGE_SELF).ru_maxrss,
        "cpu_affinity": sorted(os.sched_getaffinity(0)),
    }
    with output.with_suffix(".json").open("x") as file:
        json.dump(summary, file, indent=2)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
