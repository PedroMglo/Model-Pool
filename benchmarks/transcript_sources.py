"""Pair archived MCP speech with annotated excerpts without exposing corpus text."""

import json
import subprocess
from collections import Counter, defaultdict
from zipfile import ZipFile

from ami_clock import timed_words
from check import HERE, LOCK, digest, require
from media_inventory import AMI, AMI_HASH, DATA

WORK = DATA / "transcript-review"
FALAR = DATA / "M01/asr-cw_7cbfs"
CENTER = DATA / "amicenter"
PLAN = HERE / "transcript-plan.json"


def read(path):
    return json.loads(path.read_bytes())


def manifests():
    falar = read(DATA / "M01/asr.json")
    center = read(HERE / "results/ami-center.json")
    require(
        falar["receipt"]["protocol"] == LOCK
        and falar["sealed"] == digest(FALAR / "predictions.json")
        and falar["receipt"]["inputs"] == digest(HERE / "falar-inputs.json")
        and center["sealed"] == digest(CENTER / "sealed.json")
        and center["plan"] == digest(CENTER / "plan.json")
        and digest(AMI) == AMI_HASH == read(CENTER / "plan.json")["annotations"],
        "Speech inventory changed",
    )
    return {
        "pt": falar["sealed"],
        "en": center["sealed"],
        "pt_index": falar["receipt"]["inputs"],
        "en_index": center["plan"],
        "en_annotations": AMI_HASH,
    }


def portuguese():
    # The existing project reader has PyArrow. Keep transcripts on a private pipe.
    raw = subprocess.run(
        [
            DATA / "Q05/reader/bin/python",
            "-B",
            "-c",
            "import json, falar_audio; print(json.dumps(falar_audio.prepare(True)))",
        ],
        cwd=HERE,
        stdout=subprocess.PIPE,
        timeout=300,
        check=True,
    )
    refs = json.loads(raw.stdout)
    frozen = read(FALAR / "predictions.json")
    samples = read(HERE / "falar-inputs.json")["samples"]
    require(
        len(samples) == 223 and refs.keys() == frozen.keys() == samples.keys(),
        "FalAR population",
    )
    for key in sorted(samples):
        path = FALAR / (key + ".json")
        require(digest(path) == frozen[key], "FalAR prediction")
        row = read(path)["alone"]
        require(row["status"] == "ok" and row["traced"], "Speech failure")
        yield (
            str(samples[key]["component"]),
            key,
            " ".join(s["text"] for s in row["segments"]),
            refs[key],
        )


def english():
    from defusedxml.ElementTree import fromstring

    plan, sealed = read(CENTER / "plan.json"), read(CENTER / "sealed.json")
    require(plan["seconds"] == 120 and len(plan["items"]) == 20, "AMI population")
    with ZipFile(AMI) as archive:
        for key, meta in sorted(plan["items"].items()):
            path = CENTER / f"{key}-adaptive.json"
            require(digest(path) == sealed["outputs"][path.name], "AMI prediction")
            row = read(path)["analyze"]
            require(row["status"] == "ok", "Speech failure")
            origin = meta["first"] / 16000
            words = []
            for ch in "ABCD":
                name = f"words/{key}.{ch}.words.xml"
                require(archive.getinfo(name).file_size < 5000000, "XML size")
                xml = fromstring(archive.read(name), forbid_dtd=True)
                for i, (word, span) in enumerate(timed_words(xml)):
                    if span is not None:
                        words.append((sum(span) / 2 - origin, ch, i, word))
            words.sort()
            for block in range(4):
                start, end = 30 * block, 30 * (block + 1)
                ref = " ".join(word for t, _, _, word in words if start <= t < end)
                hyp = " ".join(
                    s for a, b, s in row["segments"] if start <= (a + b) / 2 < end
                )
                yield key[:-1], f"{key}-{block}", hyp, ref


def collect():
    groups = defaultdict(list)
    missing = Counter()
    for lang, source in [("pt", portuguese), ("en", english)]:
        for group, key, a, b in source():
            a, b = (" ".join(t.split()) for t in (a, b))
            if not a or not b:
                missing[lang] += 1
                continue
            require(max(len(a), len(b)) <= 4096, "Long excerpt")
            groups[lang, group].append((key, a, b))
    require(len(groups) == 11, "Missing component")
    return groups, dict(missing)
