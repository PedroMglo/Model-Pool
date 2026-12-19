"""Reproduce the pooled radon posterior with a model-specific direct sampler."""

import argparse
import hashlib
import json
from pathlib import Path
from resource import RUSAGE_SELF, getrusage
from time import perf_counter
from zipfile import ZipFile

import numpy as np

REVISION = "91027f9cdd13b7e76283fec3f2898f59d4b83ec4"
VARIABLES = ("alpha", "beta", "sigma_y")
MEAN_LIMIT = 0.015
INTERVAL_LIMIT = 0.035
RHAT_LIMIT = 1.01


def read_fixture(directory, name):
    path = directory / (name + ".json.zip")
    with ZipFile(path) as archive:
        member = archive.getinfo(name + ".json")
        if member.file_size > 4_000_000:
            raise ValueError("PosteriorDB fixture exceeds the local bound")
        with archive.open(member) as source:
            return json.load(source), hashlib.sha256(path.read_bytes()).hexdigest()


def conditional_posterior(x, y, sigma):
    variance = sigma[:, None, None] ** 2
    precision = (x.T @ x)[None] / variance + np.eye(2)[None] / 100
    inverse = np.linalg.inv(precision)
    weighted_data = (x.T @ y)[None, :, None] / variance
    mean = inverse @ weighted_data
    return precision, inverse, weighted_data, mean


def sigma_cdf(x, y, grid):
    sigma = np.exp(grid)
    precision, _, weighted_data, mean = conditional_posterior(x, y, sigma)
    # Integrate the two normal regression coefficients conditional on sigma.
    log_pdf = (
        -(len(y) - 1) * grid
        - 0.5 * (y @ y) / sigma**2
        + 0.5 * (weighted_data.swapaxes(1, 2) @ mean).ravel()
        - 0.5 * np.linalg.slogdet(precision)[1]
        - 0.5 * sigma**2
    )
    weights = np.exp(log_pdf - np.max(log_pdf))
    cdf = np.r_[0, np.cumsum((weights[:-1] + weights[1:]) / 2)]
    return cdf / cdf[-1]


def split_rhat(chains):
    midpoint = chains.shape[1] // 2
    blocks = np.concatenate((chains[:, :midpoint], chains[:, -midpoint:]))
    within = blocks.var(axis=1, ddof=1).mean(axis=0)
    between = midpoint * blocks.mean(axis=1).var(axis=0, ddof=1)
    return np.sqrt(((midpoint - 1) * within + between) / (midpoint * within))


def run(directory, seed, draws):
    data, data_sha = read_fixture(directory, "radon_mn")
    reference, reference_sha = read_fixture(directory, "radon_mn-radon_pooled")
    model_sha = hashlib.sha256(
        (directory / "radon_pooled.stan").read_bytes()
    ).hexdigest()
    x = np.column_stack((np.ones(data["N"]), data["floor_measure"]))
    y = np.asarray(data["log_radon"])
    setup_started = perf_counter()
    grid = np.linspace(np.log(0.025), np.log(8), 8193)
    cdf = sigma_cdf(x, y, grid)
    coarse_cdf = sigma_cdf(x, y, grid[::2])
    quantiles = [0.025, 0.5, 0.975]
    stability = float(
        np.max(
            np.abs(
                np.interp(quantiles, cdf, grid)
                - np.interp(quantiles, coarse_cdf, grid[::2])
            )
        )
    )
    setup_ms = (perf_counter() - setup_started) * 1000
    started = perf_counter()
    chains = []
    for stream in np.random.SeedSequence(seed).spawn(4):
        rng = np.random.default_rng(stream)
        sigma = np.exp(np.interp(rng.random(draws), cdf, grid))
        _, covariance, _, mean = conditional_posterior(x, y, sigma)
        normal = rng.standard_normal((draws, 2, 1))
        coefficients = (mean + np.linalg.cholesky(covariance) @ normal)[:, :, 0]
        chains.append(np.column_stack((coefficients, sigma)))
    chains = np.stack(chains)
    sampling_ms = (perf_counter() - started) * 1000
    rhats = split_rhat(chains)
    comparisons = {}
    for index, name in enumerate(VARIABLES):
        observed = chains[:, :, index].ravel()
        expected = np.concatenate([chain[name] for chain in reference])
        bounds = np.quantile(observed, [0.025, 0.975])
        reference_bounds = np.quantile(expected, [0.025, 0.975])
        comparisons[name] = {
            "mean": float(observed.mean()),
            "reference_mean": float(expected.mean()),
            "credible_interval_95": bounds.tolist(),
            "reference_interval_95": reference_bounds.tolist(),
            "mean_error": float(abs(observed.mean() - expected.mean())),
            "max_endpoint_error": float(np.max(np.abs(bounds - reference_bounds))),
            "split_rhat": float(rhats[index]),
            "trace_samples": chains[:, :: max(1, draws // 80), index].tolist(),
        }
    passed = stability < 1e-4 and all(
        value["mean_error"] < MEAN_LIMIT
        and value["max_endpoint_error"] < INTERVAL_LIMIT
        and value["split_rhat"] < RHAT_LIMIT
        for value in comparisons.values()
    )
    return {
        "fixture": "radon_mn-radon_pooled",
        "source": "measured-local",
        "reference_source": "PosteriorDB reference draws",
        "revision": REVISION,
        "data_sha256": data_sha,
        "reference_sha256": reference_sha,
        "model_sha256": model_sha,
        "method": "independent conditional Gaussian draws with quadrature of log sigma",
        "numpy_version": np.__version__,
        "precision": "float64",
        "seed": seed,
        "chains": len(chains),
        "draws_per_chain": draws,
        "grid_setup_ms": setup_ms,
        "sampling_ms": sampling_ms,
        "warmup_draws": 0,
        "divergences": None,
        "independent_draws_per_second": len(chains) * draws * 1000 / sampling_ms,
        "max_log_sigma_grid_quantile_change": stability,
        "parameters": comparisons,
        "validation_passed": passed,
        "peak_process_rss_kib": getrusage(RUSAGE_SELF).ru_maxrss,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=18)
    parser.add_argument("--draws", type=int, choices=(1000, 5000, 20_000), default=5000)
    args = parser.parse_args(argv)
    result = run(args.fixtures, args.seed, args.draws)
    print(json.dumps(result, indent=2))
    return 0 if result["validation_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
