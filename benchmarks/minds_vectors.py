"""Frozen bilingual full-population transcription retrieval. No target labels."""

import json
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import banking_vectors as base
import title_vectors as vectors
from check import HERE, digest, require
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/minds"
WORK = ROOT / "vectors"
PLAN = HERE / "minds-vectors-plan.json"
SIZES = {"pt-PT": 604, "en-US": 563}
FILES = {
    "en-US/train-00000-of-00001.parquet": "37004471dc896ce20771b3fdda0ee8fb33ec7a030fb4e2fd047c561ec0a1ee30",
    "pt-PT/train-00000-of-00001.parquet": "b2a62e1cf0fefc1ce7f0045fb3991b1ccb0f0b5b394c490ce05e8878a15a0cb1",
    "README.md": "3dd23ca4c7834f66ca043847996dbd7c9ca34c846749d86431a9fa19898f4f88",
}


def column(field):
    rows = {}
    for locale, size in SIZES.items():
        name = locale + "/train-00000-of-00001.parquet"
        require(digest(ROOT / "in" / name) == FILES[name], "Input")
        version, data = json.loads(
            subprocess.check_output(
                [
                    ROOT.parent / "Q05/reader/bin/python",
                    "-I",
                    HERE / "minds_read.py",
                    locale,
                    field,
                ],
                timeout=60,
            )
        )
        require(version == "26.0.1" and len(data) == size, "Partition")
        rows.update({f"{locale}/{i}": v for i, v in enumerate(data)})
    return {i: rows[i] for i in sorted(rows, key=seal)}


def inventory():
    network()
    require(digest(ROOT / "in/README.md") == FILES["README.md"], "Card")
    texts = {i: t.strip() for i, t in column("transcription").items()}
    require(all(0 < len(t) <= 461 for t in texts.values()), "Transcripts")
    return {"passage": texts, "query": texts}


def fold(t):
    return int(seal(["minds14", base.normalize(t)]), 16) % 5


def withheld():
    return sorted(range(14), key=lambda k: seal(["minds14-outside", k]))[:3]


def plan(parts):
    common = base.plan(parts)
    del common["overlap"]
    return {
        **common,
        "files": FILES,
        "delivery": digest(HERE / "results/delivery-openset.json"),
        "prior": digest(HERE / "results/clinc.json"),
        "helpers": {
            **common["helpers"],
            **{k: digest(HERE / k) for k in ("minds_vectors.py", "minds_read.py")},
        },
        "source": "PolyAI MInDS-14, Gerz et al. CC BY 4.0, supplied speech transcripts. No audio decoding or translation. Research only.",
        "revision": "40ce77cb32a384e4d50a568e1ec39ac804019d33",
        "execution": "All 1167 train records, both roles once per model. Preview and analyze in multilingual batches with PT/EN diagnostic ask and CLI at endpoints. No labels passed to any model. No validation or threshold tuning.",
        "folds": seal([fold(t) for t in parts["query"].values()]),
        "withheld": withheld(),
        "locales": SIZES,
        "budget": "One shared build up to 3600s with seven lanes. Score rankings and ballots for both catalogues within 1200s. Full build charged per case, amortized also reported. Independent transport replay charged separately. No retries.",
        "ranking": "Five fixed folds by normalized transcript. Each row serves as test exactly once. Within language use only examples from other folds. Remove 3 hashed categories from support for open catalogue. Secondary closed catalogue preserves all categories. Omit repeated or conflicting ballots as in BANKING77. No tuning on this dataset.",
        "primary": "Compare reserved unanimous against merged BM25+E5 unanimity and each single on open catalogue. Cost 10 per incorrect and 1 per withheld supported request. Require 98% precision with coverage, fewer false outside proposals than cascade, strictly positive paired 95% cost savings vs BM25+E5 and each single in both languages before replication. No automatic qualification.",
        "secondary": "Compare 19 previous rules with closed catalogue, cascade, BM25+MiniLM and consensus. Cost sensitivity at 1 and 50. Report separate PT and EN. Bootstrap true intents not speakers, 2000 draws. The two languages are one source. Freeze evaluator before ranking.",
    }


def lane(items):
    dispatch = vectors.call
    cli = vectors.transport.cli

    async def invoke(session, tool, args):
        if tool in ("preview", "analyze"):
            args = {"request": {**args["request"], "language": "multilingual"}}
        return await dispatch(session, tool, args)

    def multi_cli(req):
        return cli({**req, "language": "multilingual"})

    with (
        patch.object(vectors, "call", invoke),
        patch.object(vectors.transport, "cli", multi_cli),
        patch.object(base, "WORK", WORK),
    ):
        base.lane(items)


def audit(parts):
    with patch.multiple(base, WORK=WORK, PLAN=PLAN):
        return base.audit(parts)


def main(action):
    start = time.monotonic()
    parts = inventory()
    pin = plan(parts)
    if action == "pin":
        save(PLAN, pin)
        return
    require(action == "run" and read(PLAN) == pin, "Plan")
    items = list(enumerate(vectors.batches(parts)))
    WORK.mkdir(mode=0o700)
    workers = pin["jobs"]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        list(pool.map(lane, [items[i::workers] for i in range(workers)]))
    require(plan(inventory()) == pin, "Final drift")
    hashes = [digest(WORK / f"{i}.json") for i, _ in items]
    elapsed = time.monotonic() - start
    require(elapsed <= vectors.SHARED_SECONDS, "Deadline")
    save(WORK / "seal", {"plan": digest(PLAN), "hashes": hashes, "seconds": elapsed})


if __name__ == "__main__":
    main(sys.argv[1])
