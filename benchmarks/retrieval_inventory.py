"""Audit only remote metadata for R04, R05 and C04."""

import json
import re
from pathlib import Path

from check import HERE, LOCK, digest, require, verify

DATA = HERE.parent / "artifacts/benchmarks/v1"
TASKS = {
    "apps",
    "synthetic-text2sql",
    "codefeedback-st",
    "codefeedback-mt",
    "CodeSearchNet-ccr",
    "codetrans-contest",
    "codetrans-dl",
    "cosqa",
    "CodeSearchNet",
    "stackoverflow-qa",
}


def coir(path):
    records = {}
    for entry in json.loads(path.read_text()):
        name = entry["id"].removeprefix("CoIR-Retrieval/")
        if name not in TASKS:
            continue
        require(
            not entry["private"] and not entry["gated"] and not entry["disabled"],
            "Access",
        )
        info = entry["cardData"]
        splits = {
            x["config_name"]: {s["name"]: s["num_examples"] for s in x["splits"]}
            for x in info["dataset_info"]
        }
        configs = {}
        for key in splits:
            if key != "default" and not key.endswith("-qrels"):
                continue
            prefix = key.removesuffix("qrels") if key != "default" else ""
            configs[prefix.rstrip("-") or "default"] = {
                "corpus": sum(splits[prefix + "corpus"].values()),
                "queries": sum(splits[prefix + "queries"].values()),
                "test_relations": splits[key]["test"],
            }
        require(configs and name not in records, "Configuration")
        records[name] = {
            "revision": entry["sha"],
            "license": info.get("license"),
            "configs": configs,
        }
        if name == "CodeSearchNet-ccr":
            records[name]["unpaired_corpus"] = splits["corpus"]
    require(records.keys() == TASKS, "Missing task")
    return {
        "metadata": digest(path),
        "source": "https://huggingface.co/CoIR-Retrieval/datasets",
        "tasks": records,
    }


def products(path):
    html = path.read_text()
    urls = re.findall(
        r'href="(https://data\.dws\.informatik\.uni-mannheim\.de/[^"]+?/(?:20|50|80)pair\.zip)"',
        html,
    )
    require(len(set(urls)) == 3 and "4,500" in html, "Pair files")
    return {
        "source": "https://webdatacommons.org/largescaleproductcorpus/wdc-products/",
        "page": digest(path),
        "license": None,
        "pair_archives": sorted(set(urls)),
        "declared_test_pairs_per_setting": 4500,
        "settings": 9,
    }


def software(path):
    meta = json.loads(path.read_text())
    require(meta["id"] == "SWE-bench/SWE-bench_Lite", "Edition")
    files = {}
    for x in meta["siblings"]:
        k = x["rfilename"]
        if k.endswith(".parquet"):
            files[k] = x["lfs"]
    card = meta["cardData"]
    counts = {s["name"]: s["num_examples"] for s in card["dataset_info"]["splits"]}
    require(counts == {"dev": 23, "test": 300} and len(files) == 2, "Lite scope")
    return {
        "source": meta["id"],
        "metadata": digest(path),
        "revision": meta["sha"],
        "license": card.get("license"),
        "splits": counts,
        "files": files,
    }


if __name__ == "__main__":
    verify()
    result = {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "data_acquired": False,
        "R04": coir(DATA / "R04/list.json"),
        "R05": products(DATA / "R05/page.html"),
        "C04": software(DATA / "C04/metadata.json"),
    }
    print(json.dumps(result, sort_keys=True, indent=2))
