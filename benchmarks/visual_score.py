"""Evaluate the two image tasks separately on sealed ask results."""

import math

import open_box_score as boxes
import visual_pair as trial
from av_refs import read
from check import HERE, digest, require
from horizon_trial import save
from open_image_score import truth
from page_pair import trace
from PIL import Image, ImageOps

from model_pool_mcp.qualification import seal


def ranking(vectors, positives):
    def cosine(a, b):
        return sum(x * y for x, y in zip(a, b, strict=True)) / (
            math.hypot(*a) * math.hypot(*b)
        )

    require(len(vectors) == len(positives) > 1, "Population")
    nearest = control = 0
    for i, vector in enumerate(vectors):
        others = [j for j in range(len(vectors)) if j != i]
        j = max(others, key=lambda j: cosine(vector, vectors[j]))
        nearest += bool(positives[i] & positives[j])
        control += bool(positives[i] & positives[others[0]])
    return {
        "shared": nearest,
        "control": control,
        "n": len(vectors),
        "unlabelled": positives.count(set()),
    }


def person(scores, labels, negatives):
    yes = [v for v, p in zip(scores, labels, strict=True) if "person" in p]
    no = [v for v, p in zip(scores, negatives, strict=True) if "person" in p]
    return {
        "positive": len(yes),
        "negative": len(no),
        "pairs": len(yes) * len(no),
        "wins": sum(a > b for a in yes for b in no),
        "ties": sum(a == b for a in yes for b in no),
    }


def extract(spec, lock):
    groups = {k: {lang: [] for lang in prompts} for k, prompts in trial.PROMPTS.items()}
    detections = {}
    vectors = []
    scores = []
    seen = {}
    for key, path, _, _ in trial.jobs(spec):
        i, arm, lang = key
        name = "-".join(map(str, key)) + ".json"
        p = trial.WORK / name
        require(digest(p) == lock["files"][name], "Prediction digest")
        row = read(p)
        k, h = spec["sample"][i]
        require(key == row["key"] and row["input"] == h, "Prediction order")
        cap = "detect_objects" if arm == "objects" else "embed_image"
        stats = trace(row, lang, arm, [cap])
        out = row["out"]
        r = out.get("result") or {}
        code = out.get("error", {}).get("code")
        if out["status"] != "ok":
            require(
                arm == "objects"
                and not r
                and out["status"] in ("error", "abstain")
                and code == "empty_result"
                and out["failure_trace"]["code"] == code,
                "Unexpected refusal",
            )
            stats["trace"] = seal(out["failure_trace"])
        else:
            require(
                out["evidence"][-1]["capability"] == cap and stats["loads"] == 1,
                "Missing model",
            )
            if arm == "objects":
                require(r["objects"], "Empty detection")
            else:
                v = r["vector"]
                require(
                    len(v) == r["dimension"] == 512
                    and abs(math.hypot(*v) - 1) < 1e-5
                    and -1 <= r["similarity"] <= 1,
                    "Invalid vector",
                )
        signature = seal([out["status"], code, r])
        require(seen.setdefault((i, arm), signature) == signature, "Language parity")
        groups[arm][lang].append(
            {**stats, "key": key, "result": signature, "error": code}
        )
        if lang == "pt":
            if arm == "objects":
                with Image.open(path) as im:
                    require(ImageOps.exif_transpose(im).size == im.size, "Orientation")
                    detections[k] = {
                        "dimensions": im.size,
                        "objects": r.get("objects", []),
                    }
            else:
                vectors.append(r["vector"])
                scores.append(r["similarity"])
    return groups, detections, vectors, scores


def main():
    spec = read(trial.PLAN)
    lock = read(trial.WORK / "commit.json")
    require(
        spec == trial.pin()
        and lock["plan"] == digest(trial.PLAN)
        and len(lock["files"]) == 4 * trial.N,
        "Seal",
    )
    groups, rows, vectors, scores = extract(spec, lock)
    previous = read(HERE / "open-boxes-plan.json")
    require(
        previous["dataset"] == spec["dataset"]
        and digest(boxes.trial.BOXES) == previous["annotations"]["sha256"],
        "Box annotations",
    )
    keys = [k for k, _ in spec["sample"]]
    targets, negatives, total = boxes.references(set(keys), previous)
    labels = truth(spec["sample"])
    result = boxes.summarize(rows, targets, negatives, False)
    summary = {
        "boxes": {
            "counts": result["counts"],
            "raw": result["raw"]["micro"],
            "filtered": result["filtered"]["micro"],
            "annotations": total,
        },
        "retrieval": ranking(vectors, labels),
        "person": person(scores, labels, [negatives[k] for k in keys]),
    }
    save(
        trial.REPORT,
        {"lock": lock, "groups": groups, "summary": summary, "promotion": False},
    )
    print(summary)


if __name__ == "__main__":
    main()
