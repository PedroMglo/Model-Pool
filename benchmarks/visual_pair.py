"""Direct bilingual image requests using known Open Images examples."""

import asyncio
import sys
from collections import Counter

import av_pair
import open_image_source as source
from av_refs import read
from check import HERE, digest, require
from horizon_trial import save
from isolation_probe import connect
from math_titles import observe
from page_pair import query

WORK = av_pair.BASE / "visualask"
WHEEL = av_pair.BASE / "rebuilt-avtext" / av_pair.WHEEL.name
PLAN = HERE / "visual-pair-plan.json"
REPORT = HERE / "results/visual-pair.json"
POLICY = {"max_seconds": 45, "max_mib": 2048, "max_threads": 1, "max_steps": 1}
LIMIT = 60
PROMPTS = {
    "objects": {
        "en": "Identify objects in the image.",
        "pt": "Identifica os objetos na imagem.",
    },
    "visual": {
        "en": "Visual search in this image.",
        "pt": "Pesquisa visual desta imagem.",
    },
}
N = 32


def pin():
    info = read(source.FILES)
    require(source.inventory() == info, "Image inventory")
    sha = read(HERE / "results/offline-avtext.json")["installation"]["candidate"][
        "wheel"
    ]
    return {
        **av_pair.environment(WHEEL, sha, ("clip-int8", "yolos-int8")),
        "files": {
            f: digest(HERE / f)
            for f in (
                "visual_pair.py",
                "visual_score.py",
                "av_refs.py",
                "open_image_source.py",
                "open_image_score.py",
                "open_box_score.py",
                "open_boxes.py",
                "open-boxes-plan.json",
                "coco_score.py",
                "coco_errors.py",
                "paired.py",
                "../examples/box_review.py",
            )
        },
        "dataset": digest(source.FILES),
        "sample": [
            [k, h] for k, h in sorted(info["images"].items(), key=lambda x: x[1])[:N]
        ],
        "prompts": PROMPTS,
        "query": "a photo of a person",
        "policy": POLICY,
        "case_seconds": LIMIT,
        "design": "Diagnostic on known images in ascending JPEG SHA256 order. Alternate task and language order. Seal all predictions before scoring. YOLOS micro F1 at IoU 0.5 on explicit shared categories with crowd control, ignoring unassessed predictions. Report external duplicate filter separately. CLIP nearest other image by cosine, first hash for ties. Compare count sharing a positive human class against first other by hash. Keep the text query constant and report pairwise person ranking only on explicit human labels. No promotion.",
    }


def jobs(spec):
    for i, (k, h) in enumerate(spec["sample"]):
        path = source.ROOT / "photos" / (k + ".jpg")
        require(digest(path) == h, "Photo")
        for arm in ("objects", "visual") if i % 2 else ("visual", "objects"):
            for lang in ("en", "pt") if i % 2 else ("pt", "en"):
                yield (
                    [i, arm, lang],
                    path,
                    spec["prompts"][arm][lang],
                    ({"query": spec["query"]} if arm == "visual" else {}),
                )


async def run(spec):
    require(spec == read(PLAN), "Plan drift")
    events = WORK / "events"
    require(not events.exists(), "Existing predictions")
    files = {}
    with observe(events):
        async with connect({}, [str(HERE.parent), "private_media_marker"]) as client:
            for key, path, prompt, inputs in jobs(spec):
                async with asyncio.timeout(LIMIT):
                    row = await query(client, prompt, path, inputs, POLICY, LIMIT)
                name = "-".join(map(str, key)) + ".json"
                save(WORK / name, {"key": key, "input": digest(path), **row})
                files[name] = digest(WORK / name)
                print(name, flush=True)
    counts = Counter(events.read_text().splitlines())
    require(
        counts == {"started": 4 * N + 1, "worker": 4 * N, "server": 1}
        and spec == pin(),
        "Observer or drift",
    )
    save(WORK / "commit.json", {"plan": digest(PLAN), "events": counts, "files": files})


if __name__ == "__main__":
    spec = pin()
    if sys.argv[1:] == ["pin"]:
        save(PLAN, spec)
    else:
        require(sys.argv[1:] == ["run"], "Action")
        asyncio.run(run(spec))
