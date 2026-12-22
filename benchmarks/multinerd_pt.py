"""Local, non-commercial PT transfer study. No data or lexicons in reports."""

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from crossner import DATA

from examples.entity_review import supported_terms

ROOT = DATA / "multinerd"
SPEC = HERE / "multinerd-pt-files.json"
REVISION = "2814b78e7af4b5a1f1886fe7ad49632de4d9dd25"
LABELS = (
    "person",
    "organization",
    "location",
    "animal",
    "biological entity",
    "celestial body",
    "disease",
    "event",
    "food",
    "instrument",
    "media",
    "mythological entity",
    "plant",
    "time",
    "vehicle",
)
WORDS = re.compile(r"\w+(?:[-_]\w+)*|\S")


def source(split):
    require(split in ("train", "val", "test"), "Unknown split")
    return ROOT / split / f"{split}_pt.jsonl"


def decode(tokens, tags):
    """Space-joined half-open offsets. Keep a broken I as a new span."""
    result = []
    offset = 0
    for token, tag in zip(tokens, tags, strict=True):
        require(type(tag) is int and 0 <= tag <= 2 * len(LABELS), "Unknown class")
        end = offset + len(token)
        if tag:
            label = LABELS[(tag - 1) // 2]
            if (
                tag % 2 == 0
                and result
                and result[-1][1] == offset - 1
                and result[-1][2] == label
            ):
                result[-1] = (result[-1][0], end, label)
            else:
                result.append((offset, end, label))
        offset = end + 1
    return result


def examples(split, *, labels=False):
    with source(split).open() as stream:
        for line in stream:
            row = json.loads(line)
            tokens = row["tokens"]
            require(
                row["lang"] == "pt"
                and tokens
                and all(
                    token and not any(c.isspace() for c in token) for token in tokens
                ),
                "Language or boundary",
            )
            yield " ".join(tokens), decode(tokens, row["ner_tags"]) if labels else None


def train_dictionary():
    counts = defaultdict(Counter)
    for text, spans in examples("train", labels=True):
        for a, b, name in spans:
            counts[text[a:b]][name] += 1
    return {phrase: min(c, key=lambda k: (-c[k], k)) for phrase, c in counts.items()}


class Lexicon:
    """Same longest-token rule as R02, looking up widths by the first token."""

    def __init__(self, vocabulary):
        self.vocabulary = vocabulary
        sizes = defaultdict(set)
        for phrase in vocabulary:
            tokens = phrase.split(" ")
            sizes[tokens[0]].add(len(tokens))
        self.sizes = {k: sorted(v, reverse=True) for k, v in sizes.items()}

    def __call__(self, text):
        words = text.split(" ")
        start = i = 0
        result = []
        while i < len(words):
            for width in self.sizes.get(words[i], ()):
                if i + width > len(words):
                    continue
                phrase = " ".join(words[i : i + width])
                if phrase in self.vocabulary:
                    result.append((start, start + len(phrase), self.vocabulary[phrase]))
                    start += len(phrase) + 1
                    i += width
                    break
            else:
                start += len(words[i]) + 1
                i += 1
        return result


def prepare():
    lookup = Lexicon(train_dictionary())
    supported = supported_terms(
        (t, lookup(t), g) for t, g in examples("train", labels=True)
    )
    return lookup, supported


def inventory():
    verify()
    card = ROOT / "README.md"
    require("cc-by-nc-sa-4.0" in card.read_text().lower(), "Missing terms")
    splits = {}
    previous = set()
    for split in ("train", "val", "test"):
        texts = [text for text, _ in examples(split)]
        counts = [len(WORDS.findall(t)) for t in texts]
        splits[split] = {
            "sha256": digest(source(split)),
            "bytes": source(split).stat().st_size,
            "rows": len(texts),
            "distinct": len(set(texts)),
            "max_characters": max(map(len, texts)),
            "max_words": max(counts),
            "above_limit": sum(n > 384 for n in counts),
            "previous": sum(t in previous for t in texts),
        }
        previous.update(texts)
    return {
        "dataset": "Babelscape/multinerd",
        "revision": REVISION,
        "source": f"https://huggingface.co/datasets/Babelscape/multinerd/tree/{REVISION}",
        "credit": "Tedeschi and Navigli (2022), MultiNERD. CC BY-NC-SA 4.0. Non-commercial research only. Machine annotations.",
        "card": digest(card),
        "lock": LOCK,
        "adapter": digest(Path(__file__)),
        "splits": splits,
        "labels": LABELS,
        "scope": "No label scoring. Exact overlaps in train, val, test order. No article identifiers or regional PT distinction. No model acquisition.",
    }


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2, sort_keys=True))
