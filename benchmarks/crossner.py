"""CrossNER R02, training vocabulary and exact interval/class evaluation."""

import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean

from check import HERE, LOCK, digest, require, verify

DATA = HERE.parent / "artifacts/benchmarks/v1/R02"
INVENTORY = HERE / "crossner-files.json"
DOMAINS = ("ai", "literature", "music", "politics", "science")
REVISION = "2e7ba2a7798c961e3f29fbc51252c5a8d40224bf"
EXPAND = {
    "programlang": "programming language",
    "literarygenre": "literary genre",
    "musicalartist": "musical artist",
    "musicalinstrument": "musical instrument",
    "musicgenre": "music genre",
    "politicalparty": "political party",
    "academicjournal": "academic journal",
    "astronomicalobject": "astronomical object",
    "chemicalcompound": "chemical compound",
    "chemicalelement": "chemical element",
    "misc": "miscellaneous",
    "organisation": "organization",
}


def examples(domain, split, *, labels=False):
    for group in (DATA / f"{domain}-{split}.txt").read_text().strip().split("\n\n"):
        tokens = []
        spans = []
        offset = 0
        for line in group.splitlines():
            token, tag = line.split("\t")
            require(token and not any(c.isspace() for c in token), "Token boundary")
            tokens.append(token)
            end = offset + len(token)
            if labels and tag != "O":
                prefix, name = tag.split("-", 1)
                require(prefix in ("B", "I") and name, "BIO")
                if (
                    prefix == "I"
                    and spans
                    and spans[-1][1] == offset - 1
                    and spans[-1][2] == name
                ):
                    spans[-1] = (spans[-1][0], end, name)
                else:
                    spans.append((offset, end, name))
            offset = end + 1
        yield " ".join(tokens), spans


def training(domain):
    counts = defaultdict(Counter)
    labels = set()
    for text, spans in examples(domain, "train", labels=True):
        for a, b, name in spans:
            counts[text[a:b]][name] += 1
            labels.add(name)
    vocabulary = {
        phrase: min(c, key=lambda name: (-c[name], name))
        for phrase, c in counts.items()
    }
    return {EXPAND.get(label, label): label for label in sorted(labels)}, vocabulary


def dictionary(text, vocabulary):
    tokens = text.split(" ")
    spans = []
    start = i = 0
    longest = max(len(key.split()) for key in vocabulary)
    while i < len(tokens):
        for end in range(min(i + longest, len(tokens)), i, -1):
            phrase = " ".join(tokens[i:end])
            if phrase in vocabulary:
                spans.append((start, start + len(phrase), vocabulary[phrase]))
                start += len(phrase) + 1
                i = end
                break
        else:
            start += len(tokens[i]) + 1
            i += 1
    return spans


def inventory():
    verify()
    files = {}
    for domain in DOMAINS:
        labels, vocabulary = training(domain)
        test = [text for text, _ in examples(domain, "test")]
        train = [text for text, _ in examples(domain, "train")]
        files[domain] = {
            "hashes": {
                s: digest(DATA / f"{domain}-{s}.txt") for s in ("train", "test")
            },
            "train": len(train),
            "test": len(test),
            "labels": labels,
            "vocabulary": len(vocabulary),
            "seen_sentence_count": sum(t in set(train) for t in test),
            "label_groups": [
                list(labels)[i : i + 16] for i in range(0, len(labels), 16)
            ],
        }
    return {
        "lock": LOCK,
        "adapter": digest(Path(__file__)),
        "repository": f"https://github.com/zliucr/CrossNER/tree/{REVISION}/ner_data",
        "license": "MIT, Copyright (c) 2020 Zihan Liu. Local evaluation, no corpus redistribution.",
        "data": files,
        "dictionary": "case-sensitive longest nonoverlapping exact token sequence, training majority then alphabetical",
        "offsets": "space-joined original tokens, half-open character offsets. Orphan I begins a span.",
        "groups": "Union of distinct span/class tuples across disjoint groups of <=16 labels.",
    }


def measure(tp, fp, fn):
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
    }


def score(predictions, truth):
    results = {}
    for domain in predictions:
        tp = fp = fn = 0
        for predicted, gold in zip(predictions[domain], truth[domain], strict=True):
            actual = set(map(tuple, predicted))
            target = set(map(tuple, gold))
            tp += len(actual & target)
            fp += len(actual - target)
            fn += len(target - actual)
        results[domain] = measure(tp, fp, fn)
    return {
        "domains": results,
        "micro": measure(
            *(sum(r[k] for r in results.values()) for k in ("tp", "fp", "fn"))
        ),
        "macro_f1": fmean(r["f1"] for r in results.values()),
    }


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2))
