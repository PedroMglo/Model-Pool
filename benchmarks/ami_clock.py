"""Join QMSum turn IDs to timed AMI words, separate from question span labels."""

import json
import math
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from zipfile import ZipFile

from check import HERE, LOCK, digest, require
from media_inventory import AMI, AMI_HASH, DATA, meetings

ROLE = {
    "ME": "Marketing",
    "UI": "User Interface",
    "ID": "Industrial Designer",
    "PM": "Project Manager",
}
CLOCK = DATA / "M05/clock.json"
INVENTORY = HERE / "media-files.json"


def tokenize(text):
    return re.findall(r"[a-z0-9]+", text.casefold())


def align(turns, timed):
    """Use ordered exact token runs only. Never extrapolate missing times."""
    words = []
    owner = []
    for i, txt in turns:
        seq = tokenize(txt)
        words.extend(seq)
        owner.extend([i] * len(seq))
    lengths = Counter(owner)
    seq = [w for w, _ in timed]
    hits = defaultdict(list)
    for a, b, n in SequenceMatcher(
        None, words, seq, autojunk=False
    ).get_matching_blocks():
        for offset in range(n):
            span = timed[b + offset][1]
            if span is not None:
                hits[owner[a + offset]].append(span)
    result = {}
    for i, spans in hits.items():
        start = min(t[0] for t in spans)
        end = max(t[1] for t in spans)
        if 4 * len(spans) >= 3 * lengths[i] and end > start:
            result[i] = [start, end]
    return result, {"tokens": len(words), "matched": sum(map(len, hits.values()))}


def timed_words(doc):
    for w in doc:
        if w.tag != "w":
            continue
        span = None
        if w.get("starttime") and w.get("endtime"):
            a, b = float(w.get("starttime")), float(w.get("endtime"))
            if math.isfinite(a) and math.isfinite(b) and 0 <= a <= b:
                span = (a, b)
        for word in tokenize(w.text or ""):
            yield word, span


def run():
    from defusedxml.ElementTree import fromstring

    require(digest(AMI) == AMI_HASH, "Annotation archive")
    rows = {}
    summary = defaultdict(Counter)
    with ZipFile(AMI) as z:

        def xml(path):
            require(z.getinfo(path).file_size < 5000000, "Annotation size")
            return fromstring(z.read(path), forbid_dtd=True)

        meta = {
            x.attrib["observation"]: x
            for x in xml("corpusResources/meetings.xml").findall("meeting")
        }
        for part, key, data in meetings():
            speakers = {
                ROLE[s.attrib["role"]]: s.attrib["nxt_agent"] for s in meta[key]
            }
            turns = data["meeting_transcripts"]
            require(
                set(speakers) == {t["speaker"] for t in turns} == set(ROLE.values()),
                "Roles",
            )
            spans = {}
            for role, channel in speakers.items():
                reference = list(timed_words(xml(f"words/{key}.{channel}.words.xml")))
                aligned, stats = align(
                    [
                        (i, t["content"])
                        for i, t in enumerate(turns)
                        if t["speaker"] == role
                    ],
                    reference,
                )
                require(not spans.keys() & aligned.keys(), "Duplicate")
                spans.update(aligned)
                summary[part].update(stats)
            summary[part].update(meetings=1, turns=len(turns), timed=len(spans))
            rows[key] = [spans.get(i) for i in range(len(turns))]
    source = json.loads(INVENTORY.read_text())["M05"]["splits"]
    require(
        all(row["turns"] == source[k]["turns"] for k, row in summary.items())
        and len(rows) == 137,
        "Scope",
    )
    with CLOCK.open("x") as f:
        json.dump(rows, f, sort_keys=True, allow_nan=False)
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "inventory": digest(INVENTORY),
        "helper": digest(HERE / "media_inventory.py"),
        "annotations": AMI_HASH,
        "clock": digest(CLOCK),
        "splits": summary,
        "scope": "Evaluation coordinates only. Lowercase ASCII word and digit runs. Match exact ordered runs per meeting and role. At least 75% of each turn's tokens need finite ordered word timestamps. No interpolation. Coverage is not timing accuracy.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
