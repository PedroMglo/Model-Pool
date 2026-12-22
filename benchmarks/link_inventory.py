"""Static transfer population. No imported candidate code or selected by scores."""

from unittest.mock import patch

import api_search
import orphan_inventory as prior
from check import HERE, require

from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/linkpolicy"
CANDIDATES = {
    "docx": ("python_docx-1.2.0", "MIT", "licenses/LICENSE"),
    "pptx": ("python_pptx-1.0.2", "MIT", "LICENSE"),
    "networkx": ("networkx-3.7", "BSD-3-Clause", "licenses/LICENSE.txt"),
    "PIL": ("pillow-11.3.0", "MIT-CMU", "licenses/LICENSE"),
    "anyio": ("anyio-4.16.0", "MIT", "licenses/LICENSE"),
    "pydantic": ("pydantic-2.14.4", "MIT", "licenses/LICENSE"),
    "pygments": ("pygments-2.21.0", "BSD-2-Clause", "licenses/LICENSE"),
    "click": ("click-8.5.1", "BSD-3-Clause", "licenses/LICENSE.txt"),
    "requests": ("requests-2.34.2", "Apache-2.0", "licenses/LICENSE"),
    "httpx": ("httpx-0.29.0", "BSD-3-Clause", "licenses/LICENSE.md"),
    "scipy": ("scipy-1.18.1", "BSD-3-Clause", "LICENSE.txt"),
}
TRACKS = ("complete", "missing", "decoys")


def inventory():
    original = set(prior.PACKAGES)
    with (
        patch.object(prior, "PACKAGES", {**prior.PACKAGES, **CANDIDATES}),
        patch.object(prior, "CAP", 60),
    ):
        manifest, items, gold = prior.inventory()
    _, blocks = api_search.groups()
    old = {x for block in blocks for record in block for x in record[2:]}
    tasks = {}
    answers = {}
    for name in CANDIDATES:
        docs, codes = items[name]
        if len(docs) < 60 or len(tasks) >= 6:
            continue
        require(not old.intersection(docs + codes), "Overlap with API replay")
        query_ids = sorted(range(60), key=lambda i: seal(["query", docs[i]]))[:48]
        targets = [gold[name][i] for i in query_ids]
        ordered = sorted(targets, key=lambda j: seal(["source", codes[j]]))
        retained = [j for rank, j in enumerate(ordered) if rank % 4]
        decoys = sorted(
            retained + [j for j in range(60) if j not in targets],
            key=lambda j: seal(["source", codes[j]]),
        )
        tasks[name] = (
            [docs[i] for i in query_ids],
            {
                k: [codes[j] for j in indices]
                for k, indices in zip(TRACKS, (ordered, retained, decoys), strict=True)
            },
        )
        answers[name] = {
            k: [indices.index(t) if t in indices else None for t in targets]
            for k, indices in zip(TRACKS, (ordered, retained, decoys), strict=True)
        }
    return {k: v for k, v in manifest.items() if k not in original}, tasks, answers


if __name__ == "__main__":
    from horizon_trial import save

    manifest, tasks, _ = inventory()
    print({k: v["used"] for k, v in manifest.items()}, list(tasks))
    save(ROOT / "inventory.json", manifest)
