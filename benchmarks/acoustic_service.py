"""Replay the source-disjoint sound study through stdio and optional fixture PG."""

import argparse
import asyncio
import hashlib
import json
import tempfile
import time
from pathlib import Path

from benchmarks import acoustic_holdout as trial
from benchmarks import complex_databases as db
from benchmarks.campaign_report import timing
from benchmarks.crossmodal_images import as_query, record
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.parallel_qa import checked_call
from benchmarks.resource_probe import measured
from model_pool_mcp.knowledge import ProviderRegistry, compose
from model_pool_mcp.knowledge_contracts import KnowledgeRequest
from model_pool_mcp.references import grant, revoke

TABLES = {"texture": "esc10_texture_holdout_v1", "mean": "esc10_encoder_holdout_v1"}
ROUTES = {"texture": "texture", "mean": "encoder_mean"}
TAGS = {"texture": trial.annotation, "mean": lambda: trial.enc.encoding("mean")}


def check_projection(result, name, source, expected):
    if (
        len(result["items"]) != 1
        or result["coverage"]["duration_seconds"] != 5
        or result["execution"]["models_loaded"] != int(name == "mean")
    ):
        raise ValueError("Missing signal or unexpected load count")
    row = result["items"][0]
    c = row["candidate"]
    if (
        c.get("text")
        or c["derivation"] != "direct_observation"
        or any(c[k] != v for k, v in TAGS[name]().items())
        or any(c["source"][k] != v for k, v in source.items())
        or c["source"]["timestamp_end"] != 5
        or row["vector"] != expected["vector"]
    ):
        raise ValueError(f"{name} representation or location drift")
    return row


async def encode(session, folder, workspace, expected, labels):
    timings = {name: [] for name in TABLES}
    items = {}
    ids = set()
    for i, (ref, original) in enumerate(trial.sources(folder)):
        for mode, path in (
            ("aligned", original),
            ("shift_1s", trial.shift(original, workspace / "shift.wav")),
        ):
            key = f"sound-{i}-{mode}"
            source = expected[key]["mean"]["candidate"]["source"]
            if hashlib.sha256(path.read_bytes()).hexdigest() != source[
                "revision"
            ] or labels[key] != [ref["group"], ref["label"]]:
                raise ValueError("Different input or group assignment")
            items[key] = {}
            token = grant(path, ttl=180)["file_ref"]
            try:
                for name, method in ROUTES.items():
                    req = {
                        "source": source,
                        "analysis": {
                            "capabilities": ["embed_acoustic"],
                            "file_ref": token,
                            "inputs": {"acoustic_representation": method},
                            "policy": {"max_threads": 2},
                        },
                    }
                    ts = time.perf_counter()
                    out = await checked_call(session, "observe_media_v1", req)
                    timings[name].append((time.perf_counter() - ts) * 1000)
                    row = check_projection(out, name, source, expected[key][name])
                    row["candidate"]["metadata"] = {
                        f"index_for_{n}": "yes"
                        for n in range(1, 6)
                        if n != ref["group"]
                    }
                    items[key][name] = row
            finally:
                revoke(token)
            pair = {item["candidate"]["id"] for item in items[key].values()}
            if len(pair) != 1 or pair & ids:
                raise ValueError(
                    "Projection identity depends on encoder or duplicated source"
                )
            ids.update(pair)
        if (i + 1) % 5 == 0:
            print("Acoustic service original recordings", i + 1, flush=True)
    return {
        "items": items,
        "labels": labels,
        "timings": {n: timing(t) for n, t in timings.items()},
        "manifest_sha256": hashlib.sha256(trial.MANIFEST.read_bytes()).hexdigest(),
    }


async def prepare(folder):
    expected, labels, _ = trial.derive(folder)
    async with registered_mcp_session() as session:
        with tempfile.TemporaryDirectory(prefix="model-pool-audio-eval-") as directory:
            return await encode(session, folder, Path(directory), expected, labels)


def index_data(bundle):
    if (
        bundle["manifest_sha256"]
        != hashlib.sha256(trial.MANIFEST.read_bytes()).hexdigest()
    ):
        raise ValueError("Manifest drift")
    keys = {f"sound-{i}-{mode}" for i in range(50) for mode in ("aligned", "shift_1s")}
    if bundle["items"].keys() != keys or bundle["labels"].keys() != keys:
        raise ValueError("Missing or unexpected material")
    tables = {}
    profiles = {}
    for name, table in TABLES.items():
        tagging = TAGS[name]()
        route = [{"modality": "audio", "processing": tagging["embedding_processing"]}]
        profiles[table] = {"indexed": route, "queries": route}
        tables[table] = []
        for key, pair in bundle["items"].items():
            if any(pair[name]["candidate"][k] != v for k, v in tagging.items()):
                raise ValueError("Unrecognised projection")
            if key.endswith("-aligned"):
                tables[table].append(pair[name])
    return tables, profiles


def request(items, key, group, arm):
    searches = [
        {
            "id": name,
            "provider_id": TABLES[name],
            "search": {
                "strategy": "dense",
                "vector": as_query(items[key][name]),
                "pool_size": 40,
                "filters": {"metadata": {f"index_for_{group}": "yes"}},
            },
        }
        for name in arm
    ]
    if len(arm) == 1:
        return {k: v for k, v in searches[0].items() if k != "id"} | {"limit": 3}
    return {"limit": 3, "searches": searches, "fusion": "independent_rankings"}


