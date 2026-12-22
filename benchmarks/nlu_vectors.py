"""NLU++ supplement. Text-only lookup matrices. No test annotation in a model input."""

import hashlib
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import bitext
import numpy as np
import title_vectors as vectors
from check import HERE, LOCK, digest, require, verify
from delivery import tree
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

import model_pool_mcp
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/nlupp"
WORK = ROOT / "vectors"
PLAN = HERE / "nlu-vectors-plan.json"
DELIVERY = HERE / "results/delivery-rankbound.json"
SIZES = {"banking": 2071, "hotels": 1009}
REV = "57ec275d8078af65b7731c2a98be812d844a6d6b"
JOBS = 6
SECONDS = 900


def inventory():
    require(
        digest(ROOT / "tree.json")
        == "9890580df55dbc68ea8a8b44c92978bee5d6064c0ff77b3251f77e3a9fa4e6e5",
        "Tree",
    )
    data = read(ROOT / "tree.json")
    require(
        not data["truncated"]
        and data["sha"] == "05eb3f1c7b43a6e1f2b8576b882115423e9031e3",
        "Revision",
    )
    entries = {r["path"]: r for r in data["tree"]}
    mapping = {"LICENSE": "LICENSE", "README.md": "nlupp/README.md"}
    for domain in SIZES:
        for i in range(20):
            name = f"{domain}/fold{i}.json"
            mapping[name] = "nlupp/data/" + name
    hashes = {}
    for name, key in mapping.items():
        raw = (ROOT / name).read_bytes()
        item = entries[key]
        require(
            item["type"] == "blob"
            and len(raw) == item["size"]
            and hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
            == item["sha"],
            "Source blob",
        )
        hashes[name] = digest(ROOT / name)
    return hashes


def plan():
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "intent-review", "Consumer")
    install = Path(model_pool_mcp.__file__).parent
    require(
        install.is_relative_to(Path(sys.prefix))
        and tree(install) == read(DELIVERY)["package"],
        "Installation",
    )
    with bitext.store(vectors.NAMES):
        for k in vectors.NAMES:
            row = verify_artifacts(k)
            require(
                row["status"] == "ok" and row["revision"] == bitext.PINS[k], "Provider"
            )
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "delivery": digest(DELIVERY),
        "engine": engine,
        "providers": {k: bitext.PINS[k] for k in vectors.NAMES},
        "network": network(),
        "python": sys.version,
        "numpy": np.__version__,
        "hardware": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "source": "PolyAI-LDN/task-specific-datasets, NLU++, Casanueva et al., 2022, CC BY 4.0. English. Private adaptation to multi-intent retrieval. No slot extraction.",
        "revision": REV,
        "files": inventory(),
        "sizes": SIZES,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "nlu_vectors.py",
                "bitext.py",
                "title_vectors.py",
                "title_rank.py",
                "delivery.py",
                "check.py",
                "disconnected_trial.py",
                "horizon_trial.py",
                "squad_context.py",
                "entity_validation.py",
                "retrieval_diagnostic.py",
                "faquad_score.py",
            )
        },
        "jobs": JOBS,
        "seconds": SECONDS,
        "prompts": vectors.PROMPTS,
        "policy": vectors.POLICY,
        "design": "Each text once in each role per provider, independent of labels. Private MCP stdio preview and analyze in batches of 16. PT, EN ask and CLI on both ends per role and provider. No retry. Precompute embeddings only. Freeze scoring and search before ranking. No model changes.",
        "split": "Official large, consecutive test pairs of folds 0-1 through 18-19, other eighteen as support, within domain. Keep all test rows. Remove normalized text duplicates of test from support, coalesce duplicates and drop conflicting annotations from support. Never consult test intents for its own prediction.",
        "comparison": "Exact nonempty set precision and coverage per domain, separately for multiple intents. Score omissions, spurious intents, micro F1 and loss at price ten. Compare BM25, E5, MiniLM, every pair and triple. Equal weights RRF, top 16 lists and majority per intent among first three, plus corroboration and unanimous controls. Primary human review: majority per intent among first three from each provider, withhold unless all three providers agree on identical nonempty set. Compare with every single majority and unanimous control. No automatic decision. No empty-set successes.",
        "criterion": "Require >=98% exact precision, >=30% coverage, lower loss than withholding and strictly positive lower endpoint on paired savings vs every individual rule in each domain. 2000 descriptive resamples of paired test folds, seed 20261218. Report qualified controls, ablations and multi-intent subgroup. No promotion or cross-source inference.",
        "budget": "One shared build 900 s, search including MCP fusion and audit 900 s, scoring including replay 900 s. 2700 s total for all variants across both domains. Charge full build to comparisons, no end-to-end single arm latency claim.",
    }


def rows():
    out = {}
    for domain, n in SIZES.items():
        records = []
        for i in range(20):
            fold = read(ROOT / domain / f"fold{i}.json")
            require(isinstance(fold, list) and fold, "Fold")
            for j, item in enumerate(fold):
                text = item["text"].strip()
                require(0 < len(text) <= 900, "Text")
                records.append((seal([domain, i, j]), domain, i, j, text))
        require(len(records) == n, "Count")
        out.update({k: (d, i, j, text) for k, d, i, j, text in records})
    require(len(out) == sum(SIZES.values()), "IDs")
    return dict(sorted(out.items()))


def parts():
    return {
        role: {k: v[-1] for k, v in rows().items()} for role in ("passage", "query")
    }


def lane(items):
    with patch.object(vectors, "WORK", WORK):
        vectors.execute(items)


def run():
    start = time.monotonic()
    require(plan() == read(PLAN), "Build plan")
    items = list(enumerate(vectors.batches(parts())))
    WORK.mkdir(mode=0o700)
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(lane, [items[i::JOBS] for i in range(JOBS)]))
    hashes = [digest(WORK / f"{i}.json") for i, _ in items]
    require(
        plan() == read(PLAN) and time.monotonic() - start <= SECONDS,
        "Build drift or budget",
    )
    save(
        WORK / "seal",
        {"plan": digest(PLAN), "hashes": hashes, "seconds": time.monotonic() - start},
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--pin"]:
        save(PLAN, plan())
    elif sys.argv[1:] == ["--run"]:
        run()
    else:
        raise SystemExit(2)
