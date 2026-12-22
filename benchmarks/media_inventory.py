"""Audit M03-M05 public inventories. No video, transcription or inference."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify

DATA = HERE.parent / "artifacts/benchmarks/v1"
SOURCES = {
    "M03": ("jayleicn/moment_detr", "b7e553ac3b0c898ee6b85e03ee507c064eab89ca"),
    "M04": ("andererka/MaViLS", "b3c55a869a24a8f3f3881aa3e89fea9b1c81c0ad"),
    "M05": ("Yale-LILY/QMSum", "83d7768c1f2b4dfeb091385d3dc7e239b8e5bb7e"),
}
AMI = DATA / "M05/ami_public_manual_1.6.2.zip"
AMI_HASH = "b56e5babb2496b8795deeeda7e71178d7fbc9963f94276cf2a3f4b56ebbc9f9d"
EXCEPTIONS = ("ES2008b", "ES2016c", "TS3006c")


def git_blob(data):
    return hashlib.sha1(
        b"blob %d\0" % len(data) + data, usedforsecurity=False
    ).hexdigest()


def tree(key):
    repo, rev = SOURCES[key]
    folder = DATA / key
    commit = json.loads((folder / "commit.json").read_text())
    manifest = json.loads((folder / "tree.json").read_text())
    require(
        commit["sha"] == manifest["sha"] == rev
        and not manifest["truncated"]
        and commit["commit"]["tree"]["url"].startswith(
            f"https://api.github.com/repos/{repo}/"
        ),
        "Revision",
    )
    # Verify the full tree against the commit, including nested directory objects.
    folders = defaultdict(list)
    for entry in manifest["tree"]:
        path = Path(entry["path"])
        folders[path.parent].append((path.name, entry))
    for folder, children in folders.items():
        data = b""
        for name, node in sorted(
            children, key=lambda x: x[0] + ("/" if x[1]["type"] == "tree" else "")
        ):
            data += (
                node["mode"].lstrip("0").encode()
                + b" "
                + name.encode()
                + b"\0"
                + bytes.fromhex(node["sha"])
            )
        expected = (
            commit["commit"]["tree"]["sha"]
            if folder == Path(".")
            else next(x["sha"] for x in manifest["tree"] if x["path"] == str(folder))
        )
        require(
            hashlib.sha1(
                b"tree %d\0" % len(data) + data, usedforsecurity=False
            ).hexdigest()
            == expected,
            "Git tree",
        )
    return {f["path"]: f for f in manifest["tree"] if f["type"] == "blob"}


def lines(path, source):
    require(
        git_blob(path.read_bytes()) == source["sha"]
        and path.stat().st_size == source["size"],
        "Blob",
    )
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def qv():
    source = tree("M03")["data/highlight_val_release.jsonl"]
    path = DATA / "M03/val.jsonl"
    rows = lines(path, source)
    require(len({x["qid"] for x in rows}) == len(rows), "IDs")
    durations = {x["vid"]: x["duration"] for x in rows}
    require(
        all(x["duration"] == durations[x["vid"]] for x in rows), "Inconsistent duration"
    )
    return {
        "annotations": "CC BY-NC-SA 4.0",
        "sha256": digest(path),
        "queries": len(rows),
        "clips": len(durations),
        "videos": len({k.rsplit("_", 2)[0] for k in durations}),
        "duration_seconds": sum(durations.values()),
        "unknown_duration": sum(t <= 0 for t in durations.values()),
        "over_300": sum(t > 300 for t in durations.values()),
        "archive": "https://nlp.cs.unc.edu/data/jielei/qvh/qvhilights_videos.tar.gz",
        "archive_bytes_head": 143734787897,
        "video_rights": "unconfirmed",
    }


def lectures():
    files = {
        k: v["sha"]
        for k, v in tree("M04").items()
        if k.startswith("data/") and k.endswith((".xlsx", ".srt", ".pdf"))
    }
    return {
        "objects": files,
        "types": dict(Counter(Path(k).suffix for k in files)),
        "videos": "separate Kaggle distribution",
        "data_rights": "unconfirmed. README license covers code.",
    }


def meetings():
    source = tree("M05")
    extra = {}
    for name in EXCEPTIONS:
        path = DATA / f"M05/{name}.json"
        require(
            git_blob(path.read_bytes())
            == source[f"data/Product/train/{name}.json"]["sha"],
            "Exception",
        )
        extra[name] = json.loads(path.read_text())
    for split in ("train", "val", "test"):
        path = DATA / f"M05/{split}.jsonl"
        index = {
            v["sha"]: Path(k).stem
            for k, v in source.items()
            if k.startswith(f"data/Product/{split}/")
        }
        matched = set()
        for row in lines(path, source[f"data/Product/jsonl/{split}.jsonl"]):
            key = index.get(git_blob(json.dumps(row, indent=4).encode()))
            if not key:
                (key,) = [k for k, r in extra.items() if row == r]
            require(key not in matched, "Duplicate")
            matched.add(key)
            yield split, key, row
        require(matched == set(index.values()), "Population")


def participants():
    from defusedxml.ElementTree import fromstring

    require(digest(AMI) == AMI_HASH, "AMI")
    with ZipFile(AMI) as z:
        info = z.getinfo("corpusResources/meetings.xml")
        require(info.file_size < 5000000, "Size")
        root = fromstring(z.read(info), forbid_dtd=True)
        return {
            r.attrib["observation"]: {
                s.attrib["global_name"] for s in r.findall("speaker")
            }
            for r in root.findall("meeting")
        }


def qmsum():
    people = participants()
    splits = defaultdict(dict)
    for split, key, row in meetings():
        require(people.get(key) and all(people[key]), "Participants")
        splits[split][key] = row
    owners = defaultdict(set)
    for split, rows in splits.items():
        for key in rows:
            for speaker in people[key]:
                owners[speaker].add(split)
    results = {}
    for split, rows in splits.items():
        durations = [len(r["meeting_transcripts"]) for r in rows.values()]
        results[split] = {
            "sha256": digest(DATA / f"M05/{split}.jsonl"),
            "meetings": len(rows),
            "participants": len(set().union(*(people[k] for k in rows))),
            "turns": sum(durations),
            "max_turns": max(durations),
            "specific": sum(len(r["specific_query_list"]) for r in rows.values()),
            "shared_meetings": sum(
                any(len(owners[s]) > 1 for s in people[k]) for k in rows
            ),
        }
    return {
        "annotations": "QMSum MIT, AMI 1.6.2 CC BY 4.0",
        "ami": AMI_HASH,
        "participants": len(owners),
        "shared_participants": sum(len(v) > 1 for v in owners.values()),
        "splits": results,
        "explicit_json": {k: digest(DATA / f"M05/{k}.json") for k in EXCEPTIONS},
    }


def inventory():
    verify()
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "sources": {
            k: f"https://github.com/{repo}/tree/{rev}"
            for k, (repo, rev) in SOURCES.items()
        },
        "M03": qv(),
        "M04": lectures(),
        "M05": qmsum(),
    }


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2, sort_keys=True))
