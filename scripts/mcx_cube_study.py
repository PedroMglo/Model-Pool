"""Screen the official PMCX cube60 fixture on an already-active local RTX."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

import psutil

from model_pool_mcp.compute.local_cuda import cuda_runtime_status, probe_cuda
from model_pool_mcp.service import execution_slot


def run(photons):
    import numpy as np
    import pmcx

    def measure(count, seed):
        config = pmcx.mcxcreate("cube60")
        config.update(nphoton=count, seed=seed, isnormalized=1, outputtype="flux")
        started = perf_counter()
        result = pmcx.run(config)
        seconds = perf_counter() - started
        flux = np.asarray(result["flux"]).reshape(60, 60, 60)
        if not np.isfinite(flux).all() or np.min(flux) < 0 or np.max(flux) <= 0:
            raise ValueError("Invalid cube60 fluence-rate field")
        stats = result.get("stat") or {}
        return {
            "seed": seed,
            "photons": count,
            "wall_seconds": seconds,
            "reported_energy": {
                name: float(stats[name])
                for name in ("energyabs", "energytot", "normalizer")
                if name in stats
            },
            "depth_profile": flux.mean(axis=(0, 1), dtype=np.float64).tolist(),
        }

    samples = [measure(photons, seed) for seed in (18, 19, 20)]
    reference = measure(5 * photons, 186)
    profiles = np.asarray([sample["depth_profile"] for sample in samples])
    target = np.asarray(reference["depth_profile"])
    residual = float(np.linalg.norm(profiles.mean(0) - target) / np.linalg.norm(target))
    return {
        "fixture": "pmcx-cube60",
        "pmcx": pmcx.__version__,
        "source": "measured-local",
        "quantity": "cross-section mean normalized fluence rate",
        "units": "mm^-2 s^-1",
        "voxel_mm": 1,
        "time_gate_s": [0, 5e-9],
        "reference_source": "independent higher photon-count run with the same geometry",
        "reference": reference,
        "samples": samples,
        "depth_profile_standard_deviation": profiles.std(axis=0, ddof=1).tolist(),
        "relative_profile_residual": residual,
        "relative_profile_residual_limit": 0.25,
        "validation_passed": residual <= 0.25,
        "photons_per_second": sum(s["photons"] for s in samples)
        / sum(s["wall_seconds"] for s in samples),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", required=True, type=Path)
    parser.add_argument(
        "--photons", type=int, choices=(1_000_000, 5_000_000), default=1_000_000
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if (
        not args.home.is_dir()
        or args.output.exists()
        or not args.output.parent.is_dir()
    ):
        parser.error("Use an existing store and an unused output path")
    os.environ["MODEL_POOL_HOME"] = str(args.home.resolve())
    with execution_slot():
        if cuda_runtime_status() != "active":
            parser.exit(2, "Deferred: RTX is not passively active\n")
        device = probe_cuda()
        if (
            device.busy
            or device.free_mib < 4096
            or psutil.virtual_memory().available < 3 * 2**30
        ):
            parser.exit(
                2, "Deferred: CUDA contention or insufficient memory headroom\n"
            )
        result = run(args.photons)
    with args.output.open("x") as output:
        json.dump(
            {**result, "admitted_device": device.model_dump(mode="json")},
            output,
            indent=2,
        )
    return 0 if result["validation_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