async def controls(session, items):
    key = "sound-0-aligned"
    checks = []
    for field in ("processing", "modality", "revision", "representation_id"):
        req = request(items, key, 1, ("mean",))
        vec = req["search"]["vector"]
        if field in ("processing", "modality"):
            vec[field] = "clip_center_crop_224" if field == "processing" else "image"
        else:
            vec["representation"] = {**vec["representation"], field: "other-space"}
        checks.append(req)
    checks.append(
        {**request(items, key, 1, ("texture", "mean")), "fusion": "same_space"}
    )
    for test in checks:
        reply = await session.call_tool("knowledge_v1", {"request": test})
        out = reply.structuredContent
        if (
            reply.isError
            or not out
            or out.get("status") != "error"
            or out["errors"][0]["code"] != "representation_mismatch"
            or out.get("hits")
        ):
            raise ValueError("An incompatible request was not explicitly rejected")
    return len(checks)


def validate_hits(out, arm, eligible):
    got = []
    for hit in out["hits"]:
        c = hit["candidate"]
        key = c["id"]
        if key not in eligible or c["source"] != eligible[key]["source"]:
            raise ValueError("Out-of-group or misplaced hit")
        if len(arm) > 1:
            if (
                out["method"] != "rrf"
                or c.get("representation")
                or c.get("model")
                or len(hit["source_ranks"]) != 2
                or {
                    r["representation"]["representation_id"]: r["model"]
                    for r in hit["source_ranks"]
                }
                != {
                    TAGS[n]()["representation"]["representation_id"]: TAGS[n]()["model"]
                    for n in arm
                }
            ):
                raise ValueError("Loss of per-space attribution")
        elif any(c[k] != v for k, v in TAGS[arm[0]]().items()):
            raise ValueError("Single-space producer drift")
        got.append(key)
    if len(set(got)) != 3:
        raise ValueError("Incomplete retrieval")
    return got


async def evaluate(reader, bundle, tables, profiles):
    samples = []
    items, labels = bundle["items"], bundle["labels"]
    changed = 0
    async with registered_mcp_session(reader, tables, profiles=profiles) as session:
        rejected = await controls(session, items)
        for key, (group, label) in labels.items():
            keys = [
                k
                for k, (g, _) in labels.items()
                if k.endswith("-aligned") and g != group
            ]
            candidates = {
                items[k]["mean"]["candidate"]["id"]: items[k]["mean"]["candidate"]
                for k in keys
            }
            gold = [
                items[k]["mean"]["candidate"]["id"]
                for k in keys
                if labels[k][1] == label
            ]
            if len(candidates) != 40 or len(gold) != 4:
                raise ValueError("Incorrect comparison pool")
            for arm in trial.ARMS:
                req = request(items, key, group, arm)
                local = compose(
                    KnowledgeRequest(
                        collections=[
                            trial.enc.collection(items, key, keys, name) for name in arm
                        ],
                        limit=3,
                        fusion=req.get("fusion", "same_space"),
                    ),
                    ProviderRegistry(),
                )
                ts = time.perf_counter()
                out = await checked_call(session, "knowledge_v1", req)
                ms = (time.perf_counter() - ts) * 1000
                order = validate_hits(out, arm, candidates)
                changed += int(order != [h["candidate"]["id"] for h in local["hits"]])
                row = record(
                    "+".join(arm), key.split("-", 2)[-1], key, gold, 3, out["hits"], ms
                )
                if arm == ("texture",):
                    base = row["hit_one"]
                samples.append(
                    {
                        **row,
                        "group": group,
                        "gained": int(row["hit_one"] and not base),
                        "lost": int(base and not row["hit_one"]),
                    }
                )
    return {
        "schema_version": 1,
        "manifest_sha256": bundle["manifest_sha256"],
        "projections": {n: fn() for n, fn in TAGS.items()},
        "probes": len(items),
        "rows": sum(map(len, tables.values())),
        "verified_float32_values": sum(
            len(r["vector"]) for rows in tables.values() for r in rows
        ),
        "rejected": rejected,
        "searches": len(samples),
        "different_top_three": changed,
        "encoding": bundle["timings"],
        "encoding_resources": bundle["resources"],
        "summary": trial.summary(samples),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--folder", type=Path, help="Prepare offline with the independent WAVs"
    )
    source.add_argument(
        "--bundle", type=Path, help="Replay against the disposable fixture"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    parser.add_argument("--create-new-fixture-tables", action="store_true")
    args = parser.parse_args()
    if args.folder:
        if args.create_new_fixture_tables:
            parser.error("Preparation does not write tables")
        with measured(device=args.measure_device) as resources:
            data = asyncio.run(prepare(args.folder))
    else:
        bundle = json.loads(args.bundle.read_text())
        tables, profiles = index_data(bundle)
        reader = db.provision(db.MEDIA, tables, insert=args.create_new_fixture_tables)
        with measured(device=args.measure_device) as resources:
            data = asyncio.run(evaluate(reader, bundle, tables, profiles))
    args.output.write_text(
        json.dumps({**data, "resources": resources}, allow_nan=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
